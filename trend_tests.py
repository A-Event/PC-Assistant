
from pc_assistant.live_trends import SystemTrendAnalyzer


def add_samples(analyzer, values, interval=0.5):
    for index, ram in enumerate(values):
        analyzer.add_sample(
            timestamp=index * interval,
            cpu=25,
            ram=ram
        )


def test_insufficient_data():
    analyzer = SystemTrendAnalyzer()

    add_samples(analyzer, [40, 41, 42, 43])

    assert analyzer.analyze() == []

    print("УСПЕХ: недостаточно данных — предупреждения нет.")


def test_single_spike():
    analyzer = SystemTrendAnalyzer()

    values = [50.0] * 61
    values[-1] = 90.0

    add_samples(analyzer, values)

    assert analyzer.analyze() == []

    print("УСПЕХ: одиночный скачок RAM не считается трендом.")


def test_stable_ram():
    analyzer = SystemTrendAnalyzer()

    values = [55.0] * 61

    add_samples(analyzer, values)

    assert analyzer.analyze() == []

    print("УСПЕХ: стабильная RAM не вызывает предупреждение.")


def test_gradual_ram_growth():
    analyzer = SystemTrendAnalyzer()

    values = [
        40 + index * (12 / 60)
        for index in range(61)
    ]

    add_samples(analyzer, values)

    results = analyzer.analyze()

    assert len(results) == 1

    diagnosis = results[0]

    assert diagnosis["issue_id"] == "ram_growth"
    assert diagnosis["signal_id"] == "signal_sustained_ram_growth"
    assert diagnosis["source"] == "live_trends"
    assert diagnosis["level"] == "warning"
    assert diagnosis["confidence"] == "medium"

    print("УСПЕХ: постепенный рост RAM обнаружен.")
    print(diagnosis["title"])
    print(diagnosis["evidence"])


def test_reset():
    analyzer = SystemTrendAnalyzer()

    values = [
        40 + index * (12 / 60)
        for index in range(61)
    ]

    add_samples(analyzer, values)

    assert len(analyzer.analyze()) == 1

    analyzer.reset()

    assert len(analyzer.samples) == 0
    assert analyzer.analyze() == []

    print("УСПЕХ: сброс истории работает.")


def test_invalid_samples():
    analyzer = SystemTrendAnalyzer()

    analyzer.add_sample(0, 25, 50)
    analyzer.add_sample(1, 25, float("nan"))
    analyzer.add_sample(2, 25, 150)
    analyzer.add_sample(3, 25, 55)

    assert len(analyzer.samples) == 2

    print("УСПЕХ: некорректные измерения игнорируются.")


def main():
    tests = [
        test_insufficient_data,
        test_single_spike,
        test_stable_ram,
        test_gradual_ram_growth,
        test_reset,
        test_invalid_samples
    ]

    print("=" * 55)
    print("ТЕСТИРОВАНИЕ SYSTEM TREND ANALYZER")
    print("=" * 55)

    for test in tests:
        print()
        test()

    print()
    print("=" * 55)
    print("ВСЕ ТЕСТЫ УСПЕШНО ПРОЙДЕНЫ!")
    print("=" * 55)


if __name__ == "__main__":
    main()
