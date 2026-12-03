
STYLES = {
    "casual": {
        "name": "Обычный пользователь",
        "prefix": "",
        "impact_label": "Что это означает",
        "action_label": "Что можно сделать",
        "certainty_label": "Насколько мы уверены"
    },

    "professional": {
        "name": "Профессионал",
        "prefix": "[Технический анализ]",
        "impact_label": "Влияние на систему",
        "action_label": "Рекомендуемые действия",
        "certainty_label": "Уровень достоверности"
    },

    "gamer": {
        "name": "Геймер",
        "prefix": "[Игровой анализ]",
        "impact_label": "Влияние на игровой процесс",
        "action_label": "Что стоит проверить",
        "certainty_label": "Насколько это подтверждено"
    }
}


def normalize_style(style):
    """Приводит название стиля к единому формату."""

    aliases = {
        "обычный": "casual",
        "пользователь": "casual",
        "casual": "casual",

        "профессионал": "professional",
        "профи": "professional",
        "professional": "professional",

        "геймер": "gamer",
        "игровой": "gamer",
        "gamer": "gamer"
    }

    normalized = str(style).strip().lower()
    return aliases.get(normalized, "casual")


def adapt_explanation(diagnosis, style="casual"):
    """
    Подготавливает диагноз для отображения
    в выбранном стиле.

    Исходный диагноз не изменяется.
    """

    result = diagnosis.copy()
    selected_style = normalize_style(style)
    settings = STYLES[selected_style]

    result["style"] = selected_style
    result["style_name"] = settings["name"]

    # Подписи для интерфейса
    result["impact_label"] = settings["impact_label"]
    result["action_label"] = settings["action_label"]
    result["certainty_label"] = settings["certainty_label"]

    # Сохраняем исходные объяснения.
    # Позже здесь появится полноценная адаптация
    # формулировок под каждый стиль.
    result["interpretation"] = str(
        result.get("interpretation", "")
    )

    result["impact"] = str(
        result.get("impact", "")
    )

    result["next_step"] = str(
        result.get("next_step", "")
    )

    result["certainty_note"] = str(
        result.get("certainty_note", "")
    )

    return result


def get_available_styles():
    """Возвращает список доступных стилей."""

    return [
        {
            "id": style_id,
            "name": settings["name"]
        }
        for style_id, settings in STYLES.items()
    ]
