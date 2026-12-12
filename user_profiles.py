"""Diagnostic profiles and shared resource thresholds."""

PROFILES = {
    "1": {
        "name": "Геймер",
        "description": "Игровая производительность и фоновые процессы",
        "mode": "gaming",
    },
    "2": {
        "name": "Обычный пользователь",
        "description": "Состояние компьютера и простые рекомендации",
        "mode": "normal",
    },
    "3": {
        "name": "Продвинутый пользователь",
        "description": "Подробная техническая диагностика системы",
        "mode": "advanced",
    },
}

# These values affect detection only. Explanation style is configured separately.
PROFILE_LIMITS = {
    "gaming": {"cpu": 70, "ram": 85, "disk": 90},
    "normal": {"cpu": 85, "ram": 90, "disk": 90},
    "advanced": {"cpu": 60, "ram": 80, "disk": 85},
}


def get_profile_limits(profile=None):
    """Return a defensive copy of the selected diagnostic thresholds."""
    mode = profile.get("mode", "normal") if isinstance(profile, dict) else "normal"
    return dict(PROFILE_LIMITS.get(mode, PROFILE_LIMITS["normal"]))


def select_profile():
    print("\n===== ВЫБОР ПРОФИЛЯ =====")
    for key, profile in PROFILES.items():
        print(f"\n{key}. {profile['name']}")
        print(f"   {profile['description']}")

    while True:
        choice = input("\nВыберите профиль (1-3): ").strip()
        if choice in PROFILES:
            selected = dict(PROFILES[choice])
            print(f"\nВыбран профиль: {selected['name']}")
            return selected
        print("Неверный выбор. Введите число от 1 до 3.")
