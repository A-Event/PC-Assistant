
PROFILES = {
    "1": {
        "name": "Геймер",
        "description": (
            "Игровая производительность "
            "и фоновые процессы"
        ),
        "mode": "gaming"
    },

    "2": {
        "name": "Обычный пользователь",
        "description": (
            "Состояние компьютера "
            "и простые рекомендации"
        ),
        "mode": "normal"
    },

    "3": {
        "name": "Продвинутый пользователь",
        "description": (
            "Подробная техническая диагностика"
        ),
        "mode": "advanced"
    }
}


def select_profile():
    print("\n===== ВЫБОР ПРОФИЛЯ =====")

    for key, profile in PROFILES.items():
        print(f"\n{key}. {profile['name']}")
        print(f"   {profile['description']}")

    while True:
        choice = input(
            "\nВыберите профиль (1-3): "
        ).strip()

        if choice in PROFILES:
            selected = PROFILES[choice]

            print(
                f"\nВыбран профиль: {selected['name']}"
            )

            return selected

        print(
            "Неверный выбор. Введите число от 1 до 3."
        )
