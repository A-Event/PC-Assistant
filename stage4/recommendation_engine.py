"""Deterministic, context-aware Stage 4 recommendation ranking.

The engine consumes existing Stage 1 findings and optional Stage 2/3 context.
It never creates diagnoses, changes their severity, or executes system actions.
"""

from datetime import datetime, timezone
import math

from pc_assistant.stage4.recommendation_catalog import (
    GENERIC_TEMPLATE,
    ISSUE_METRICS,
    ISSUE_PATTERNS,
    TEMPLATES,
)


LEVEL_SCORE = {"critical": 300, "warning": 200}
PRIORITY_SCORE = {1: 30, 2: 20, 3: 10}
CONFIDENCE_SCORE = {"high": 12, "medium": 7, "low": 2}

LOAD_LABELS = {
    "low_load": "низкая нагрузка",
    "moderate_load": "умеренная нагрузка",
    "high_load": "высокая нагрузка",
}
METRIC_LABELS = {
    "cpu_percent": "CPU",
    "ram_percent": "RAM",
    "ram_available_gb": "доступная RAM",
    "disk_free_gb": "свободное место на диске",
}
PATTERN_LABELS = {
    "high_cpu_usage": "высокая загрузка CPU",
    "high_ram_usage": "высокое использование RAM",
    "low_available_ram": "малый объём доступной RAM",
    "high_disk_usage": "высокая занятость диска",
    "low_disk_space": "малый объём свободного места",
}

DEFAULT_STAGE2_MAX_AGE_SECONDS = 600.0
MIN_PROCESS_HISTORY_SAMPLES = 6
MIN_PROCESS_HISTORY_COVERAGE = 0.5
FUTURE_TIMESTAMP_TOLERANCE_SECONDS = 30.0


def _number(value, minimum=None, maximum=None):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(number):
        return None
    if minimum is not None and number < minimum:
        return None
    if maximum is not None and number > maximum:
        return None
    return number


def _text(value, limit=120):
    if not isinstance(value, str):
        return ""
    return " ".join(value.replace("\x00", "").split())[:limit]


def _timestamp(value):
    try:
        if isinstance(value, datetime):
            parsed = value
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            number = _number(value)
            if number is None:
                return None
            parsed = datetime.fromtimestamp(number, tz=timezone.utc)
        elif isinstance(value, str):
            text = value.strip()
            if not text:
                return None
            if text.endswith("Z"):
                text = text[:-1] + "+00:00"
            parsed = datetime.fromisoformat(text)
        else:
            return None
    except (OverflowError, OSError, TypeError, ValueError):
        return None

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _fresh_stage2_section(history, section_name, now_utc, max_age_seconds):
    """Return one Stage 2 section only while its own source timestamp is fresh."""
    if not isinstance(history, dict):
        return None
    section = history.get(section_name)
    if not isinstance(section, dict):
        return None

    reference_value = section.get("reference_timestamp")
    if not reference_value and section_name == "system_patterns":
        source = history.get("source", {})
        if isinstance(source, dict):
            reference_value = source.get("reference_timestamp")

    reference = _timestamp(reference_value)
    current = (
        _timestamp(now_utc)
        if now_utc is not None
        else datetime.now(timezone.utc)
    )
    max_age = _number(max_age_seconds, minimum=0)
    if reference is None or current is None or max_age is None:
        return None

    age = (current - reference).total_seconds()
    if not (-FUTURE_TIMESTAMP_TOLERANCE_SECONDS <= age <= max_age):
        return None
    return section


def _issue_id(diagnosis):
    value = diagnosis.get("issue_id")
    if isinstance(value, str) and value.strip():
        return value.strip()
    category = diagnosis.get("category")
    if not isinstance(category, str):
        return "unknown_issue"
    return {
        "cpu": "cpu_pressure",
        "ram": "ram_pressure",
        "disk": "disk_space_pressure",
    }.get(category, "unknown_issue")


def _normalize_instances(raw_instances):
    if not isinstance(raw_instances, (list, tuple)):
        return []

    result = []
    seen = set()
    for item in raw_instances:
        if not isinstance(item, dict):
            continue
        pid_value = _number(item.get("pid"), minimum=1)
        create_time = _number(item.get("create_time"), minimum=0)
        if (
            pid_value is None
            or not pid_value.is_integer()
            or create_time is None
        ):
            continue
        identity = (int(pid_value), round(create_time, 2))
        if identity in seen:
            continue
        seen.add(identity)
        result.append({
            "pid": int(pid_value),
            "create_time": create_time,
        })
    return result


def _fresh_processes(snapshot, now_monotonic, max_age_seconds):
    """Sanitize process data only when its monotonic timestamp is fresh."""
    empty = {"by_cpu": [], "by_ram": []}
    if not isinstance(snapshot, dict):
        return empty

    stamp = _number(snapshot.get("timestamp"))
    now = _number(now_monotonic)
    max_age = _number(max_age_seconds, minimum=0)
    if stamp is None or now is None or max_age is None:
        return empty

    age = now - stamp
    if age < -1.0 or age > max_age:
        return empty

    result = {}
    for key, metric, upper in (
        ("by_cpu", "cpu_percent", 1000.0),
        ("by_ram", "memory_mb", None),
    ):
        rows = snapshot.get(key, [])
        if not isinstance(rows, (list, tuple)):
            rows = []

        normalized = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            name = _text(row.get("name"))
            value = _number(row.get(metric), minimum=0, maximum=upper)
            if not name or value is None:
                continue
            normalized.append({
                "name": name,
                metric: value,
                "instances": _normalize_instances(row.get("instances")),
            })
        normalized.sort(key=lambda item: item[metric], reverse=True)
        result[key] = normalized

    return result


def _current_instances_by_name(processes, list_key):
    result = {}
    for item in processes.get(list_key, []):
        name = item["name"].casefold()
        result.setdefault(name, set()).update(
            (instance["pid"], round(instance["create_time"], 2))
            for instance in item["instances"]
        )
    return result


def _same_process_instance(historical, current_instances):
    """Match by name, PID, and start time; PID or name alone is insufficient."""
    name = _text(historical.get("process_name")).casefold()
    pid_value = _number(historical.get("process_pid"), minimum=1)
    create_time = _number(historical.get("process_create_time"), minimum=0)
    if (
        not name
        or pid_value is None
        or not pid_value.is_integer()
        or create_time is None
    ):
        return False

    return any(
        current_pid == int(pid_value)
        and abs(current_start - create_time) <= 0.02
        for current_pid, current_start in current_instances.get(name, set())
    )


def _system_history_notes(issue_id, system):
    wanted = set(ISSUE_PATTERNS.get(issue_id, ()))
    if not wanted or not isinstance(system, dict):
        return []

    windows = system.get("windows", {})
    notes = []

    for key, title in (("1h", "за последний час"), ("24h", "за 24 часа"), ("7d", "за 7 дней")):
        window = windows.get(key, {}) if isinstance(windows, dict) else {}
        patterns = window.get("patterns", []) if isinstance(window, dict) else []
        if not isinstance(patterns, (list, tuple)):
            continue

        for item in patterns:
            if not isinstance(item, dict):
                continue
            pattern_id = item.get("id") or item.get("pattern") or item.get("metric")
            confidence = item.get("confidence")
            if (
                isinstance(pattern_id, str)
                and pattern_id in wanted
                and item.get("status") == "recurring"
                and confidence in ("medium", "high")
            ):
                certainty = "высокая" if confidence == "high" else "средняя"
                notes.append(
                    f"В истории {title} повторялось наблюдение: "
                    f"{PATTERN_LABELS.get(pattern_id, 'повторяющийся показатель')} "
                    f"(уверенность исторического анализа — {certainty})."
                )
                break
    return notes


def _process_history_notes(issue_id, processes, process_summaries):
    """Use recurring process history only for an exact currently running instance."""
    if not isinstance(process_summaries, dict):
        return []

    windows = process_summaries.get("windows", {})
    if not isinstance(windows, dict):
        return []

    metric_sources = []
    if issue_id in ("cpu_pressure", "joint_resource_growth", "combined_resource_pressure"):
        metric_sources.append(("cpu", "by_cpu", "CPU"))
    if issue_id in ("ram_pressure", "ram_growth", "joint_resource_growth", "combined_resource_pressure"):
        metric_sources.append(("memory", "by_ram", "RAM"))

    notes = []
    seen = set()
    for window_key, window_title in (("1h", "за последний час"), ("24h", "за 24 часа"), ("7d", "за 7 дней")):
        window = windows.get(window_key, {})
        if not isinstance(window, dict) or window.get("status") != "available":
            continue
        rankings = window.get("rankings", {})
        if not isinstance(rankings, dict):
            continue

        for metric, current_key, metric_label in metric_sources:
            current_instances = _current_instances_by_name(processes, current_key)
            ranking = rankings.get(metric, [])
            if not isinstance(ranking, (list, tuple)):
                continue

            for historical in ranking:
                if not isinstance(historical, dict):
                    continue
                if historical.get("process_identity") != "pid_start_time":
                    continue
                high = historical.get("high_usage", {})
                if not isinstance(high, dict) or high.get("recurring") is not True:
                    continue

                sample_count = _number(historical.get("samples"), minimum=0)
                bucket_count = _number(high.get("time_buckets"), minimum=0)
                coverage = _number(
                    historical.get("recorded_snapshot_ratio"),
                    minimum=0,
                    maximum=1,
                )
                if (
                    sample_count is None
                    or sample_count < MIN_PROCESS_HISTORY_SAMPLES
                    or bucket_count is None
                    or bucket_count < 2
                    or coverage is None
                    or coverage < MIN_PROCESS_HISTORY_COVERAGE
                ):
                    continue
                if not _same_process_instance(historical, current_instances):
                    continue

                name = _text(historical.get("process_name"))
                pid_value = _number(historical.get("process_pid"), minimum=1)
                pid_text = (
                    f" (PID {int(pid_value)})"
                    if pid_value is not None and pid_value.is_integer()
                    else ""
                )
                key = (metric, name.casefold(), window_key)
                if key in seen:
                    continue
                seen.add(key)
                notes.append(
                    f"История {window_title} показывает повторяющуюся высокую "
                    f"нагрузку {metric_label} у того же экземпляра {name}{pid_text}. "
                    "Совпадают имя, PID и время запуска; это не доказывает "
                    "неисправность процесса."
                )
    return notes


def _personal_notes(issue_id, personal):
    if not isinstance(personal, dict):
        return []

    source = personal.get("source", {})
    if not isinstance(source, dict) or source.get("history_status") != "fresh":
        return []

    comparison = personal.get("comparison", {})
    if not isinstance(comparison, dict):
        return []
    metrics = comparison.get("metrics", {})
    if not isinstance(metrics, dict):
        return []

    context_value = comparison.get("context")
    context = (
        LOAD_LABELS.get(context_value)
        if isinstance(context_value, str)
        else None
    )
    notes = []
    for metric, expected_status in ISSUE_METRICS.get(issue_id, ()):
        item = metrics.get(metric, {})
        if not isinstance(item, dict):
            continue
        if (
            item.get("status") != expected_status
            or item.get("confidence") not in ("medium", "high")
        ):
            continue
        difference = _number(item.get("difference"))
        if difference is None:
            continue

        direction = "выше" if expected_status == "higher_than_usual" else "ниже"
        unit = " ГиБ" if metric in ("ram_available_gb", "disk_free_gb") else " п.п."
        suffix = f" при контексте «{context}»" if context else ""
        notes.append(
            f"По индивидуальной истории {METRIC_LABELS.get(metric, metric)} "
            f"{direction} привычного уровня на {abs(difference):.1f}{unit}{suffix}."
        )
    return notes


def _load_context_note(load_context, personal):
    context = None
    status = None
    if isinstance(load_context, dict):
        context = load_context.get("context")
        status = load_context.get("tracker_status")
        if not isinstance(context, str):
            context = None

    if context not in LOAD_LABELS and isinstance(personal, dict):
        source = personal.get("source", {})
        if isinstance(source, dict) and source.get("history_status") == "fresh":
            classified = personal.get("load_context", {})
            if isinstance(classified, dict):
                context = classified.get("context")
                status = classified.get("status")
                if not isinstance(context, str):
                    context = None

    if context not in LOAD_LABELS or status not in (None, "stable", "classified", "ready"):
        return None
    return f"Текущий подтверждённый контекст нагрузки: {LOAD_LABELS[context]}."



def _diagnosis_rank(diagnosis):
    """Rank duplicate findings using Stage 1 facts only, never contextual data."""
    level_rank = {"critical": 2, "warning": 1}.get(diagnosis.get("level"), 0)
    priority = diagnosis.get("priority")
    if isinstance(priority, bool) or priority not in (1, 2, 3):
        priority = 2
    confidence = diagnosis.get("confidence")
    if not isinstance(confidence, str):
        confidence = "low"
    confidence_rank = {"high": 3, "medium": 2, "low": 1}.get(confidence, 1)
    return level_rank, -priority, confidence_rank


def _normalized_priority(value):
    if isinstance(value, bool) or value not in (1, 2, 3):
        return 2
    return value


def _normalized_confidence(value):
    return value if value in ("high", "medium", "low") else "low"


def _make_item(issue_id, diagnosis, template, notes, order=0, context_score=0):
    return {
        "recommendation_id": f"{issue_id}:{template['id']}",
        "issue_id": issue_id,
        "diagnosis_title": _text(diagnosis.get("title"), 160) or "Диагностический сигнал",
        "diagnostic_level": diagnosis.get("level", "warning"),
        "diagnostic_priority": _normalized_priority(diagnosis.get("priority")),
        "diagnostic_confidence": _normalized_confidence(diagnosis.get("confidence")),
        "context_score": context_score,
        "_order": order,
        "title": template["title"],
        "action": template["action"],
        "rationale": template["why"],
        "context_notes": list(notes),
        "expected_result": template["expected"],
        "verification": template["verify"],
        "evidence": _text(diagnosis.get("evidence"), 500),
    }


def _ram_process_threshold_mb(device_profile):
    """Scale process-memory relevance with installed RAM, within safe bounds."""
    profile = device_profile if isinstance(device_profile, dict) else {}
    total_ram_gb = _number(profile.get("ram_total_gb"), minimum=0.1)
    if total_ram_gb is None:
        return 128.0
    return max(128.0, min(2048.0, total_ram_gb * 1024.0 * 0.03))


def _process_specific_items(issue_id, diagnosis, processes, notes, context_score=0, device_profile=None):
    result = []
    cpu = processes["by_cpu"]
    ram = processes["by_ram"]
    memory_threshold_mb = _ram_process_threshold_mb(device_profile)

    if issue_id == "cpu_pressure" and cpu and cpu[0]["cpu_percent"] >= 5.0:
        item = cpu[0]
        name = item["name"]
        value = item["cpu_percent"]
        template = {
            "id": "inspect_observed_cpu_process",
            "title": f"Проверьте вклад процесса {name} в нагрузку CPU",
            "action": (
                f"В актуальном снимке среди записанных процессов {name} показывает "
                f"{value:.1f}% CPU. Проверьте, соответствует ли его активность "
                "выполняемой задаче."
            ),
            "why": (
                "Это наблюдаемый вклад процесса в момент измерения, "
                "а не доказательство единственной причины нагрузки."
            ),
            "expected": "Вы сможете проверить, является ли активность приложения ожидаемой.",
            "verify": "Сравните загрузку процесса и общую загрузку CPU в следующем снимке.",
        }
        result.append(_make_item(issue_id, diagnosis, template, notes, -1, context_score))

    if issue_id == "ram_pressure" and ram and ram[0]["memory_mb"] >= memory_threshold_mb:
        item = ram[0]
        name = item["name"]
        value = item["memory_mb"]
        template = {
            "id": "inspect_observed_ram_process",
            "title": f"Проверьте потребление RAM процессом {name}",
            "action": (
                f"В актуальном снимке среди записанных процессов {name} использует "
                f"{value:.0f} МБ RAM. Проверьте, нужна ли выполняемая задача; "
                "закрывайте только знакомые и ненужные вам приложения."
            ),
            "why": (
                "Это наибольший объём среди записанных процессов в текущем снимке, "
                "но не доказательство неисправности или единственной причины нехватки RAM."
            ),
            "expected": (
                "Если приложение больше не нужно и его безопасно закрыть, "
                "доступная RAM может увеличиться."
            ),
            "verify": "Повторно проверьте доступную RAM и потребление этого процесса.",
        }
        result.append(_make_item(issue_id, diagnosis, template, notes, -1, context_score))

    if issue_id == "ram_growth" and ram and ram[0]["memory_mb"] >= memory_threshold_mb:
        item = ram[0]
        name = item["name"]
        value = item["memory_mb"]
        template = {
            "id": "inspect_current_ram_growth_candidate",
            "title": f"Проверьте текущее потребление RAM процессом {name}",
            "action": (
                f"В текущем снимке {name} использует {value:.0f} МБ RAM. "
                "Это помогает выбрать процесс для проверки, но один снимок "
                "не показывает, что именно он вызвал наблюдаемый рост памяти. "
                "Сравнивайте тот же экземпляр процесса во времени."
            ),
            "why": (
                "Текущий объём памяти — полезная отправная точка, но для вывода "
                "о динамике нужны повторные наблюдения одного экземпляра процесса."
            ),
            "expected": (
                "Сравнение нескольких измерений поможет понять, продолжает ли "
                "потребление памяти расти или стабилизировалось."
            ),
            "verify": (
                "Сопоставьте следующие измерения с историей процесса; "
                "при наличии идентификатора учитывайте PID и время запуска."
            ),
        }
        result.append(
            _make_item(
                issue_id,
                diagnosis,
                template,
                notes,
                -1,
                context_score,
            )
        )

    if issue_id in ("joint_resource_growth", "combined_resource_pressure"):
        cpu_by_name = {item["name"].casefold(): item for item in cpu}
        ram_by_name = {item["name"].casefold(): item for item in ram}
        common = set(cpu_by_name).intersection(ram_by_name)
        if common:
            name_key = max(
                common,
                key=lambda key: (
                    cpu_by_name[key]["cpu_percent"]
                    + ram_by_name[key]["memory_mb"] / 100.0
                ),
            )
            name = cpu_by_name[name_key]["name"]
            cpu_value = cpu_by_name[name_key]["cpu_percent"]
            ram_value = ram_by_name[name_key]["memory_mb"]
            if cpu_value >= 5.0 or ram_value >= memory_threshold_mb:
                template = {
                    "id": "inspect_cross_resource_process",
                    "title": f"Сопоставьте нагрузку процесса {name}",
                    "action": (
                        f"В одном свежем снимке {name} присутствует среди заметных "
                        f"процессов по CPU ({cpu_value:.1f}%) и RAM ({ram_value:.0f} МБ). "
                        "Проверьте, соответствует ли это текущей задаче."
                    ),
                    "why": (
                        "Совпадение в двух списках помогает выбрать, что проверить первым, "
                        "но не устанавливает причину совместной нагрузки."
                    ),
                    "expected": "Вы сможете оценить вклад приложения сразу в два ресурса.",
                    "verify": "Сравните CPU и RAM этого процесса в следующем снимке.",
                }
                result.append(_make_item(issue_id, diagnosis, template, notes, -1, context_score))

    return result


def build_recommendations(
    diagnoses,
    process_snapshot=None,
    device_profile=None,
    load_context=None,
    historical_insights=None,
    personal_context=None,
    diagnostic_status=None,
    now_monotonic=None,
    process_max_age_seconds=2.5,
    max_items=5,
    now_utc=None,
    stage2_max_age_seconds=DEFAULT_STAGE2_MAX_AGE_SECONDS,
):
    """Build a bounded ranked list for active Stage 1 warnings only.

    Stage 2 context is accepted only while its newest saved observation is
    recent. Historical process patterns enrich advice only when PID and start
    time match the current process instance. Stage 3 comparisons are used only
    when their history is explicitly marked fresh.
    """
    if not isinstance(diagnoses, (list, tuple)):
        diagnoses = []
    device_profile = device_profile if isinstance(device_profile, dict) else {}

    if isinstance(max_items, bool):
        limit = 5
    elif isinstance(max_items, int):
        limit = min(10, max(1, max_items))
    elif isinstance(max_items, float) and math.isfinite(max_items) and max_items.is_integer():
        limit = min(10, max(1, int(max_items)))
    else:
        limit = 5

    processes = _fresh_processes(
        process_snapshot,
        now_monotonic,
        process_max_age_seconds,
    )

    active_by_issue = {}
    insufficient_signal = False
    for diagnosis in diagnoses:
        if not isinstance(diagnosis, dict):
            continue
        issue_id = _issue_id(diagnosis)
        if issue_id == "insufficient_system_metrics":
            insufficient_signal = True
        elif diagnosis.get("level") in ("warning", "critical"):
            previous = active_by_issue.get(issue_id)
            if previous is None or _diagnosis_rank(diagnosis) > _diagnosis_rank(previous):
                active_by_issue[issue_id] = diagnosis

    # Stage 1 normally merges findings by issue_id. Defensively deduplicate
    # here so repeated input cannot hide a stronger finding or duplicate advice.
    active = list(active_by_issue.items())

    if not active:
        if insufficient_signal or diagnostic_status in ("collecting", "insufficient_data"):
            return {
                "status": "insufficient_data",
                "summary": "Для рекомендаций пока недостаточно корректных диагностических данных.",
                "items": [],
                "source_warning_count": 0,
            }
        return {
            "status": "no_active_issues",
            "summary": "Сейчас нет активных диагностических предупреждений, требующих действий.",
            "items": [],
            "source_warning_count": 0,
        }

    usable_system_history = _fresh_stage2_section(
        historical_insights,
        "system_patterns",
        now_utc,
        stage2_max_age_seconds,
    )
    usable_process_history = _fresh_stage2_section(
        historical_insights,
        "process_summaries",
        now_utc,
        stage2_max_age_seconds,
    )

    items = []
    seen = set()
    for issue_id, diagnosis in active:
        context_notes = []

        system_notes = _system_history_notes(issue_id, usable_system_history)
        process_history_notes = _process_history_notes(
            issue_id,
            processes,
            usable_process_history,
        )
        personal_notes = _personal_notes(issue_id, personal_context)

        context_notes.extend(system_notes)
        context_notes.extend(process_history_notes)
        context_notes.extend(personal_notes)

        load_note = _load_context_note(load_context, personal_context)
        if load_note:
            context_notes.append(load_note)

        if issue_id == "ram_pressure":
            total_ram = _number(device_profile.get("ram_total_gb"), minimum=0.1)
            if total_ram is not None:
                context_notes.append(
                    f"В профиле устройства указано {total_ram:.1f} ГиБ установленной RAM."
                )

        if issue_id == "disk_space_pressure":
            drive = _text(device_profile.get("system_drive"), 16)
            if drive:
                context_notes.append(f"Проверяется системный диск {drive}.")

        # Context affects the order of advice only. It never mutates the
        # source diagnosis or lets Stage 2/3 create or escalate an issue.
        context_boost = (
            (2 if system_notes else 0)
            + (4 if process_history_notes else 0)
            + (2 if personal_notes else 0)
        )
        templates = TEMPLATES.get(issue_id, (GENERIC_TEMPLATE,))
        for order, template in enumerate(templates):
            item = _make_item(
                issue_id,
                diagnosis,
                template,
                context_notes,
                order,
                context_boost,
            )
            if item["recommendation_id"] not in seen:
                seen.add(item["recommendation_id"])
                items.append(item)

        for item in _process_specific_items(
            issue_id,
            diagnosis,
            processes,
            context_notes,
            context_boost,
            device_profile,
        ):
            if item["recommendation_id"] not in seen:
                seen.add(item["recommendation_id"])
                items.append(item)

    items.sort(
        key=lambda item: (
            -LEVEL_SCORE.get(item["diagnostic_level"], 0),
            -PRIORITY_SCORE[item["diagnostic_priority"]],
            -CONFIDENCE_SCORE[item["diagnostic_confidence"]],
            -item["context_score"],
            item["_order"],
            item["recommendation_id"],
        )
    )
    items = items[:limit]
    for item in items:
        item.pop("_order", None)
        item.pop("context_score", None)

    return {
        "status": "available",
        "summary": (
            f"Подобрано рекомендаций: {len(items)}. "
            "Порядок учитывает исходное предупреждение и доступные "
            "подтверждения из свежих данных."
        ),
        "items": items,
        "source_warning_count": len(active),
    }
