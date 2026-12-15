"""Human-readable presentation for Stage 2 summaries."""

from datetime import datetime, timezone


PATTERN_TITLES = {
    "high_cpu_usage": "Высокая загрузка CPU",
    "high_ram_usage": "Высокая загрузка RAM",
    "low_available_ram": "Нехватка доступной RAM",
    "high_disk_usage": "Высокая занятость диска",
    "low_disk_space": "Мало свободного места на диске",
}

CONFIDENCE_LABELS = {
    "high": "высокая уверенность",
    "medium": "средняя уверенность",
    "low": "низкая уверенность",
    "none": "уверенность не оценена",
}


def _format_timestamp(value):
    if not value:
        return "время неизвестно"
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.astimezone()
        return parsed.astimezone(timezone.utc).strftime("%d.%m.%Y %H:%M UTC")
    except (TypeError, ValueError):
        return str(value)


def _format_process_entry(item, metric):
    name = str(item.get("process_name") or "Неизвестный процесс")
    pid = item.get("process_pid")
    identity = f", PID {pid}" if pid is not None else ", старая запись по имени"
    median = item.get("median")
    p95 = item.get("p95")
    peak = item.get("peak")

    if metric == "cpu":
        values = (
            f"медиана {median:.1f}%, P95 {p95:.1f}%, пик {peak:.1f}%"
            if all(isinstance(value, (int, float)) for value in (median, p95, peak))
            else "недостаточно числовых данных"
        )
    else:
        values = (
            f"медиана {median:.0f} МБ, P95 {p95:.0f} МБ, пик {peak:.0f} МБ"
            if all(isinstance(value, (int, float)) for value in (median, p95, peak))
            else "недостаточно числовых данных"
        )

    high_usage = item.get("high_usage") or {}
    recurring = high_usage.get("recurring")
    recurrence_note = (
        "; высокая нагрузка повторялась"
        if recurring is True
        else ""
    )
    return f"  • {name}{identity}: {values}{recurrence_note}"


def _deduplicate_patterns(patterns):
    """Keep one presentation row per metric, preferring the strongest result."""
    selected = {}
    rank = {
        "recurring": 3,
        "not_recurring": 2,
        "insufficient_data": 1,
        "insufficient_coverage": 1,
    }

    for item in patterns:
        if not isinstance(item, dict):
            continue
        key = str(item.get("id") or item.get("metric") or "").strip()
        if not key:
            continue
        previous = selected.get(key)
        if previous is None or rank.get(item.get("status"), 0) > rank.get(previous.get("status"), 0):
            selected[key] = item

    return list(selected.values())


def _append_system_window(lines, system_patterns, window_name, window_title):
    window = (system_patterns.get("windows") or {}).get(window_name)
    if not isinstance(window, dict) or window.get("status") != "available":
        lines.append(f"{window_title}: пока недостаточно истории.")
        return

    patterns = _deduplicate_patterns(window.get("patterns") or [])
    recurring = [
        item for item in patterns
        if isinstance(item, dict) and item.get("status") == "recurring"
    ]
    evaluated = [
        item for item in patterns
        if isinstance(item, dict) and item.get("status") in ("recurring", "not_recurring")
    ]
    insufficient = [
        item for item in patterns
        if isinstance(item, dict)
        and item.get("status") in ("insufficient_data", "insufficient_coverage")
    ]

    lines.append(f"{window_title}:")
    if recurring:
        lines.append("Повторяющиеся отклонения:")
        for item in recurring:
            title = PATTERN_TITLES.get(
                item.get("id"),
                str(item.get("id") or item.get("metric") or "Системный показатель"),
            )
            confidence = CONFIDENCE_LABELS.get(
                item.get("confidence"),
                CONFIDENCE_LABELS["none"],
            )
            lines.append(
                f"  • {title}: {item.get('observations', 0)} наблюдений "
                f"в {item.get('time_buckets', 0)} временных интервалах "
                f"({confidence})"
            )
    elif evaluated:
        lines.append("Повторяющихся превышений заданных порогов не выявлено среди оценённых показателей.")
    else:
        lines.append("Пока нет показателей с достаточным количеством данных.")

    if insufficient:
        names = [
            PATTERN_TITLES.get(item.get("id"), str(item.get("metric", "показатель")))
            for item in insufficient
        ]
        lines.append("Недостаточно данных: " + ", ".join(names) + ".")


def format_long_term_summary(result):
    """Format Stage 2 output without turning insufficient data into a clean bill of health."""
    if not isinstance(result, dict):
        return "Долгосрочная аналитика пока недоступна."

    source = result.get("source") or {}
    system_count = source.get("system_samples", 0)
    process_count = source.get("process_samples", 0)
    bucket_seconds = source.get("bucket_seconds")
    mode = source.get("process_identity_mode", "unknown")

    try:
        system_count = max(0, int(system_count))
    except (TypeError, ValueError, OverflowError):
        system_count = 0
    try:
        process_count = max(0, int(process_count))
    except (TypeError, ValueError, OverflowError):
        process_count = 0

    interval_label = (
        f"{int(bucket_seconds) // 60} мин."
        if isinstance(bucket_seconds, (int, float)) and bucket_seconds >= 60
        else (f"{bucket_seconds} сек." if bucket_seconds else "неизвестный интервал")
    )
    lines = [
        f"Сжатая история: {system_count} системных интервалов, "
        f"{process_count} наблюдений процессов ({interval_label})."
    ]
    reference_timestamp = source.get("reference_timestamp")
    if reference_timestamp:
        lines.append(
            "Опорное время последнего интервала: "
            + _format_timestamp(reference_timestamp)
            + f" (интервал {interval_label})."
        )

    if mode == "pid_start_time":
        lines.append("Идентификация процессов: PID + время запуска.")
    elif mode == "legacy_name_only":
        lines.append("Идентификация процессов: по имени для старых записей.")
    elif mode == "mixed":
        lines.append("Идентификация процессов: PID + время запуска для новых записей, имя для старой истории.")
    else:
        lines.append("История процессов пока не накоплена.")

    system_patterns = result.get("system_patterns") or {}
    _append_system_window(
        lines,
        system_patterns,
        "24h",
        "Повторяющиеся системные события за 24 часа",
    )
    _append_system_window(
        lines,
        system_patterns,
        "7d",
        "Повторяющиеся системные события за 7 дней",
    )

    process_summary = result.get("process_summaries") or {}
    process_window = (process_summary.get("windows") or {}).get("24h") or {}
    rankings = process_window.get("rankings") or {}

    lines.append("Процессы за 24 часа:")
    cpu_ranking = rankings.get("cpu") or []
    memory_ranking = rankings.get("memory") or []

    if cpu_ranking:
        lines.append("По CPU:")
        lines.extend(
            _format_process_entry(item, "cpu")
            for item in cpu_ranking[:3]
        )
    else:
        lines.append("  • По CPU пока недостаточно данных для рейтинга.")

    if memory_ranking:
        lines.append("По RAM:")
        lines.extend(
            _format_process_entry(item, "memory")
            for item in memory_ranking[:3]
        )
    else:
        lines.append("  • По RAM пока недостаточно данных для рейтинга.")

    lines.append(
        "Примечание: это статистика наблюдений, а не доказательство неисправности "
        "или утечки памяти. Отсутствие записи о процессе не означает нулевое потребление."
    )
    return "\n".join(lines)
