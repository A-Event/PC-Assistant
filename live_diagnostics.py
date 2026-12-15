
import math


SOURCE = "live_diagnostics"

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

CONFIDENCE_ORDER = {
    "low": 1,
    "medium": 2,
    "high": 3,
}

LEVEL_ORDER = {
    "normal": 0,
    "info": 1,
    "warning": 2,
    "critical": 3,
}


def _safe_priority(value):
    """Допустимы только целые приоритеты 1, 2 и 3."""
    if isinstance(value, bool) or not isinstance(value, int):
        return 2

    if value not in PRIORITY_LABELS:
        return 2

    return value


def _safe_number(value, default=None):
    """Преобразует значение в конечное число."""
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default

    if not math.isfinite(number):
        return default

    return number

def _safe_streak(value):
    """Принимает только неотрицательный целочисленный счётчик."""
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return value if value >= 0 else 0


def _safe_process(process, metric):
    """Безопасно получает данные процесса."""
    if not isinstance(process, dict):
        return None

    name = process.get("name")
    value = _safe_number(process.get(metric))

    if not isinstance(name, str) or not name.strip():
        return None

    if value is None or value < 0:
        return None

    return {
        "name": name.strip(),
        "value": value,
    }


def _normalize_actions(actions):
    """Приводит рекомендации к списку строк."""
    if isinstance(actions, str):
        actions = [actions]

    if not isinstance(actions, (list, tuple)):
        return []

    result = []

    for action in actions:
        if isinstance(action, str) and action.strip():
            if action not in result:
                result.append(action)

    return result


def make_diagnosis(
    category,
    level,
    priority,
    confidence,
    confidence_reason,
    title,
    explanation,
    evidence,
    possible_cause,
    actions,
    issue_id=None,
    signal_id=None,
    source=SOURCE,
):
    """Создаёт диагностический сигнал единого формата."""

    priority = _safe_priority(priority)

    if confidence not in CONFIDENCE_LABELS:
        confidence = "low"

    if level not in LEVEL_ORDER:
        level = "info"

    return {
        "category": str(category),
        "issue_id": issue_id,
        "signal_id": signal_id,
        "source": source,

        "level": level,

        "priority": priority,
        "priority_label": PRIORITY_LABELS[priority],

        "confidence": confidence,
        "confidence_label": CONFIDENCE_LABELS[confidence],
        "confidence_reason": str(confidence_reason),

        "title": str(title),
        "explanation": str(explanation),
        "evidence": str(evidence),
        "possible_cause": str(possible_cause),

        "actions": _normalize_actions(actions),
    }


def _make_insufficient_data_diagnosis():
    return make_diagnosis(
        category="system",
        issue_id="insufficient_system_metrics",
        signal_id="signal_invalid_system_metrics",
        level="info",
        priority=3,
        confidence="low",
        confidence_reason=(
            "Недостаточно корректных данных "
            "для достоверной оценки состояния системы."
        ),
        title="Недостаточно данных для диагностики",
        explanation=(
            "Не удалось получить корректные значения "
            "основных системных показателей."
        ),
        evidence=(
            "Одно или несколько входных значений "
            "отсутствуют либо имеют некорректный формат."
        ),
        possible_cause=(
            "Возможна временная недоступность системных показателей."
        ),
        actions=[
            "Продолжить мониторинг.",
            "Проверить получение системных показателей.",
        ],
    )


def analyze_system(
    cpu,
    ram,
    available_ram,
    cpu_high_streak,
    by_cpu,
    by_ram,
    cpu_limit,
    ram_limit,
    ram_pressure_streak=0,
    disk_used_percent=None,
    disk_free_gb=None,
    disk_limit=90,
):
    """Анализирует состояние CPU и RAM."""

    cpu = _safe_number(cpu)
    ram = _safe_number(ram)
    available_ram = _safe_number(available_ram)

    cpu_limit = _safe_number(cpu_limit)
    ram_limit = _safe_number(ram_limit)

    cpu_high_streak = _safe_streak(cpu_high_streak)
    ram_pressure_streak = _safe_streak(ram_pressure_streak)

    valid_metrics = (
        cpu is not None
        and ram is not None
        and available_ram is not None
        and cpu_limit is not None
        and ram_limit is not None
        and 0 <= cpu <= 100
        and 0 <= ram <= 100
        and available_ram >= 0
        and 0 < cpu_limit <= 100
        and 0 < ram_limit <= 100
    )

    if not valid_metrics:
        return [_make_insufficient_data_diagnosis()]

    diagnoses = []

    top_cpu = (
        _safe_process(by_cpu[0], "cpu")
        if isinstance(by_cpu, (list, tuple)) and by_cpu
        else None
    )

    top_ram = (
        _safe_process(by_ram[0], "memory")
        if isinstance(by_ram, (list, tuple)) and by_ram
        else None
    )

    # CPU

    if cpu >= cpu_limit and cpu_high_streak >= 8:

        confidence = "medium"

        confidence_reason = (
            "Повышенная загрузка CPU сохраняется "
            "на протяжении нескольких измерений. "
            "Для подтверждения причины необходимы "
            "дополнительные данные."
        )

        possible_cause = (
            "Повышенная нагрузка со стороны "
            "запущенных процессов."
        )

        evidence = (
            f"CPU: {cpu:.1f}%. "
            f"Порог профиля: {cpu_limit:.1f}%. "
            f"Количество последовательных измерений: "
            f"{int(cpu_high_streak)}."
        )

        if top_cpu and top_cpu["value"] >= 5:
            possible_cause = (
                f"Заметную нагрузку создаёт процесс "
                f"{top_cpu['name']}. "
                f"Это указывает на его вклад в нагрузку, "
                f"но не доказывает, что он является "
                f"единственной причиной."
            )

            evidence += (
                f" Наиболее нагружающий процесс: "
                f"{top_cpu['name']} "
                f"({top_cpu['value']:.1f}% CPU)."
            )

        priority = 2

        if cpu >= 95:
            priority = 1

        # Высокая уверенность требует не только сильной,
        # но и более продолжительной нагрузки.
        if cpu >= 95 and cpu_high_streak >= 16:
            confidence = "high"
            confidence_reason = (
                "Очень высокая загрузка CPU сохраняется "
                "на протяжении длительной серии измерений. "
                "Это надёжно подтверждает сам факт устойчивой "
                "нагрузки, но не устанавливает её первопричину."
            )

        diagnoses.append(
            make_diagnosis(
                category="cpu",
                issue_id="cpu_pressure",
                signal_id="signal_cpu_sustained_high",
                level="warning",
                priority=priority,
                confidence=confidence,
                confidence_reason=confidence_reason,
                title="Продолжительная высокая нагрузка CPU",
                explanation=(
                    "Процессор продолжительное время работает "
                    "с нагрузкой выше установленного порога. "
                    "Это может снижать отзывчивость системы."
                ),
                evidence=evidence,
                possible_cause=possible_cause,
                actions=[
                    "Проверить процессы с высокой нагрузкой CPU.",
                    "Убедиться, что нагрузка соответствует выполняемым задачам.",
                    "Понаблюдать, сохраняется ли повышенная нагрузка.",
                ],
            )
        )

    # RAM

    ram_warning = (
        (
            ram >= ram_limit
            or available_ram <= 1.5
        )
        and ram_pressure_streak >= 8
    )

    if ram_warning:

        evidence = (
            f"RAM: {ram:.1f}%. "
            f"Порог профиля: {ram_limit:.1f}%. "
            f"Доступно RAM: {available_ram:.2f} ГБ. "
            f"Последовательных измерений давления: "
            f"{ram_pressure_streak}."
        )

        possible_cause = (
            "Оперативная память активно используется "
            "запущенными приложениями и системными процессами."
        )

        confidence = "medium"

        confidence_reason = (
            "Обнаружен признак повышенной нагрузки "
            "на оперативную память. Для определения "
            "конкретной причины необходим дополнительный анализ."
        )

        if top_ram and top_ram["value"] > 0:

            evidence += (
                f" Наибольшее потребление среди процессов: "
                f"{top_ram['name']} "
                f"({top_ram['value']:.1f} МБ)."
            )

            possible_cause = (
                f"Наибольший объём памяти среди проверенных "
                f"процессов использует {top_ram['name']}. "
                f"Это не доказывает неисправность процесса "
                f"или то, что именно он вызывает нехватку памяти."
            )

        priority = 2

        if (
            ram_pressure_streak >= 16
            and (
                (available_ram <= 0.5 and ram >= ram_limit)
                or (ram >= 97 and available_ram <= 1.0)
            )
        ):
            priority = 1
            confidence = "high"

            confidence_reason = (
                "Очень высокая загрузка RAM сочетается "
                "с критически малым доступным объёмом памяти "
                "и сохраняется на протяжении длительной серии "
                "измерений. Это подтверждает серьёзное давление "
                "на память, но не определяет конкретный процесс-причину."
            )

        diagnoses.append(
            make_diagnosis(
                category="ram",
                issue_id="ram_pressure",
                signal_id="signal_ram_high_usage",
                level="warning",
                priority=priority,
                confidence=confidence,
                confidence_reason=confidence_reason,
                title="Высокое использование оперативной памяти",
                explanation=(
                    "Оперативная память используется интенсивно. "
                    "При дальнейшем снижении доступного объёма "
                    "система может начать работать медленнее."
                ),
                evidence=evidence,
                possible_cause=possible_cause,
                actions=[
                    "Проверить процессы с высоким потреблением RAM.",
                    "Закрыть приложения, которые сейчас не нужны.",
                    "Понаблюдать, продолжает ли расти использование памяти.",
                ],
            )
        )

    # Системный диск. Эти показатели необязательны для старых вызовов,
    # но если они переданы, проверяем и их.
    disk_percent = _safe_number(disk_used_percent)
    disk_free = _safe_number(disk_free_gb)
    normalized_disk_limit = _safe_number(disk_limit, 90)
    disk_evaluated = (
        disk_percent is not None
        and disk_free is not None
        and 0 <= disk_percent <= 100
        and disk_free >= 0
        and normalized_disk_limit is not None
        and 0 < normalized_disk_limit <= 100
    )

    if (
        disk_evaluated
        and (
            disk_percent >= normalized_disk_limit
            or disk_free <= 5.0
        )
    ):
        critical = disk_percent >= 97 or disk_free <= 2.0
        diagnoses.append(
            make_diagnosis(
                category="disk",
                issue_id="disk_space_pressure",
                signal_id="signal_system_disk_low_space",
                level="critical" if critical else "warning",
                priority=1 if critical else 2,
                confidence="high",
                confidence_reason=(
                    "Занятое и свободное место получены напрямую "
                    "из системного показателя диска."
                ),
                title="Заканчивается свободное место на системном диске",
                explanation=(
                    "На системном диске осталось мало свободного "
                    "места. Это может мешать обновлениям, установке "
                    "программ и сохранению файлов."
                ),
                evidence=(
                    f"Занято: {disk_percent:.1f}%. "
                    f"Свободно: {disk_free:.2f} ГБ. "
                    f"Порог профиля: {normalized_disk_limit:.1f}%."
                ),
                possible_cause=(
                    "Место могут занимать приложения, временные файлы, "
                    "загрузки и пользовательские данные."
                ),
                actions=[
                    "Проверьте категории файлов, занимающих место.",
                    "Удаляйте только те файлы, назначение которых известно.",
                    "При необходимости перенесите крупные личные файлы на другой накопитель.",
                ],
            )
        )

    # Нормальное состояние

    if not diagnoses:
        diagnoses.append(
            make_diagnosis(
                category="system",
                issue_id="system_normal_state",
                signal_id="signal_no_threshold_breach",
                level="normal",
                priority=3,
                confidence="medium",
                confidence_reason=(
                    "В проверенных показателях не обнаружены "
                    "отклонения от установленных правил. "
                    + (
                        "Показатели системного диска также доступны."
                        if disk_evaluated
                        else "Системный диск в этой проверке не оценён."
                    )
                ),
                title="Отклонений в проверенных показателях не обнаружено",
                explanation=(
                    "Текущие показатели CPU и RAM не превышают "
                    "установленные пороги. "
                    + (
                        "Системный диск также проверен."
                        if disk_evaluated
                        else "Данные системного диска не получены, поэтому он не оценён."
                    )
                ),
                evidence=(
                    f"CPU: {cpu:.1f}%. "
                    f"RAM: {ram:.1f}%. "
                    f"Доступно RAM: {available_ram:.2f} ГБ. "
                    + (
                        f"Занято на диске: {disk_percent:.1f}%; "
                        f"свободно: {disk_free:.2f} ГБ."
                        if disk_evaluated
                        else "Системный диск не оценён: данные или настройки порога недоступны."
                    )
                ),
                possible_cause=(
                    "Проверенные показатели находятся "
                    "в пределах установленных порогов."
                ),
                actions=[
                    "Продолжить наблюдение за состоянием компьютера.",
                ],
            )
        )

    return diagnoses


def merge_diagnoses(diagnoses):
    """
    Устаревающий совместимый механизм объединения.

    Основной механизм — DiagnosticEngine.
    Объединение выполняется только по одинаковому issue_id.
    Уверенность не повышается автоматически.
    """

    if not diagnoses:
        return []

    grouped = {}
    independent = []

    for diagnosis in diagnoses:

        if not isinstance(diagnosis, dict):
            continue

        diagnosis = dict(diagnosis)

        diagnosis["priority"] = _safe_priority(
            diagnosis.get("priority", 2)
        )

        issue_id = diagnosis.get("issue_id")

        if not isinstance(issue_id, str) or not issue_id.strip():
            independent.append(diagnosis)
            continue

        issue_id = issue_id.strip()

        if issue_id not in grouped:
            grouped[issue_id] = diagnosis
            continue

        existing = grouped[issue_id]

        for field in ("evidence", "explanation", "possible_cause"):
            old_value = existing.get(field, "")
            new_value = diagnosis.get(field, "")

            if (
                isinstance(new_value, str)
                and new_value
                and new_value not in old_value
            ):
                existing[field] = (
                    f"{old_value} Дополнительный сигнал: {new_value}"
                    if old_value
                    else new_value
                )

        old_priority = _safe_priority(
            existing.get("priority", 2)
        )
        new_priority = _safe_priority(
            diagnosis.get("priority", 2)
        )

        existing["priority"] = min(
            old_priority,
            new_priority,
        )

        existing["priority_label"] = PRIORITY_LABELS[
            existing["priority"]
        ]

        old_confidence = existing.get("confidence", "low")
        new_confidence = diagnosis.get("confidence", "low")

        old_rank = CONFIDENCE_ORDER.get(old_confidence, 1)
        new_rank = CONFIDENCE_ORDER.get(new_confidence, 1)

        conservative_confidence = (
            old_confidence
            if old_rank <= new_rank
            else new_confidence
        )

        existing["confidence"] = conservative_confidence
        existing["confidence_label"] = CONFIDENCE_LABELS[
            conservative_confidence
        ]

        existing["actions"] = _normalize_actions(
            existing.get("actions", [])
        )

        for action in _normalize_actions(
            diagnosis.get("actions", [])
        ):
            if action not in existing["actions"]:
                existing["actions"].append(action)

        for field, value in (
            ("signal_ids", diagnosis.get("signal_id")),
            ("sources", diagnosis.get("source")),
        ):
            current = existing.get(field, [])

            if not isinstance(current, list):
                current = []

            if value and value not in current:
                current.append(value)

            existing[field] = current

        old_level = existing.get("level", "info")
        new_level = diagnosis.get("level", "info")

        if (
            LEVEL_ORDER.get(new_level, 1)
            > LEVEL_ORDER.get(old_level, 1)
        ):
            existing["level"] = new_level

    result = list(grouped.values()) + independent

    result.sort(
        key=lambda item: (
            -LEVEL_ORDER.get(item.get("level"), 1),
            _safe_priority(item.get("priority", 2)),
        )
    )

    return result
