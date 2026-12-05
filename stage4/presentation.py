"""Readable Russian presentation for Stage 4 recommendations."""

LEVEL_LABELS = {
    "critical": "Критический сигнал",
    "warning": "Предупреждение",
}
PRIORITY_LABELS = {
    1: "Высокий",
    2: "Средний",
    3: "Низкий",
}
CONFIDENCE_LABELS = {
    "high": "Высокая",
    "medium": "Средняя",
    "low": "Низкая",
}


def format_recommendations(result):
    """Render ranked advice without implying that actions are executed."""
    if not isinstance(result, dict):
        return "Контекстные рекомендации временно недоступны."

    status = result.get("status")
    if status == "insufficient_data":
        return (
            "РЕКОМЕНДАЦИИ ПОКА НЕ ГОТОВЫ\n"
            "Недостаточно корректных данных для обоснованных действий. "
            "PC Assistant продолжает наблюдение."
        )

    if status == "no_active_issues":
        return (
            "СЕЙЧАС НЕТ АКТИВНЫХ РЕКОМЕНДАЦИЙ\n"
            "Нет активных диагностических предупреждений, требующих действий. "
            "Мониторинг продолжается."
        )

    items = result.get("items", [])
    if not isinstance(items, (list, tuple)) or not items:
        return (
            "РЕКОМЕНДАЦИИ ПОКА НЕДОСТУПНЫ\n"
            "Для текущих данных не удалось подобрать конкретные действия."
        )

    lines = [
        "ПОДХОДЯЩИЕ ДЕЙСТВИЯ",
        (
            "Сначала учитываются уровень, приоритет и уверенность исходной "
            "диагностики; контекст используется как дополнительный фактор."
        ),
    ]

    display_index = 0
    for item in items:
        if not isinstance(item, dict):
            continue
        display_index += 1

        level = LEVEL_LABELS.get(
            item.get("diagnostic_level"),
            "Диагностический сигнал",
        )
        priority = PRIORITY_LABELS.get(
            item.get("diagnostic_priority"),
            "Не определён",
        )
        confidence = CONFIDENCE_LABELS.get(
            item.get("diagnostic_confidence"),
            "Не оценена",
        )

        lines.extend([
            "",
            f"{display_index}. {item.get('title', 'Проверьте показатели')}",
            (
                f"Основание: {level} — "
                f"{item.get('diagnosis_title', 'диагностический сигнал')}."
            ),
        ])

        evidence = item.get("evidence")
        if isinstance(evidence, str) and evidence.strip():
            lines.append(f"Что показала диагностика: {evidence.strip()}")

        lines.extend([
            f"Приоритет исходного предупреждения: {priority}.",
            f"Уверенность исходной диагностики: {confidence}.",
            f"Что сделать: {item.get('action', '')}",
            f"Почему это подходит: {item.get('rationale', '')}",
        ])

        notes = item.get("context_notes", [])
        if isinstance(notes, (list, tuple)):
            for note in notes:
                if isinstance(note, str) and note.strip():
                    lines.append(f"Контекст: {note}")

        expected = item.get("expected_result")
        if expected:
            lines.append(f"Ожидаемый результат: {expected}")

        verification = item.get("verification")
        if verification:
            lines.append(f"Как проверить: {verification}")

    lines.extend([
        "",
        "PC Assistant ничего не меняет автоматически: решение и действия остаются за пользователем.",
    ])
    return "\n".join(lines)
