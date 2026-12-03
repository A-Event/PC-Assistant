
import unittest

from pc_assistant.diagnostic_engine import DiagnosticEngine


def make_diagnosis(
    category="ram",
    issue_id=None,
    title="Проверка RAM",
    level="warning",
    priority=2,
    confidence="medium",
    evidence="Тестовое доказательство",
    actions=None
):
    return {
        "category": category,
        "issue_id": issue_id,
        "title": title,
        "level": level,
        "priority": priority,
        "confidence": confidence,
        "evidence": evidence,
        "explanation": "Тестовое объяснение.",
        "possible_cause": "Возможная тестовая причина.",
        "actions": actions or ["Проверить процессы."]
    }


class DiagnosticEngineTests(unittest.TestCase):

    def setUp(self):
        self.engine = DiagnosticEngine()

    def test_same_issue_is_merged(self):
        """Одинаковый issue_id объединяет сигналы."""

        diagnoses = [
            make_diagnosis(
                issue_id="ram_pressure_main",
                evidence="Использование RAM высокое."
            ),
            make_diagnosis(
                issue_id="ram_pressure_main",
                evidence="Свободной RAM мало."
            )
        ]

        results = self.engine.analyze(diagnoses)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["related_signals"], 2)

        self.assertIn(
            "Использование RAM высокое.",
            results[0]["evidence_items"]
        )

        self.assertIn(
            "Свободной RAM мало.",
            results[0]["evidence_items"]
        )

    def test_different_issues_are_not_merged(self):
        """Разные идентификаторы сохраняют отдельные диагнозы."""

        diagnoses = [
            make_diagnosis(issue_id="ram_process_a"),
            make_diagnosis(issue_id="ram_process_b")
        ]

        results = self.engine.analyze(diagnoses)

        self.assertEqual(len(results), 2)

    def test_missing_issue_id_is_not_merged(self):
        """Без идентификатора автоматическое объединение запрещено."""

        diagnoses = [
            make_diagnosis(),
            make_diagnosis()
        ]

        results = self.engine.analyze(diagnoses)

        self.assertEqual(len(results), 2)

    def test_priority_uses_highest_severity(self):
        """Объединённый диагноз получает наивысший приоритет."""

        diagnoses = [
            make_diagnosis(
                issue_id="ram_main",
                priority=3
            ),
            make_diagnosis(
                issue_id="ram_main",
                priority=1
            )
        ]

        results = self.engine.analyze(diagnoses)

        self.assertEqual(results[0]["priority"], 1)
        self.assertEqual(
            results[0]["priority_label"],
            "Высокий"
        )

    def test_level_uses_highest_severity(self):
        """Критический сигнал не теряется при объединении."""

        diagnoses = [
            make_diagnosis(
                issue_id="ram_main",
                level="warning"
            ),
            make_diagnosis(
                issue_id="ram_main",
                level="critical"
            )
        ]

        results = self.engine.analyze(diagnoses)

        self.assertEqual(results[0]["level"], "critical")

    def test_confidence_is_not_automatically_increased(self):
        """Объединение не завышает уверенность."""

        diagnoses = [
            make_diagnosis(
                issue_id="ram_main",
                confidence="high"
            ),
            make_diagnosis(
                issue_id="ram_main",
                confidence="low"
            )
        ]

        results = self.engine.analyze(diagnoses)

        self.assertEqual(results[0]["confidence"], "low")

    def test_evidence_is_preserved_without_duplicates(self):
        """Доказательства сохраняются без повторений."""

        diagnoses = [
            make_diagnosis(
                issue_id="ram_main",
                evidence="Свободной памяти мало."
            ),
            make_diagnosis(
                issue_id="ram_main",
                evidence="Свободной памяти мало."
            ),
            make_diagnosis(
                issue_id="ram_main",
                evidence="RAM продолжает расти."
            )
        ]

        results = self.engine.analyze(diagnoses)

        evidence = results[0]["evidence_items"]

        self.assertEqual(len(evidence), 2)
        self.assertIn("RAM продолжает расти.", evidence)

    def test_actions_are_combined(self):
        """Рекомендации из разных источников сохраняются."""

        diagnoses = [
            make_diagnosis(
                issue_id="ram_main",
                actions=["Проверить процессы."]
            ),
            make_diagnosis(
                issue_id="ram_main",
                actions=["Проверить процессы.", "Наблюдать за RAM."]
            )
        ]

        results = self.engine.analyze(diagnoses)

        self.assertEqual(
            results[0]["actions"],
            ["Проверить процессы.", "Наблюдать за RAM."]
        )

    def test_critical_diagnoses_are_sorted_first(self):
        """Более серьёзные диагнозы отображаются первыми."""

        diagnoses = [
            make_diagnosis(
                issue_id="info",
                level="info",
                priority=3
            ),
            make_diagnosis(
                issue_id="critical",
                level="critical",
                priority=1
            ),
            make_diagnosis(
                issue_id="warning",
                level="warning",
                priority=2
            )
        ]

        results = self.engine.analyze(diagnoses)

        self.assertEqual(results[0]["level"], "critical")
        self.assertEqual(results[1]["level"], "warning")
        self.assertEqual(results[2]["level"], "info")

    def test_invalid_priority_is_normalized(self):
        """Некорректный приоритет заменяется безопасным значением."""

        diagnosis = make_diagnosis(
            issue_id="ram_main",
            priority=99
        )

        results = self.engine.analyze([diagnosis])

        self.assertEqual(results[0]["priority"], 2)

    def test_invalid_priorities_always_use_neutral_priority(self):
        invalid_values = [
            None, 0, -1, 4, 99,
            True, False, 2.5, "1", "3"
        ]

        for value in invalid_values:
            with self.subTest(priority=value):
                result = self.engine.analyze([
                    make_diagnosis(
                        issue_id="priority_contract",
                        priority=value,
                    )
                ])

                self.assertEqual(result[0]["priority"], 2)

    def test_valid_priorities_are_preserved(self):
        for value in (1, 2, 3):
            with self.subTest(priority=value):
                result = self.engine.analyze([
                    make_diagnosis(
                        issue_id="priority_contract",
                        priority=value,
                    )
                ])

                self.assertEqual(result[0]["priority"], value)

    def test_string_actions_are_supported(self):
        """Одна рекомендация в виде строки не ломает обработку."""

        diagnosis = make_diagnosis(issue_id="ram_main")
        diagnosis["actions"] = "Проверить процессы."

        results = self.engine.analyze([diagnosis])

        self.assertEqual(
            results[0]["actions"],
            ["Проверить процессы."]
        )

    def test_input_data_is_not_modified(self):
        """Исходные диагнозы не изменяются."""

        diagnosis = make_diagnosis(issue_id="ram_main")
        original = diagnosis.copy()

        self.engine.analyze([diagnosis])

        self.assertEqual(diagnosis, original)

    def test_empty_input(self):
        """Пустой список возвращает пустой результат."""

        results = self.engine.analyze([])

        self.assertEqual(results, [])

    def test_invalid_items_are_skipped(self):
        """Некорректные элементы списка пропускаются."""

        diagnoses = [
            None,
            "ошибка",
            123,
            make_diagnosis(issue_id="ram_main")
        ]

        results = self.engine.analyze(diagnoses)

        self.assertEqual(len(results), 1)

    def test_reset_clears_results(self):
        """Сброс очищает сохранённые результаты."""

        self.engine.analyze([
            make_diagnosis(issue_id="ram_main")
        ])

        self.engine.reset()

        self.assertEqual(self.engine.last_results, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
