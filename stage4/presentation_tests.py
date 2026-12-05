import unittest

from pc_assistant.stage4.presentation import format_recommendations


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
                "title": "Проверьте процессы",
                "action": "Сравните список процессов.",
                "rationale": "Нагрузка сохраняется.",
                "context_notes": ["История показывает повторение."],
                "expected_result": "Станет понятнее вклад процессов.",
                "verification": "Повторите измерение.",
            }],
        })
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


if __name__ == "__main__":
    unittest.main()
