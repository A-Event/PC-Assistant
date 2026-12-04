"""Presentation-only explanation styles. They never alter diagnostic facts."""

STYLES = {
    "casual": {
        "name": "Обычный пользователь",
        "prefix": "",
        "title_label": "Что происходит",
        "context_label": "Почему это важно",
        "action_label": "Что можно сделать",
        "expected_label": "Какой результат ожидать",
        "verify_label": "Как проверить результат",
        "certainty_label": "Насколько мы уверены",
        "priority_label": "Важность",
        "confidence_reason_label": "Почему мы так считаем",
        "sources_label": "Что мы проверили",
        "evidence_label": "Показатели",
        "possible_cause_label": "Возможная причина",
    },
    "professional": {
        "name": "Профессионал",
        "prefix": "[Технический анализ]",
        "title_label": "Диагностическая интерпретация",
        "context_label": "Технический контекст",
        "action_label": "Рекомендуемые действия",
        "expected_label": "Ожидаемый эффект",
        "verify_label": "Контроль результата",
        "certainty_label": "Уровень достоверности",
        "priority_label": "Приоритет",
        "confidence_reason_label": "Основание оценки",
        "sources_label": "Источники данных",
        "evidence_label": "Технические показатели",
        "possible_cause_label": "Предполагаемая техническая причина",
    },
    "gamer": {
        "name": "Геймер",
        "prefix": "[Игровой контекст]",
        "title_label": "Что происходит с ПК",
        "context_label": "Как это может сказаться на игре",
        "action_label": "Что стоит проверить",
        "expected_label": "Как это может повлиять на игру",
        "verify_label": "Как проверить результат в игре",
        "certainty_label": "Насколько вывод подтверждён",
        "priority_label": "Важность проверки",
        "confidence_reason_label": "Почему мы так считаем",
        "sources_label": "Что помогло это заметить",
        "evidence_label": "Показатели ПК",
        "possible_cause_label": "Что может создавать нагрузку",
    },
}

ALIASES = {
    "обычный": "casual",
    "обычный пользователь": "casual",
    "пользователь": "casual",
    "casual": "casual",
    "профессионал": "professional",
    "профи": "professional",
    "professional": "professional",
    "геймер": "gamer",
    "игровой": "gamer",
    "gamer": "gamer",
}


def normalize_style(style):
    """Normalize a user-facing style name or identifier."""
    normalized = str(style or "").strip().lower()
    return ALIASES.get(normalized, "casual")


def default_style_for_profile(profile_mode):
    """Choose a default presentation style without changing diagnostic mode."""
    return {
        "gaming": "gamer",
        "advanced": "professional",
        "normal": "casual",
    }.get(profile_mode, "casual")


def adapt_explanation(diagnosis, style="casual"):
    """Add presentation labels to a copy; preserve all diagnostic values."""
    result = dict(diagnosis) if isinstance(diagnosis, dict) else {}
    selected_style = normalize_style(style)
    settings = STYLES[selected_style]

    result["style"] = selected_style
    result["style_name"] = settings["name"]
    result["style_prefix"] = settings["prefix"]
    for key in (
        "title_label",
        "context_label",
        "action_label",
        "expected_label",
        "verify_label",
        "certainty_label",
        "priority_label",
        "confidence_reason_label",
        "sources_label",
        "evidence_label",
        "possible_cause_label",
    ):
        result[key] = settings[key]

    return result


def get_available_styles():
    return [
        {"id": style_id, "name": settings["name"]}
        for style_id, settings in STYLES.items()
    ]
