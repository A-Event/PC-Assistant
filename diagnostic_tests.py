
from pc_assistant.live_diagnostics import analyze_system


def run_test(name, **kwargs):

    print("\n" + "=" * 55)
    print(f"ТЕСТ: {name}")
    print("=" * 55)

    results = analyze_system(**kwargs)

    for result in results:

        print(f"\n[{result['level'].upper()}]")
        print(f"Проблема: {result['title']}")
        print(f"Объяснение: {result['explanation']}")
        print(f"Доказательства: {result['evidence']}")
        print(f"Возможная причина: {result['possible_cause']}")

        print("\nРекомендации:")

        for action in result["actions"]:
            print(f"- {action}")

    return results


def main():

    common_data = {
        "by_cpu": [
            {
                "name": "chrome.exe",
                "cpu": 3.5,
                "memory": 1200
            }
        ],
        "by_ram": [
            {
                "name": "chrome.exe",
                "cpu": 3.5,
                "memory": 1200
            }
        ],
        "cpu_limit": 85,
        "ram_limit": 90
    }

    # ТЕСТ 1: Нормальная работа

    normal = run_test(
        "Нормальная работа компьютера",
        cpu=25,
        ram=65,
        available_ram=5.0,
        cpu_high_streak=0,
        **common_data
    )

    assert normal[0]["level"] == "normal"

    # ТЕСТ 2: Высокая нагрузка CPU

    high_cpu = run_test(
        "Продолжительная высокая нагрузка CPU",
        cpu=95,
        ram=65,
        available_ram=5.0,
        cpu_high_streak=8,
        **common_data
    )

    assert any(
        item["title"] == "Продолжительная высокая нагрузка CPU"
        for item in high_cpu
    )

    # ТЕСТ 3: Высокая нагрузка RAM

    high_ram = run_test(
        "Высокое использование оперативной памяти",
        cpu=25,
        ram=95,
        available_ram=0.8,
        cpu_high_streak=0,
        **common_data
    )

    assert any(
        item["title"] == "Высокое использование оперативной памяти"
        for item in high_ram
    )

    print("\n" + "=" * 55)
    print("ВСЕ ТЕСТЫ УСПЕШНО ПРОЙДЕНЫ!")
    print("=" * 55)


if __name__ == "__main__":
    main()
