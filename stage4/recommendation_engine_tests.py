import unittest
from datetime import datetime, timedelta, timezone

from pc_assistant.stage4.recommendation_engine import build_recommendations


NOW_UTC = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


class RecommendationEngineTests(unittest.TestCase):

    @staticmethod
    def diagnosis(issue_id="cpu_pressure", level="warning", priority=2, confidence="medium"):
        return {
            "issue_id": issue_id,
            "category": "cpu",
            "level": level,
            "priority": priority,
            "confidence": confidence,
            "title": "Продолжительная высокая нагрузка",
            "evidence": "Показатель сохраняется выше порога.",
            "actions": ["Сравнить показатели."],
        }

    @staticmethod
    def snapshot(cpu=None, ram=None, timestamp=100.0):
        return {
            "timestamp": timestamp,
            "by_cpu": cpu or [],
            "by_ram": ram or [],
        }

    @staticmethod
    def stage2_history(reference_time=None):
        reference_time = reference_time or NOW_UTC
        return {
            "source": {"reference_timestamp": reference_time.isoformat()},
            "system_patterns": {
                "reference_timestamp": reference_time.isoformat(),
                "windows": {},
            },
            "process_summaries": {
                "reference_timestamp": reference_time.isoformat(),
                "windows": {},
            },
        }

    def test_cpu_warning_generates_actions_with_verification(self):
        result = build_recommendations(
            [self.diagnosis()],
            now_utc=NOW_UTC,
        )
        self.assertEqual(result["status"], "available")
        self.assertTrue(result["items"])
        self.assertTrue(all(
            item["action"] and item["verification"]
            for item in result["items"]
        ))
        self.assertTrue(any(
            "review_cpu_processes" in item["recommendation_id"]
            for item in result["items"]
        ))

    def test_fresh_cpu_process_adds_cautious_specific_advice(self):
        result = build_recommendations(
            [self.diagnosis()],
            process_snapshot=self.snapshot(
                cpu=[{"name": "browser.exe", "cpu_percent": 18.5}],
            ),
            now_monotonic=100.5,
            now_utc=NOW_UTC,
        )
        item = next(
            item for item in result["items"]
            if "browser.exe" in item["title"]
        )
        self.assertIn("не доказательство", item["rationale"])
        self.assertIn("вклад", item["title"])

    def test_stale_process_snapshot_is_not_used(self):
        result = build_recommendations(
            [self.diagnosis()],
            process_snapshot=self.snapshot(
                cpu=[{"name": "old.exe", "cpu_percent": 80.0}],
            ),
            now_monotonic=110.0,
            now_utc=NOW_UTC,
        )
        self.assertFalse(any(
            "old.exe" in item["title"]
            for item in result["items"]
        ))
        self.assertTrue(result["items"])

    def test_ram_process_and_hardware_context_are_combined(self):
        result = build_recommendations(
            [self.diagnosis("ram_pressure")],
            process_snapshot=self.snapshot(
                ram=[{"name": "game.exe", "memory_mb": 850.0}],
            ),
            now_monotonic=100.5,
            now_utc=NOW_UTC,
            device_profile={"ram_total_gb": 16.0},
        )
        item = next(
            item for item in result["items"]
            if "game.exe" in item["title"]
        )
        self.assertIn("850 МБ", item["action"])
        self.assertIn("не доказательство", item["rationale"])
        self.assertTrue(any(
            "16.0 ГиБ" in note
            for note in item["context_notes"]
        ))

    def test_ram_process_threshold_scales_with_installed_memory(self):
        small_device = build_recommendations(
            [self.diagnosis("ram_pressure")],
            process_snapshot=self.snapshot(
                ram=[{"name": "editor.exe", "memory_mb": 500.0}],
            ),
            now_monotonic=100.5,
            now_utc=NOW_UTC,
            device_profile={"ram_total_gb": 16.0},
        )
        large_device = build_recommendations(
            [self.diagnosis("ram_pressure")],
            process_snapshot=self.snapshot(
                ram=[{"name": "editor.exe", "memory_mb": 500.0}],
            ),
            now_monotonic=100.5,
            now_utc=NOW_UTC,
            device_profile={"ram_total_gb": 64.0},
        )

        self.assertTrue(any(
            "editor.exe" in item["title"]
            for item in small_device["items"]
        ))
        self.assertFalse(any(
            "editor.exe" in item["title"]
            for item in large_device["items"]
        ))

    def test_ram_growth_suggests_reviewing_current_process_without_claiming_cause(self):
        result = build_recommendations(
            [self.diagnosis("ram_growth")],
            process_snapshot=self.snapshot(
                ram=[{"name": "editor.exe", "memory_mb": 720.0}],
            ),
            now_monotonic=100.5,
            now_utc=NOW_UTC,
        )
        item = next(
            item for item in result["items"]
            if "editor.exe" in item["title"]
        )
        self.assertIn("720 МБ", item["action"])
        self.assertIn("не показывает", item["action"])
        self.assertIn("повторные наблюдения", item["rationale"] if "повторные наблюдения" in item["rationale"] else item["expected_result"])

    def test_combined_pressure_detects_process_in_both_lists(self):
        result = build_recommendations(
            [self.diagnosis("combined_resource_pressure")],
            process_snapshot=self.snapshot(
                cpu=[{"name": "editor.exe", "cpu_percent": 12.0}],
                ram=[{"name": "editor.exe", "memory_mb": 640.0}],
            ),
            now_monotonic=100.5,
            now_utc=NOW_UTC,
        )
        self.assertTrue(any(
            "editor.exe" in item["title"]
            for item in result["items"]
        ))

    def test_stage2_history_adds_context_but_never_creates_warning(self):
        history = self.stage2_history()
        history["system_patterns"]["windows"]["24h"] = {
            "patterns": [{
                "id": "high_cpu_usage",
                "status": "recurring",
                "confidence": "high",
            }]
        }
        result = build_recommendations(
            [self.diagnosis()],
            historical_insights=history,
            now_utc=NOW_UTC,
        )
        self.assertTrue(any(
            "повторялось наблюдение" in note
            for item in result["items"]
            for note in item["context_notes"]
        ))

        empty = build_recommendations(
            [],
            historical_insights=history,
            diagnostic_status="healthy",
            now_utc=NOW_UTC,
        )
        self.assertEqual(empty["status"], "no_active_issues")
        self.assertEqual(empty["items"], [])

    def test_stale_stage2_history_is_not_used_as_current_context(self):
        history = self.stage2_history(NOW_UTC - timedelta(minutes=20))
        history["system_patterns"]["windows"]["24h"] = {
            "patterns": [{
                "id": "high_cpu_usage",
                "status": "recurring",
                "confidence": "high",
            }]
        }
        result = build_recommendations(
            [self.diagnosis()],
            historical_insights=history,
            now_utc=NOW_UTC,
        )
        self.assertFalse(any(
            "повторялось наблюдение" in note
            for item in result["items"]
            for note in item["context_notes"]
        ))

    def test_one_hour_system_pattern_is_used_when_fresh(self):
        history = self.stage2_history()
        history["system_patterns"]["windows"]["1h"] = {
            "patterns": [{
                "id": "high_cpu_usage",
                "status": "recurring",
                "confidence": "medium",
            }]
        }
        result = build_recommendations(
            [self.diagnosis()],
            historical_insights=history,
            now_utc=NOW_UTC,
        )
        self.assertTrue(any(
            "за последний час" in note
            for item in result["items"]
            for note in item["context_notes"]
        ))

    def test_stale_system_history_is_ignored_when_process_history_is_fresh(self):
        history = self.stage2_history()
        old = (NOW_UTC - timedelta(minutes=30)).isoformat()
        history["system_patterns"]["reference_timestamp"] = old
        history["source"]["reference_timestamp"] = old
        history["system_patterns"]["windows"]["24h"] = {
            "patterns": [{
                "id": "high_cpu_usage",
                "status": "recurring",
                "confidence": "high",
            }]
        }
        result = build_recommendations(
            [self.diagnosis()],
            historical_insights=history,
            now_utc=NOW_UTC,
        )
        self.assertFalse(any(
            "повторялось наблюдение" in note
            for item in result["items"]
            for note in item["context_notes"]
        ))

    def test_higher_diagnostic_priority_is_not_overridden_by_context(self):
        cpu = self.diagnosis("cpu_pressure", "warning", 2, "medium")
        disk = self.diagnosis("disk_space_pressure", "warning", 1, "medium")
        history = self.stage2_history()
        history["system_patterns"]["windows"]["24h"] = {
            "patterns": [{
                "id": "high_cpu_usage",
                "status": "recurring",
                "confidence": "high",
            }]
        }
        history["process_summaries"]["windows"]["24h"] = {
            "status": "available",
            "rankings": {
                "cpu": [{
                    "process_name": "browser.exe",
                    "process_identity": "pid_start_time",
                    "process_pid": 501,
                    "process_create_time": 1234.5,
                    "samples": 12,
                    "recorded_snapshot_ratio": 0.8,
                    "high_usage": {
                        "recurring": True,
                        "samples": 6,
                        "time_buckets": 3,
                    },
                }],
                "memory": [],
            },
        }
        personal = {
            "source": {"history_status": "fresh"},
            "comparison": {
                "context": "moderate_load",
                "metrics": {
                    "cpu_percent": {
                        "status": "higher_than_usual",
                        "confidence": "high",
                        "difference": 20.0,
                    }
                },
            },
        }
        result = build_recommendations(
            [cpu, disk],
            process_snapshot=self.snapshot(
                cpu=[{
                    "name": "browser.exe",
                    "cpu_percent": 20.0,
                    "instances": [{"pid": 501, "create_time": 1234.5}],
                }],
            ),
            now_monotonic=100.5,
            historical_insights=history,
            personal_context=personal,
            now_utc=NOW_UTC,
        )
        self.assertEqual(result["items"][0]["issue_id"], "disk_space_pressure")

    def test_stage2_history_without_reference_timestamp_is_ignored(self):
        history = {
            "system_patterns": {
                "windows": {
                    "24h": {
                        "patterns": [{
                            "id": "high_cpu_usage",
                            "status": "recurring",
                            "confidence": "high",
                        }]
                    }
                }
            }
        }
        result = build_recommendations(
            [self.diagnosis()],
            historical_insights=history,
            now_utc=NOW_UTC,
        )
        self.assertFalse(any(
            "повторялось наблюдение" in note
            for item in result["items"]
            for note in item["context_notes"]
        ))

    def test_low_confidence_stage2_pattern_is_not_used(self):
        history = self.stage2_history()
        history["system_patterns"]["windows"]["24h"] = {
            "patterns": [{
                "id": "high_cpu_usage",
                "status": "recurring",
                "confidence": "low",
            }]
        }
        result = build_recommendations(
            [self.diagnosis()],
            historical_insights=history,
            now_utc=NOW_UTC,
        )
        self.assertFalse(any(
            "повторялось наблюдение" in note
            for item in result["items"]
            for note in item["context_notes"]
        ))

    def test_stage2_process_recurrence_matches_exact_running_instance(self):
        history = self.stage2_history()
        history["process_summaries"]["windows"]["24h"] = {
            "status": "available",
            "rankings": {
                "cpu": [{
                    "process_name": "browser.exe",
                    "process_identity": "pid_start_time",
                    "process_pid": 501,
                    "process_create_time": 1234.5,
                    "samples": 12,
                    "recorded_snapshot_ratio": 0.8,
                    "high_usage": {
                        "recurring": True,
                        "samples": 6,
                        "time_buckets": 3,
                    },
                }],
                "memory": [],
            },
        }
        result = build_recommendations(
            [self.diagnosis()],
            process_snapshot=self.snapshot(
                cpu=[{
                    "name": "browser.exe",
                    "cpu_percent": 20.0,
                    "instances": [{"pid": 501, "create_time": 1234.5}],
                }],
            ),
            now_monotonic=100.5,
            historical_insights=history,
            now_utc=NOW_UTC,
        )
        notes = [
            note
            for item in result["items"]
            for note in item["context_notes"]
        ]
        self.assertTrue(any(
            "того же экземпляра browser.exe" in note and "PID 501" in note
            for note in notes
        ))

    def test_stage2_process_history_does_not_match_reused_pid(self):
        history = self.stage2_history()
        history["process_summaries"]["windows"]["24h"] = {
            "status": "available",
            "rankings": {
                "cpu": [{
                    "process_name": "worker.exe",
                    "process_identity": "pid_start_time",
                    "process_pid": 501,
                    "process_create_time": 1000.0,
                    "samples": 12,
                    "recorded_snapshot_ratio": 0.8,
                    "high_usage": {
                        "recurring": True,
                        "samples": 6,
                        "time_buckets": 3,
                    },
                }],
                "memory": [],
            },
        }
        result = build_recommendations(
            [self.diagnosis()],
            process_snapshot=self.snapshot(
                cpu=[{
                    "name": "worker.exe",
                    "cpu_percent": 20.0,
                    "instances": [{"pid": 501, "create_time": 9000.0}],
                }],
            ),
            now_monotonic=100.5,
            historical_insights=history,
            now_utc=NOW_UTC,
        )
        self.assertFalse(any(
            "История" in note and "worker.exe" in note
            for item in result["items"]
            for note in item["context_notes"]
        ))

    def test_insufficient_process_history_coverage_is_not_used(self):
        history = self.stage2_history()
        history["process_summaries"]["windows"]["24h"] = {
            "status": "available",
            "rankings": {
                "cpu": [{
                    "process_name": "browser.exe",
                    "process_identity": "pid_start_time",
                    "process_pid": 501,
                    "process_create_time": 1234.5,
                    "samples": 3,
                    "recorded_snapshot_ratio": 0.2,
                    "high_usage": {
                        "recurring": True,
                        "samples": 3,
                        "time_buckets": 2,
                    },
                }],
                "memory": [],
            },
        }
        result = build_recommendations(
            [self.diagnosis()],
            process_snapshot=self.snapshot(
                cpu=[{
                    "name": "browser.exe",
                    "cpu_percent": 20.0,
                    "instances": [{"pid": 501, "create_time": 1234.5}],
                }],
            ),
            now_monotonic=100.5,
            historical_insights=history,
            now_utc=NOW_UTC,
        )
        self.assertFalse(any(
            "История" in note and "browser.exe" in note
            for item in result["items"]
            for note in item["context_notes"]
        ))

    def test_stage3_baseline_adds_confident_personal_comparison(self):
        personal = {
            "source": {"history_status": "fresh"},
            "comparison": {
                "context": "moderate_load",
                "metrics": {
                    "cpu_percent": {
                        "status": "higher_than_usual",
                        "confidence": "high",
                        "difference": 18.0,
                    }
                },
            },
        }
        result = build_recommendations(
            [self.diagnosis()],
            personal_context=personal,
            now_utc=NOW_UTC,
        )
        self.assertTrue(any(
            "CPU выше привычного уровня на 18.0 п.п." in note
            for item in result["items"]
            for note in item["context_notes"]
        ))

    def test_stage3_without_explicit_fresh_status_is_not_used(self):
        personal = {
            "source": {},
            "comparison": {
                "context": "moderate_load",
                "metrics": {
                    "cpu_percent": {
                        "status": "higher_than_usual",
                        "confidence": "high",
                        "difference": 20.0,
                    }
                },
            },
        }
        result = build_recommendations(
            [self.diagnosis()],
            personal_context=personal,
            now_utc=NOW_UTC,
        )
        self.assertFalse(any(
            "индивидуальной истории" in note
            for item in result["items"]
            for note in item["context_notes"]
        ))

    def test_stale_stage3_history_is_not_used(self):
        personal = {
            "source": {"history_status": "stale"},
            "comparison": {
                "context": "moderate_load",
                "metrics": {
                    "cpu_percent": {
                        "status": "higher_than_usual",
                        "confidence": "high",
                        "difference": 20.0,
                    }
                },
            },
        }
        result = build_recommendations(
            [self.diagnosis()],
            personal_context=personal,
            now_utc=NOW_UTC,
        )
        self.assertFalse(any(
            "индивидуальной истории" in note
            for item in result["items"]
            for note in item["context_notes"]
        ))

    def test_load_context_does_not_infer_specific_activity(self):
        result = build_recommendations(
            [self.diagnosis()],
            load_context={
                "context": "high_load",
                "tracker_status": "stable",
            },
            now_utc=NOW_UTC,
        )
        notes = " ".join(
            note
            for item in result["items"]
            for note in item["context_notes"]
        )
        self.assertIn("высокая нагрузка", notes)
        self.assertFalse(any(
            word in notes.lower()
            for word in ("игра", "браузер", "работа")
        ))

    def test_critical_finding_ranks_ahead_of_warning(self):
        result = build_recommendations(
            [
                self.diagnosis("cpu_pressure", "warning", 1, "high"),
                self.diagnosis("disk_space_pressure", "critical", 2, "medium"),
            ],
            now_utc=NOW_UTC,
        )
        self.assertEqual(result["items"][0]["diagnostic_level"], "critical")

    def test_context_can_improve_order_without_mutating_diagnosis(self):
        cpu = self.diagnosis("cpu_pressure", "warning", 2, "medium")
        ram = self.diagnosis("ram_pressure", "warning", 2, "medium")
        cpu_original = dict(cpu)
        ram_original = dict(ram)

        history = self.stage2_history()
        history["system_patterns"]["windows"]["24h"] = {
            "patterns": [{
                "id": "high_cpu_usage",
                "status": "recurring",
                "confidence": "high",
            }]
        }
        result = build_recommendations(
            [ram, cpu],
            historical_insights=history,
            now_utc=NOW_UTC,
        )
        self.assertEqual(result["items"][0]["issue_id"], "cpu_pressure")
        self.assertEqual(cpu, cpu_original)
        self.assertEqual(ram, ram_original)

    def test_healthy_and_insufficient_states_create_no_actions(self):
        healthy = build_recommendations(
            [self.diagnosis("system_normal_state", "normal")],
            diagnostic_status="healthy",
            now_utc=NOW_UTC,
        )
        self.assertEqual(healthy["status"], "no_active_issues")
        self.assertEqual(healthy["items"], [])

        insufficient = build_recommendations(
            [{"issue_id": "insufficient_system_metrics", "level": "info"}],
            diagnostic_status="insufficient_data",
            now_utc=NOW_UTC,
        )
        self.assertEqual(insufficient["status"], "insufficient_data")
        self.assertEqual(insufficient["items"], [])

    def test_unknown_warning_gets_generic_fallback(self):
        result = build_recommendations(
            [self.diagnosis("new_unmapped_issue")],
            now_utc=NOW_UTC,
        )
        self.assertTrue(any(
            item["title"] == "Проверьте исходные показатели"
            for item in result["items"]
        ))

    def test_maximum_recommendation_count_is_bounded(self):
        result = build_recommendations(
            [
                self.diagnosis("cpu_pressure"),
                self.diagnosis("ram_pressure"),
                self.diagnosis("disk_space_pressure", "critical"),
            ],
            now_utc=NOW_UTC,
            max_items=2,
        )
        self.assertEqual(len(result["items"]), 2)

        huge_limit = build_recommendations(
            [
                self.diagnosis("cpu_pressure"),
                self.diagnosis("ram_pressure"),
                self.diagnosis("disk_space_pressure"),
            ],
            max_items=10 ** 1000,
            now_utc=NOW_UTC,
        )
        ten_limit = build_recommendations(
            [
                self.diagnosis("cpu_pressure"),
                self.diagnosis("ram_pressure"),
                self.diagnosis("disk_space_pressure"),
            ],
            max_items=10,
            now_utc=NOW_UTC,
        )
        self.assertEqual(
            [item["recommendation_id"] for item in huge_limit["items"]],
            [item["recommendation_id"] for item in ten_limit["items"]],
        )

    def test_invalid_process_values_are_ignored_and_input_is_unchanged(self):
        diagnosis = self.diagnosis()
        original = dict(diagnosis)
        result = build_recommendations(
            [diagnosis],
            process_snapshot=self.snapshot(
                cpu=[{
                    "name": "bad.exe",
                    "cpu_percent": float("nan"),
                    "instances": [{"pid": 1, "create_time": 1.0}],
                }],
            ),
            now_monotonic=100.0,
            now_utc=NOW_UTC,
        )
        self.assertFalse(any(
            "bad.exe" in item["title"]
            for item in result["items"]
        ))
        self.assertEqual(diagnosis, original)



    def test_confidence_precedes_additional_context(self):
        history = self.stage2_history()
        history["system_patterns"]["windows"]["24h"] = {
            "patterns": [{
                "id": "high_cpu_usage",
                "status": "recurring",
                "confidence": "high",
            }]
        }
        result = build_recommendations(
            [
                self.diagnosis("cpu_pressure", "warning", 2, "medium"),
                self.diagnosis("ram_pressure", "warning", 2, "high"),
            ],
            historical_insights=history,
            now_utc=NOW_UTC,
        )
        self.assertEqual(result["items"][0]["issue_id"], "ram_pressure")

    def test_equal_rank_order_is_stable_when_input_order_changes(self):
        cpu = self.diagnosis("cpu_pressure", "warning", 2, "high")
        disk = self.diagnosis("disk_space_pressure", "warning", 2, "high")
        forward = build_recommendations([cpu, disk], now_utc=NOW_UTC)
        reverse = build_recommendations([disk, cpu], now_utc=NOW_UTC)

        self.assertEqual(
            [item["recommendation_id"] for item in forward["items"]],
            [item["recommendation_id"] for item in reverse["items"]],
        )


    def test_duplicate_issue_keeps_strongest_stage1_finding(self):
        weak = self.diagnosis("cpu_pressure", "warning", 3, "low")
        strong = self.diagnosis("cpu_pressure", "critical", 1, "high")
        result = build_recommendations([weak, strong], now_utc=NOW_UTC)

        self.assertEqual(result["source_warning_count"], 1)
        self.assertTrue(result["items"])
        self.assertTrue(all(
            item["diagnostic_level"] == "critical"
            and item["diagnostic_priority"] == 1
            and item["diagnostic_confidence"] == "high"
            for item in result["items"]
        ))
        self.assertEqual(
            len({item["recommendation_id"] for item in result["items"]}),
            len(result["items"]),
        )

    def test_duplicate_issue_selection_is_independent_of_input_order(self):
        weak = self.diagnosis("ram_pressure", "warning", 2, "medium")
        strong = self.diagnosis("ram_pressure", "critical", 3, "low")
        forward = build_recommendations([weak, strong], now_utc=NOW_UTC)
        reverse = build_recommendations([strong, weak], now_utc=NOW_UTC)

        self.assertEqual(
            [(item["diagnostic_level"], item["diagnostic_priority"], item["diagnostic_confidence"])
             for item in forward["items"]],
            [(item["diagnostic_level"], item["diagnostic_priority"], item["diagnostic_confidence"])
             for item in reverse["items"]],
        )
        self.assertEqual(
            [item["recommendation_id"] for item in forward["items"]],
            [item["recommendation_id"] for item in reverse["items"]],
        )

    def test_invalid_fractional_or_boolean_limit_uses_safe_default(self):
        diagnoses = [
            self.diagnosis("cpu_pressure"),
            self.diagnosis("ram_pressure"),
            self.diagnosis("disk_space_pressure"),
        ]
        default_result = build_recommendations(diagnoses, now_utc=NOW_UTC)
        default_ids = [
            item["recommendation_id"] for item in default_result["items"]
        ]
        for invalid_limit in (True, 1.5, float("nan"), "2"):
            with self.subTest(max_items=invalid_limit):
                result = build_recommendations(
                    diagnoses, max_items=invalid_limit, now_utc=NOW_UTC
                )
                self.assertEqual(
                    [item["recommendation_id"] for item in result["items"]],
                    default_ids,
                )

    def test_invalid_priority_and_confidence_are_normalized(self):
        diagnosis = self.diagnosis(
            "cpu_pressure", "warning", priority=True, confidence="unexpected"
        )
        result = build_recommendations([diagnosis], now_utc=NOW_UTC)
        self.assertTrue(result["items"])
        self.assertTrue(all(
            item["diagnostic_priority"] == 2
            and item["diagnostic_confidence"] == "low"
            for item in result["items"]
        ))


    def test_malformed_context_and_diagnostic_fields_are_ignored_safely(self):
        malformed_diagnosis = {
            "category": ["not", "hashable"],
            "level": "warning",
            "priority": {"unexpected": "mapping"},
            "confidence": ["not", "a", "label"],
        }
        history = self.stage2_history()
        history["system_patterns"]["windows"]["24h"] = {
            "patterns": [{
                "id": ["malformed", "pattern"],
                "status": "recurring",
                "confidence": "high",
            }]
        }
        personal = {
            "source": {"history_status": "fresh"},
            "comparison": {
                "context": ["malformed"],
                "metrics": {},
            },
        }
        result = build_recommendations(
            [malformed_diagnosis],
            historical_insights=history,
            personal_context=personal,
            load_context={"context": ["malformed"], "tracker_status": "stable"},
            now_utc=NOW_UTC,
        )

        self.assertEqual(result["status"], "available")
        self.assertTrue(result["items"])
        self.assertTrue(all(
            item["issue_id"] == "unknown_issue"
            and item["diagnostic_priority"] == 2
            and item["diagnostic_confidence"] == "low"
            and not item["context_notes"]
            for item in result["items"]
        ))

    def test_internal_ranking_fields_are_not_exposed(self):
        result = build_recommendations(
            [self.diagnosis(), self.diagnosis("disk_space_pressure")],
            now_utc=NOW_UTC,
        )
        forbidden_fields = {"score", "context_score", "_order"}
        for item in result["items"]:
            with self.subTest(recommendation=item["recommendation_id"]):
                self.assertTrue(forbidden_fields.isdisjoint(item))

if __name__ == "__main__":
    unittest.main()
