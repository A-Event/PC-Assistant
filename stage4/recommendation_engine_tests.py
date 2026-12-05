import unittest
from pc_assistant.stage4.recommendation_engine import build_recommendations

class RecommendationEngineTests(unittest.TestCase):
    @staticmethod
    def diagnosis(issue_id="cpu_pressure",level="warning",priority=2,confidence="medium"):
        return {"issue_id":issue_id,"category":"cpu","level":level,"priority":priority,"confidence":confidence,"title":"Продолжительная высокая нагрузка","evidence":"Показатель сохраняется выше порога.","actions":["Сравнить показатели."]}
    @staticmethod
    def snapshot(cpu=None,ram=None,timestamp=100.0):
        return {"timestamp":timestamp,"by_cpu":cpu or [],"by_ram":ram or []}

    def test_cpu_warning_generates_actions_with_verification(self):
        result=build_recommendations([self.diagnosis()])
        self.assertEqual(result["status"],"available"); self.assertTrue(result["items"])
        self.assertTrue(all(x["action"] and x["verification"] for x in result["items"]))
        self.assertTrue(any("review_cpu_processes" in x["recommendation_id"] for x in result["items"]))

    def test_fresh_cpu_process_adds_cautious_specific_advice(self):
        result=build_recommendations([self.diagnosis()],process_snapshot=self.snapshot(cpu=[{"name":"browser.exe","cpu_percent":18.5}]),now_monotonic=100.5)
        item=next(x for x in result["items"] if "browser.exe" in x["title"])
        self.assertIn("не доказательство",item["rationale"]); self.assertIn("вклад",item["title"])

    def test_stale_process_snapshot_is_not_used(self):
        result=build_recommendations([self.diagnosis()],process_snapshot=self.snapshot(cpu=[{"name":"old.exe","cpu_percent":80.0}]),now_monotonic=110.0)
        self.assertFalse(any("old.exe" in x["title"] for x in result["items"])); self.assertTrue(result["items"])

    def test_ram_process_and_hardware_context_are_combined(self):
        result=build_recommendations([self.diagnosis("ram_pressure")],process_snapshot=self.snapshot(ram=[{"name":"game.exe","memory_mb":850.0}]),now_monotonic=100.5,device_profile={"ram_total_gb":16.0})
        item=next(x for x in result["items"] if "game.exe" in x["title"])
        self.assertIn("850 МБ",item["action"]); self.assertIn("не доказательство",item["rationale"])
        self.assertTrue(any("16.0 ГиБ" in note for note in item["context_notes"]))

    def test_combined_pressure_detects_process_in_both_lists(self):
        result=build_recommendations([self.diagnosis("combined_resource_pressure")],process_snapshot=self.snapshot(cpu=[{"name":"editor.exe","cpu_percent":12.0}],ram=[{"name":"editor.exe","memory_mb":640.0}]),now_monotonic=100.5)
        self.assertTrue(any("editor.exe" in x["title"] for x in result["items"]))

    def test_stage2_history_adds_context_but_never_creates_warning(self):
        history={"system_patterns":{"windows":{"24h":{"patterns":[{"id":"high_cpu_usage","status":"recurring","confidence":"high"}]}}}}
        result=build_recommendations([self.diagnosis()],historical_insights=history)
        self.assertTrue(any("повторялось наблюдение" in n for x in result["items"] for n in x["context_notes"]))
        empty=build_recommendations([],historical_insights=history)
        self.assertEqual(empty["status"],"no_active_issues"); self.assertEqual(empty["items"],[])

    def test_low_confidence_history_is_not_used(self):
        history={"system_patterns":{"windows":{"24h":{"patterns":[{"id":"high_cpu_usage","status":"recurring","confidence":"low"}]}}}}
        result=build_recommendations([self.diagnosis()],historical_insights=history)
        self.assertFalse(any("повторялось наблюдение" in n for x in result["items"] for n in x["context_notes"]))

    def test_stage3_baseline_adds_confident_personal_comparison(self):
        personal={"source":{"history_status":"fresh"},"comparison":{"context":"moderate_load","metrics":{"cpu_percent":{"status":"higher_than_usual","confidence":"high","difference":18.0}}}}
        result=build_recommendations([self.diagnosis()],personal_context=personal)
        self.assertTrue(any("CPU выше привычного уровня на 18.0 п.п." in n for x in result["items"] for n in x["context_notes"]))

    def test_stale_stage3_history_is_not_used(self):
        personal={"source":{"history_status":"stale"},"comparison":{"context":"moderate_load","metrics":{"cpu_percent":{"status":"higher_than_usual","confidence":"high","difference":20.0}}}}
        result=build_recommendations([self.diagnosis()],personal_context=personal)
        self.assertFalse(any("индивидуальной истории" in n for x in result["items"] for n in x["context_notes"]))

    def test_load_context_does_not_infer_activity(self):
        result=build_recommendations([self.diagnosis()],load_context={"context":"high_load","tracker_status":"stable"})
        notes=" ".join(n for x in result["items"] for n in x["context_notes"])
        self.assertIn("высокая нагрузка",notes)
        self.assertFalse(any(word in notes.lower() for word in ("игра","браузер","работа")))

    def test_critical_finding_ranks_ahead_of_warning(self):
        result=build_recommendations([self.diagnosis("cpu_pressure","warning",1,"high"),self.diagnosis("disk_space_pressure","critical",2,"medium")])
        self.assertEqual(result["items"][0]["diagnostic_level"],"critical")

    def test_healthy_and_insufficient_states_create_no_actions(self):
        healthy=build_recommendations([self.diagnosis("system_normal_state","normal")])
        self.assertEqual(healthy["status"],"no_active_issues"); self.assertEqual(healthy["items"],[])
        insufficient=build_recommendations([{"issue_id":"insufficient_system_metrics","level":"info"}],diagnostic_status="insufficient_data")
        self.assertEqual(insufficient["status"],"insufficient_data"); self.assertEqual(insufficient["items"],[])

    def test_unknown_warning_gets_generic_fallback(self):
        result=build_recommendations([self.diagnosis("new_unmapped_issue")])
        self.assertTrue(any(x["title"]=="Проверьте исходные показатели" for x in result["items"]))

    def test_maximum_recommendation_count_is_bounded(self):
        result=build_recommendations([self.diagnosis("cpu_pressure"),self.diagnosis("ram_pressure"),self.diagnosis("disk_space_pressure","critical")],max_items=2)
        self.assertEqual(len(result["items"]),2)

    def test_invalid_process_values_are_ignored(self):
        result=build_recommendations([self.diagnosis()],process_snapshot=self.snapshot(cpu=[{"name":"bad.exe","cpu_percent":float("nan")}]),now_monotonic=100.0)
        self.assertFalse(any("bad.exe" in x["title"] for x in result["items"]))

if __name__=="__main__":
    unittest.main()
