"""Russian presentation for Stage 3's personal load baselines."""

from datetime import datetime


CONTEXT_LABELS = {
    "low_load": "Низкая нагрузка",
    "moderate_load": "Умеренная нагрузка",
    "high_load": "Высокая нагрузка",
    "unknown": "Не определён",
}

CONFIDENCE_LABELS = {
    "none": "пока не оценена",
    "low": "низкая",
    "medium": "средняя",
    "high": "высокая",
}

COMPARISON_LABELS = {
    "higher_than_usual": "выше привычного",
    "lower_than_usual": "ниже привычного",
    "within_usual_range": "в привычном диапазоне",
    "baseline_not_ready": "норма ещё накапливается",
    "unavailable": "текущие данные недоступны",
}

METRIC_LABELS = {
    "cpu_percent": ("CPU", "%", "п.п."),
    "ram_percent": ("RAM", "%", "п.п."),
    "ram_available_gb": ("Доступная RAM", " ГиБ", " ГиБ"),
    "disk_used_percent": ("Занято на диске", "%", "п.п."),
    "disk_free_gb": ("Свободно на диске", " ГиБ", " ГиБ"),
}


def _number(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def _confidence(value):
    return CONFIDENCE_LABELS.get(value, CONFIDENCE_LABELS["none"])


def _format_timestamp(value):
    if not value:
        return "время неизвестно"
    try:
        text = str(value).strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        parsed = datetime.fromisoformat(text)
        if parsed.tzinfo is None:
            parsed = parsed.astimezone()
        return parsed.astimezone().strftime("%d.%m.%Y %H:%M:%S")
    except (TypeError, ValueError, OverflowError):
        return "время неизвестно"


def _append_saved_baselines(lines, baselines):
    contexts = baselines.get("contexts", {})
    if not isinstance(contexts, dict):
        return

    for context in ("low_load", "moderate_load", "high_load"):
        context_data = contexts.get(context, {})
        metrics = context_data.get("metrics", {})
        ready = [
            (metric, label)
            for metric, label in METRIC_LABELS.items()
            if (
                isinstance(metrics.get(metric), dict)
                and metrics[metric].get("status") == "ready"
                and _number(metrics[metric].get("median")) is not None
            )
        ]
        if not ready:
            continue

        title = CONTEXT_LABELS.get(context, context)
        lines.append(f"Накопленная норма — {title.lower()}:")
        for metric, (label, unit, _) in ready:
            baseline = metrics[metric]
            median_value = _number(baseline.get("median"))
            p90_value = _number(baseline.get("p90"))
            line = f"{label}: обычно {median_value:.1f}{unit}"
            if p90_value is not None:
                line += f", P90 {p90_value:.1f}{unit}"
            line += (
                f", уверенность нормы: "
                f"{_confidence(baseline.get('confidence'))}."
            )
            lines.append(line)


def format_device_context_summary(analysis):
    """Format learned context baselines and deviations without diagnostic claims."""
    if not isinstance(analysis, dict):
        return "Индивидуальная аналитика пока недоступна."

    source = analysis.get("source", {})
    load = analysis.get("load_context", {})
    baselines = analysis.get("baselines", {})
    comparison = analysis.get("comparison", {})

    context = load.get("context", "unknown")
    context_label = CONTEXT_LABELS.get(context, CONTEXT_LABELS["unknown"])
    lines = [
        f"Текущий контекст нагрузки: {context_label}",
        (
            "Уверенность классификации: "
            f"{_confidence(load.get('confidence', 'none'))}"
        ),
        (
            f"Сохранено наблюдений: {source.get('samples', 0)}; "
            f"с контекстом: {source.get('classified_samples', 0)}."
        ),
    ]

    latest_timestamp = source.get("latest_timestamp")
    if latest_timestamp:
        lines.append(
            "Последнее наблюдение (местное время): "
            + _format_timestamp(latest_timestamp)
            + "."
        )

    history_status = source.get("history_status")
    if history_status == "stale":
        age = _number(source.get("latest_age_seconds"))
        if age is not None and age >= 0:
            age_text = (
                f" Последняя запись была примерно {age:.0f} сек. назад."
                if age < 60
                else f" Последняя запись была примерно {age / 60:.0f} мин. назад."
            )
        else:
            age_text = ""
        lines.append(
            "История устарела: текущая нагрузка не определена. "
            "Ожидается новое измерение." + age_text
        )

    counts = source.get("context_counts", {})
    if isinstance(counts, dict) and counts:
        count_text = ", ".join(
            f"{CONTEXT_LABELS.get(name, name)}: {count}"
            for name, count in sorted(counts.items())
        )
        lines.append("Распределение истории: " + count_text)

    lines.append("")
    if context not in ("low_load", "moderate_load", "high_load"):
        lines.append(
            "Сравнение с индивидуальной нормой пока недоступно: "
            "сначала нужно уверенно определить текущую нагрузку."
        )
        if history_status == "stale":
            _append_saved_baselines(lines, baselines)
    else:
        context_data = baselines.get("contexts", {}).get(context, {})
        metrics = context_data.get("metrics", {})
        lines.append(
            f"Индивидуальная норма — {context_label.lower()}:"
        )

        for metric, (label, unit, delta_unit) in METRIC_LABELS.items():
            baseline = metrics.get(metric, {})
            sample_count = baseline.get("sample_count", 0)
            status = baseline.get("status", "insufficient_samples")
            median_value = _number(baseline.get("median"))
            p90_value = _number(baseline.get("p90"))

            if status != "ready" or median_value is None:
                if status == "insufficient_span":
                    detail = "нужно больше времени наблюдения"
                elif status == "insufficient_coverage":
                    detail = "не хватает равномерных измерений внутри сессий"
                else:
                    detail = "накапливаются измерения"
                lines.append(f"{label}: {detail} ({sample_count} наблюдений).")
                continue

            line = f"{label}: обычно {median_value:.1f}{unit}"
            if p90_value is not None:
                line += f", P90 {p90_value:.1f}{unit}"

            current = comparison.get("metrics", {}).get(metric, {})
            comparison_status = current.get("status", "unavailable")
            comparison_label = COMPARISON_LABELS.get(
                comparison_status,
                "сравнение недоступно",
            )
            difference = _number(current.get("difference"))
            if difference is not None:
                line += (
                    f"; сейчас {current.get('current'):.1f}{unit} — "
                    f"{comparison_label} ({difference:+.1f}{delta_unit})"
                )
            else:
                line += f"; {comparison_label}"
            line += f", уверенность нормы: {_confidence(baseline.get('confidence'))}."
            lines.append(line)

    lines.extend([
        "",
        "Это сравнение с историей устройства, а не диагноз неисправности.",
        "Критерии системной диагностики и предупреждения от этого блока не меняются.",
    ])
    return "\n".join(lines)
