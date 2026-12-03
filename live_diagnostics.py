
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


def _safe_number(value, default=None):
    """Преобразует значение в конечное число."""

    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default

    if not math.isfinite(number):
        return default

    return number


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
    """
    Создаёт диагностический сигнал единого формата.

    issue_id  — идентификатор проблемы.
    signal_id — идентификатор конкретного сигнала.
    source    — источник диагностического сигнала.
    """

    if priority not in PRIORITY_LABELS:
        priority = 3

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
):
    """
    Анализирует состояние CPU и RAM.

    Сохраняет совместимость с существующим live_monitor.py.
    Все результаты возвращаются в едином формате.
    """

    cpu = _safe_number(cpu)
    ram = _safe_number(ram)
    available_ram = _safe_number(available_ram)

    cpu_limit = _safe_number(cpu_limit)
    ram_limit = _safe_number(ram_limit)

    cpu_high_streak = _safe_number(cpu_high_streak, 0)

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

    # =====================================
    # CPU
    # =====================================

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

    # =====================================
    # RAM
    # =====================================

    ram_warning = (
        ram >= ram_limit
        or available_ram <= 1.5
    )

    if ram_warning:

        evidence = (
            f"RAM: {ram:.1f}%. "
            f"Порог профиля: {ram_limit:.1f}%. "
            f"Доступно RAM: {available_ram:.2f} ГБ."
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

        if available_ram <= 0.5 or ram >= 97:
            priority = 1
            confidence = "high"

            confidence_reason = (
                "Критически низкий доступный объём памяти "
                "или крайне высокая загрузка RAM "
                "подтверждают серьёзную нехватку ресурсов."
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

    # =====================================
    # НОРМАЛЬНОЕ СОСТОЯНИЕ
    # =====================================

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
                    "В проверяемых показателях "
                    "не обнаружены отклонения "
                    "от установленных правил."
                ),
                title="Серьёзных отклонений не обнаружено",
                explanation=(
                    "Текущие показатели CPU и RAM "
                    "не указывают на проблемы "
                    "по проверяемым правилам."
                ),
                evidence=(
                    f"CPU: {cpu:.1f}%. "
                    f"RAM: {ram:.1f}%. "
                    f"Доступно RAM: {available_ram:.2f} ГБ."
                ),
                possible_cause=(
                    "Состояние системы находится "
                    "в пределах установленных порогов."
                ),
                actions=[
                    "Продолжить наблюдение за состоянием компьютера.",
                ],
            )
        )

    return diagnoses


# =====================================
# УСТАРЕВАЮЩИЙ МЕХАНИЗМ ОБЪЕДИНЕНИЯ
# =====================================

def merge_diagnoses(diagnoses):
    """
    Совместимый вспомогательный механизм.

    ВАЖНО:
    Основным механизмом объединения должен быть DiagnosticEngine.

    Здесь объединяются только записи с одинаковым непустым issue_id.
    Записи без issue_id никогда не объединяются между собой.
    Уверенность автоматически не повышается.
    """

    if not diagnoses:
        return []

    grouped = {}
    independent = []

    for index, diagnosis in enumerate(diagnoses):

        if not isinstance(diagnosis, dict):
            continue

        issue_id = diagnosis.get("issue_id")

        if not isinstance(issue_id, str) or not issue_id.strip():
            independent.append(dict(diagnosis))
            continue

        issue_id = issue_id.strip()

        if issue_id not in grouped:
            grouped[issue_id] = dict(diagnosis)
            continue

        existing = grouped[issue_id]

        # Объединение текстовых доказательств.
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

        # Сохраняем наиболее высокий приоритет.
        old_priority = existing.get("priority", 3)
        new_priority = diagnosis.get("priority", 3)

        if old_priority not in PRIORITY_LABELS:
            old_priority = 3

        if new_priority not in PRIORITY_LABELS:
            new_priority = 3

        existing["priority"] = min(
            old_priority,
            new_priority,
        )

        existing["priority_label"] = PRIORITY_LABELS[
            existing["priority"]
        ]

        # Уверенность объединённого диагноза
        # не может превышать уверенность слабейшего сигнала.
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

        # Объединяем рекомендации.
        existing["actions"] = _normalize_actions(
            existing.get("actions", [])
        )

        for action in _normalize_actions(
            diagnosis.get("actions", [])
        ):
            if action not in existing["actions"]:
                existing["actions"].append(action)

        # Объединяем сведения об источниках и сигналах.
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

        # Сохраняем наиболее серьёзный уровень.
        old_level = existing.get("level", "info")
        new_level = diagnosis.get("level", "info")

        if LEVEL_ORDER.get(new_level, 1) > LEVEL_ORDER.get(old_level, 1):
            existing["level"] = new_level

    result = list(grouped.values()) + independent

    result.sort(
        key=lambda item: (
            -LEVEL_ORDER.get(item.get("level"), 1),
            item.get("priority", 3),
        )
    )

    return result
