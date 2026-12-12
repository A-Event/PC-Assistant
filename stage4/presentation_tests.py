import unittest

from pc_assistant.stage4.presentation import (
    format_feedback_summary,
    format_recommendations,
)


class RecommendationPresentationTests(unittest.TestCase):

    def test_insufficient_data_is_not_presented_as_healthy(self):
        text = format_recommendations({
            "status": "insufficient_data",
            "items": [],
        })
        self.assertIn("Недостаточно корректных данных", text)
        self.assertNotIn("всё в порядке", text.lower())

    def test_no_active_issues_has_neutral_message(self):
        text = format_recommendations({
            "status": "no_active_issues",
            "items": [],
        })
        self.assertIn(
            "нет активных диагностических предупреждений",
            text.lower(),
        )

    def test_recommendation_explains_action_context_and_verification(self):
        text = format_recommendations({
            "status": "available",
            "items": [{
                "diagnostic_level": "warning",
                "diagnostic_priority": 1,
                "diagnostic_confidence": "low",
                "diagnosis_title": "Высокая нагрузка CPU",
                "evidence": "CPU остаётся на уровне 95%.",
                "title": "Проверьте процессы",
                "action": "Сравните список процессов.",
                "rationale": "Нагрузка сохраняется.",
                "context_notes": ["История показывает повторение."],
                "expected_result": "Станет понятнее вклад процессов.",
                "verification": "Повторите измерение.",
            }],
        })
        self.assertIn("Что показала диагностика: CPU остаётся на уровне 95%.", text)
        self.assertIn("Что сделать: Сравните список процессов.", text)
        self.assertIn("Почему это подходит: Нагрузка сохраняется.", text)
        self.assertIn("История показывает повторение.", text)
        self.assertIn("Ожидаемый результат:", text)
        self.assertIn("Как проверить:", text)
        self.assertIn("Приоритет исходного предупреждения: Высокий.", text)
        self.assertIn("Уверенность исходной диагностики: Низкая.", text)
        self.assertIn("ничего не меняет автоматически", text)

    def test_empty_available_result_is_handled(self):
        text = format_recommendations({
            "status": "available",
            "items": [],
        })
        self.assertIn("не удалось подобрать", text)



    def test_non_dictionary_items_do_not_break_visible_numbering(self):
        item = {
            "diagnostic_level": "warning",
            "diagnosis_title": "Проверка",
            "title": "Проверьте показатели",
            "action": "Сравните данные.",
            "rationale": "Есть основание для проверки.",
        }
        text = format_recommendations({
            "status": "available",
            "items": [None, item, "invalid", dict(item)],
        })
        numbered_lines = [
            line for line in text.splitlines()
            if line.startswith(("1. ", "2. ", "3. "))
        ]
        self.assertEqual(len(numbered_lines), 2)
        self.assertTrue(numbered_lines[0].startswith("1. "))
        self.assertTrue(numbered_lines[1].startswith("2. "))

    def test_feedback_summary_describes_counts_without_claiming_causation(self):
        text = format_feedback_summary({
            "period_days": 90,
            "total_responses": 5,
            "helpfulness": {
                "helpful": 3,
                "not_helpful": 1,
                "unsure": 1,
                "unanswered": 0,
            },
            "outcomes": {
                "improved": 2,
                "unchanged": 1,
                "worsened": 0,
                "not_checked": 2,
                "unanswered": 0,
            },
        })
        self.assertIn("Оценки за 90 дней: 5.", text)
        self.assertIn("полезно: 3", text)
        self.assertIn("без изменений: 1", text)
        self.assertNotIn("вызвало улучшение", text.lower())

    def test_feedback_summary_handles_empty_and_invalid_data(self):
        empty = format_feedback_summary({
            "period_days": 90,
            "total_responses": 0,
        })
        invalid = format_feedback_summary(None)
        self.assertIn("оценок пока нет", empty)
        self.assertIn("недоступна", invalid)


if __name__ == "__main__":
    unittest.main()
