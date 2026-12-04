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
    },
    "gamer": {
        "name": "Геймер",
        "prefix": "[Игровой контекст]",
        "title_label": "Что происходит с системой",
        "context_label": "Влияние на игры и отзывчивость",
        "action_label": "Что стоит проверить",
        "expected_label": "Как это может повлиять на игру",
        "verify_label": "Как сравнить до и после",
        "certainty_label": "Насколько это подтверждено",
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
    ):
        result[key] = settings[key]

    return result


def get_available_styles():
    return [
        {"id": style_id, "name": settings["name"]}
        for style_id, settings in STYLES.items()
    ]
