
from collections import deque
from statistics import median
import math


class SystemCorrelationAnalyzer:
    """
    Анализирует совместные изменения показателей компьютера.

    Использует историю CPU, RAM и доступной памяти,
    чтобы обнаруживать устойчивые сочетания изменений.

    Не устанавливает точные причины проблем
    и не объединяет диагностические результаты.
    """

    SOURCE = "system_correlations"

    ISSUE_IDS = {
        "combined_load": "combined_resource_pressure",
        "ram_growth": "ram_growth",
        "joint_growth": "joint_resource_growth",
        "low_available_ram": "ram_pressure",
    }

    PRIORITY_LABELS = {
        1: "Высокий",
        2: "Средний",
        3: "Низкий",
    }

    CONFIDENCE_LABELS = {
        "low": "Низкая",
        "medium": "Средняя",
        "high": "Высокая",
    }

    def __init__(
        self,
        window_seconds=30,
        min_samples=8,
        cpu_limit=85,
        ram_limit=85,
        available_ram_limit=1.5,
    ):
        self.window_seconds = max(
            1.0,
            self._valid_number(window_seconds, 30)
        )

        self.min_samples = max(
            2,
            int(self._valid_number(min_samples, 8))
        )

        self.cpu_limit = self._clamp(
            self._valid_number(cpu_limit, 85),
            0,
            100,
        )

        self.ram_limit = self._clamp(
            self._valid_number(ram_limit, 85),
            0,
            100,
        )

        self.available_ram_limit = max(
            0.0,
            self._valid_number(available_ram_limit, 1.5)
        )

        self.history = deque(maxlen=600)

    @staticmethod
    def _valid_number(value, default=None):
        """Возвращает конечное число или значение по умолчанию."""
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return default

        if not math.isfinite(number):
            return default

        return number

    @staticmethod
    def _clamp(value, minimum, maximum):
        return max(minimum, min(maximum, value))

    def add_sample(self, timestamp, cpu, ram, available_ram):
        """Добавляет корректное измерение."""

        timestamp = self._valid_number(timestamp)
        cpu = self._valid_number(cpu)
        ram = self._valid_number(ram)
        available_ram = self._valid_number(available_ram)

        if None in (timestamp, cpu, ram, available_ram):
            return False

        if not 0 <= cpu <= 100:
            return False

        if not 0 <= ram <= 100:
            return False

        if available_ram < 0:
            return False

        if (
            self.history
            and timestamp < self.history[-1]["timestamp"]
        ):
            return False

        sample = {
            "timestamp": timestamp,
            "cpu": cpu,
            "ram": ram,
            "available_ram": available_ram,
        }

        if (
            self.history
            and timestamp == self.history[-1]["timestamp"]
        ):
            self.history[-1] = sample
        else:
            self.history.append(sample)

        self._remove_old_samples(timestamp)
        return True

    def _remove_old_samples(self, current_time):
        """Удаляет измерения за пределами окна анализа."""

        while self.history:
            age = current_time - self.history[0]["timestamp"]

            if age <= self.window_seconds:
                break

            self.history.popleft()

    @staticmethod
    def _segment_medians(samples):
        """Возвращает медианы начального и конечного участков."""

        if len(samples) < 4:
            return None, None

        segment_size = max(
            3,
            math.ceil(len(samples) * 0.25)
        )

        segment_size = min(
            segment_size,
            len(samples) // 2
        )

        first_segment = samples[:segment_size]
        last_segment = samples[-segment_size:]

        def get_medians(segment):
            return {
                "cpu": median(
                    item["cpu"] for item in segment
                ),
                "ram": median(
                    item["ram"] for item in segment
                ),
                "available_ram": median(
                    item["available_ram"] for item in segment
                ),
            }

        return (
            get_medians(first_segment),
            get_medians(last_segment),
        )

    @staticmethod
    def _safe_priority(priority):
        """Некорректный приоритет всегда становится нейтральным."""

        if isinstance(priority, bool):
            return 2

        if not isinstance(priority, int):
            return 2

        if priority not in (1, 2, 3):
            return 2

        return priority

    def _create_diagnosis(
        self,
        signal_id,
        issue_id,
        category,
        title,
        explanation,
        evidence,
        possible_cause,
        actions,
        priority=2,
        confidence="medium",
        confidence_reason=None,
    ):
        """Создаёт диагностический сигнал единого формата."""

        priority = self._safe_priority(priority)

        if confidence not in self.CONFIDENCE_LABELS:
            confidence = "medium"

        if not isinstance(confidence_reason, str) or not confidence_reason.strip():
            confidence_reason = (
                "Уверенность ограничена объёмом и устойчивостью "
                "доступных измерений."
            )

        return {
            "signal_id": signal_id,
            "issue_id": issue_id,
            "source": self.SOURCE,
            "category": category,
            "level": "warning",
            "priority": priority,
            "priority_label": self.PRIORITY_LABELS[priority],
            "confidence": confidence,
            "confidence_label": self.CONFIDENCE_LABELS[confidence],
            "confidence_reason": confidence_reason,
            "title": title,
            "explanation": explanation,
            "evidence": evidence,
            "possible_cause": possible_cause,
            "actions": list(actions),
        }

    def analyze(self):
        """Анализирует историю измерений."""

        if len(self.history) < self.min_samples:
            return []

        samples = list(self.history)

        first = samples[0]
        last = samples[-1]

        duration = last["timestamp"] - first["timestamp"]

        if duration < self.window_seconds * 0.8:
            return []

        count = len(samples)

        avg_cpu = sum(
            item["cpu"] for item in samples
        ) / count

        avg_ram = sum(
            item["ram"] for item in samples
        ) / count

        cpu_high_ratio = sum(
            item["cpu"] >= self.cpu_limit
            for item in samples
        ) / count

        ram_high_ratio = sum(
            item["ram"] >= self.ram_limit
            for item in samples
        ) / count

        first_segment, last_segment = self._segment_medians(
            samples
        )

        if first_segment is None or last_segment is None:
            return []

        cpu_change = (
            last_segment["cpu"] - first_segment["cpu"]
        )

        ram_change = (
            last_segment["ram"] - first_segment["ram"]
        )

        available_change = (
            last_segment["available_ram"]
            - first_segment["available_ram"]
        )

        diagnoses = []

        # 1. Совместная высокая нагрузка CPU и RAM.

        if cpu_high_ratio >= 0.6 and ram_high_ratio >= 0.6:
            confidence = (
                "medium"
                if cpu_high_ratio >= 0.8 and ram_high_ratio >= 0.8
                else "low"
            )
            confidence_reason = (
                "Оба показателя превышали пороги как минимум "
                "в 80% измерений за окно наблюдения."
                if confidence == "medium"
                else
                "Совместное превышение порогов обнаружено, "
                "но оно присутствовало лишь в части измерений. "
                "Нужны более устойчивые наблюдения."
            )
            diagnoses.append(
                self._create_diagnosis(
                    signal_id="signal_combined_resource_load",
                    issue_id=self.ISSUE_IDS["combined_load"],
                    category="system",
                    title="Совместная высокая нагрузка CPU и RAM",
                    explanation=(
                        "Процессор и оперативная память "
                        "длительное время находятся "
                        "под высокой нагрузкой."
                    ),
                    evidence=(
                        f"Средняя загрузка CPU: {avg_cpu:.1f}%. "
                        f"Среднее использование RAM: {avg_ram:.1f}%. "
                        f"Длительность наблюдения: {duration:.1f} сек. "
                        f"Высокая нагрузка CPU: "
                        f"{cpu_high_ratio * 100:.0f}% измерений; "
                        f"RAM: {ram_high_ratio * 100:.0f}%."
                    ),
                    possible_cause=(
                        "Возможна высокая общая нагрузка "
                        "со стороны одного или нескольких приложений."
                    ),
                    actions=[
                        "Проверить процессы с высоким потреблением CPU.",
                        "Проверить процессы с высоким потреблением RAM.",
                        "Сопоставить нагрузку с запущенными приложениями.",
                    ],
                    priority=1,
                    confidence=confidence,
                    confidence_reason=confidence_reason,
                )
            )

        # 2. Рост RAM при уменьшении доступной памяти.

        if ram_change >= 5 and available_change <= -0.5:
            confidence = (
                "medium"
                if ram_change >= 8 and available_change <= -1.0
                else "low"
            )
            confidence_reason = (
                "Рост RAM и снижение доступной памяти выражены "
                "достаточно сильно между временными участками."
                if confidence == "medium"
                else
                "Изменения лишь немного превышают минимальные "
                "пороги. Возможны кратковременные колебания; "
                "требуется дальнейшее наблюдение."
            )
            diagnoses.append(
                self._create_diagnosis(
                    signal_id="signal_ram_growth_with_available_drop",
                    issue_id=self.ISSUE_IDS["ram_growth"],
                    category="ram",
                    title="Рост использования RAM",
                    explanation=(
                        "Использование оперативной памяти "
                        "увеличивается, а доступный объём "
                        "одновременно уменьшается."
                    ),
                    evidence=(
                        f"Изменение RAM между участками: "
                        f"{ram_change:+.1f} п.п. "
                        f"Изменение доступной памяти: "
                        f"{available_change:+.2f} ГБ."
                    ),
                    possible_cause=(
                        "Возможен рост потребления памяти "
                        "запущенными приложениями. "
                        "Это ещё не доказывает утечку памяти."
                    ),
                    actions=[
                        "Проверить динамику потребления RAM.",
                        "Найти процессы с увеличивающимся потреблением.",
                        "Продолжить наблюдение за системой.",
                    ],
                    priority=2,
                    confidence=confidence,
                    confidence_reason=confidence_reason,
                )
            )

        # 3. Одновременный рост CPU и RAM.

        if cpu_change >= 15 and ram_change >= 8:
            confidence = (
                "medium"
                if cpu_change >= 20 and ram_change >= 12
                else "low"
            )
            confidence_reason = (
                "Рост обоих показателей заметно превышает "
                "минимальные пороги и подтверждается "
                "сравнением временных участков."
                if confidence == "medium"
                else
                "Одновременный рост едва достигает минимальных "
                "порогов. Пока недостаточно оснований считать "
                "его устойчивой общей тенденцией."
            )
            diagnoses.append(
                self._create_diagnosis(
                    signal_id="signal_joint_cpu_ram_growth",
                    issue_id=self.ISSUE_IDS["joint_growth"],
                    category="system",
                    title="Одновременный рост CPU и RAM",
                    explanation=(
                        "Медианные значения загрузки процессора "
                        "и использования оперативной памяти "
                        "увеличились за время наблюдения."
                    ),
                    evidence=(
                        f"Изменение CPU между участками: "
                        f"{cpu_change:+.1f} п.п. "
                        f"Изменение RAM: {ram_change:+.1f} п.п."
                    ),
                    possible_cause=(
                        "Возможно, запущено приложение, "
                        "которое одновременно использует "
                        "процессор и оперативную память."
                    ),
                    actions=[
                        "Проверить недавно запущенные приложения.",
                        "Сравнить потребление ресурсов процессами.",
                        "Проверить, сохраняется ли рост нагрузки.",
                    ],
                    priority=2,
                    confidence=confidence,
                    confidence_reason=confidence_reason,
                )
            )

        # 4. Низкий запас RAM.

        recent_count = max(
            3,
            math.ceil(count * 0.25)
        )

        recent_samples = samples[-recent_count:]

        low_available_ratio = sum(
            item["available_ram"] <= self.available_ram_limit
            and item["ram"] >= self.ram_limit
            for item in recent_samples
        ) / len(recent_samples)

        if low_available_ratio >= 0.6:
            confidence = (
                "medium"
                if (
                    low_available_ratio >= 0.8
                    and last["available_ram"]
                    <= max(0.1, self.available_ram_limit * 0.75)
                )
                else "low"
            )
            confidence_reason = (
                "Высокая загрузка RAM и низкий доступный объём "
                "повторялись в большинстве последних измерений."
                if confidence == "medium"
                else
                "Нехватка доступной RAM зафиксирована не во всех "
                "последних измерениях или запас памяти уже "
                "восстановился. Продолжайте наблюдение."
            )
            diagnoses.append(
                self._create_diagnosis(
                    signal_id="signal_low_available_ram",
                    issue_id=self.ISSUE_IDS["low_available_ram"],
                    category="ram",
                    title="Низкий запас оперативной памяти",
                    explanation=(
                        "В нескольких последних измерениях "
                        "использование RAM оставалось высоким, "
                        "а доступной памяти было мало."
                    ),
                    evidence=(
                        f"Последнее использование RAM: "
                        f"{last['ram']:.1f}%. "
                        f"Доступно: {last['available_ram']:.2f} ГБ. "
                        f"Подтверждение условия: "
                        f"{low_available_ratio * 100:.0f}% "
                        f"последних измерений."
                    ),
                    possible_cause=(
                        "Запущенные приложения могут занимать "
                        "значительную часть доступной памяти."
                    ),
                    actions=[
                        "Проверить наиболее ресурсоёмкие процессы.",
                        "Оценить необходимость одновременно "
                        "запущенных приложений.",
                    ],
                    priority=1,
                    confidence=confidence,
                    confidence_reason=confidence_reason,
                )
            )

        return diagnoses

    def reset(self):
        """Сбрасывает историю измерений."""
        self.history.clear()
