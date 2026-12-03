
from collections import deque
from statistics import median
import math


class SystemTrendAnalyzer:
    """
    Анализирует устойчивые изменения системных показателей.

    Анализ RAM:
    - использует несколько временных интервалов;
    - сравнивает медианные значения интервалов;
    - не считает одиночный скачок устойчивым ростом;
    - не утверждает, что обнаружен именно memory leak.
    """

    SOURCE = "live_trends"

    RAM_ISSUE_ID = "ram_growth"
    RAM_SIGNAL_ID = "signal_sustained_ram_growth"

    def __init__(
        self,
        history_seconds=30,
        ram_growth_threshold=8,
        bucket_count=6,
        min_samples=24
    ):
        self.history_seconds = max(1, float(history_seconds))
        self.ram_growth_threshold = max(
            0.1, float(ram_growth_threshold)
        )
        self.bucket_count = max(3, int(bucket_count))
        self.min_samples = max(2, int(min_samples))

        self.samples = deque()

    @staticmethod
    def _valid_number(value):
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None

        if not math.isfinite(number):
            return None

        return number

    def add_sample(self, timestamp, cpu, ram):
        timestamp = self._valid_number(timestamp)
        cpu = self._valid_number(cpu)
        ram = self._valid_number(ram)

        # Некорректные измерения не должны превращаться в нули.
        if timestamp is None or cpu is None or ram is None:
            return

        if not 0 <= ram <= 100:
            return

        # Не допускаем нарушения хронологии.
        if self.samples and timestamp < self.samples[-1]["time"]:
            return

        self.samples.append({
            "time": timestamp,
            "cpu": cpu,
            "ram": ram
        })

        cutoff = timestamp - self.history_seconds

        while self.samples and self.samples[0]["time"] < cutoff:
            self.samples.popleft()

    def _get_ram_buckets(self):
        if len(self.samples) < self.min_samples:
            return None

        first_time = self.samples[0]["time"]
        last_time = self.samples[-1]["time"]
        elapsed = last_time - first_time

        if elapsed < self.history_seconds * 0.8:
            return None

        buckets = [[] for _ in range(self.bucket_count)]

        for sample in self.samples:
            relative_time = sample["time"] - first_time

            index = int(
                relative_time / elapsed * self.bucket_count
            )

            index = min(index, self.bucket_count - 1)

            buckets[index].append(sample["ram"])

        # Каждый интервал должен иметь достаточно измерений.
        minimum_per_bucket = max(
            2,
            self.min_samples // self.bucket_count
        )

        if any(
            len(bucket) < minimum_per_bucket
            for bucket in buckets
        ):
            return None

        return [median(bucket) for bucket in buckets]

    def _analyze_ram_growth(self):
        buckets = self._get_ram_buckets()

        if buckets is None:
            return None

        # Сравниваем первые и последние интервалы,
        # а не отдельные измерения.
        initial_level = median(buckets[:2])
        final_level = median(buckets[-2:])

        ram_change = final_level - initial_level

        if ram_change < self.ram_growth_threshold:
            return None

        differences = [
            buckets[index + 1] - buckets[index]
            for index in range(len(buckets) - 1)
        ]

        positive_steps = sum(
            difference > 0.5
            for difference in differences
        )

        non_decreasing_steps = sum(
            difference >= -0.5
            for difference in differences
        )

        # Требуем последовательного развития тенденции.
        # Один резкий скачок в конце не пройдёт эту проверку.
        if positive_steps < 3 or non_decreasing_steps < 4:
            return None

        return {
            "initial_level": initial_level,
            "final_level": final_level,
            "ram_change": ram_change,
            "buckets": buckets
        }

    def analyze(self):
        result = self._analyze_ram_growth()

        if result is None:
            return []

        initial = result["initial_level"]
        final = result["final_level"]
        change = result["ram_change"]

        return [{
            "issue_id": self.RAM_ISSUE_ID,
            "signal_id": self.RAM_SIGNAL_ID,
            "source": self.SOURCE,

            "category": "ram",
            "level": "warning",
            "priority": 2,
            "priority_label": "Средний",

            "confidence": "medium",
            "confidence_label": "Средняя",
            "confidence_reason": (
                "Рост подтверждается несколькими временными "
                "интервалами, а не одним измерением."
            ),

            "title": "Обнаружен постепенный рост использования RAM",

            "explanation": (
                "Использование оперативной памяти устойчиво "
                "увеличивалось на протяжении периода наблюдения. "
                "Это может быть связано с работой приложений, "
                "накоплением данных или другими процессами. "
                "Само по себе наблюдение не доказывает наличие "
                "утечки памяти."
            ),

            "evidence": (
                f"Начальный уровень: {initial:.1f}%\n"
                f"Конечный уровень: {final:.1f}%\n"
                f"Изменение: +{change:.1f} процентных пунктов\n"
                f"Временных интервалов: {self.bucket_count}"
            ),

            "possible_cause": (
                "Возможное накопление потребления памяти "
                "одним или несколькими приложениями."
            ),

            "actions": [
                "Проверьте, какие процессы постепенно увеличивают потребление RAM.",
                "Сравните потребление памяти приложениями в начале и конце наблюдения.",
                "Если рост продолжается, проверьте работу наиболее активных приложений."
            ]
        }]

    def reset(self):
        self.samples.clear()
