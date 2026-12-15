"""Compatibility diagnostics API using the same profile thresholds as live monitoring."""

import math

from pc_assistant.user_profiles import PROFILE_LIMITS as PROFILE_THRESHOLDS


def _number(value):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(result):
        return None
    return result


def _insufficient_data():
    return [{
        "severity": "info",
        "component": "Система",
        "problem": "Недостаточно данных для диагностики",
        "recommendation": (
            "Проверьте получение системных показателей и повторите измерение."
        ),
    }]


def analyze_system(info, processes=None, profile=None):
    """Return user-facing findings; malformed optional process data is ignored."""
    if not isinstance(info, dict):
        return _insufficient_data()

    cpu = _number(info.get("cpu_usage_percent"))
    ram = _number(info.get("ram_used_percent"))
    disk = _number(info.get("disk_used_percent"))

    if any(value is None or value < 0 or value > 100 for value in (cpu, ram, disk)):
        return _insufficient_data()

    mode = profile.get("mode", "normal") if isinstance(profile, dict) else "normal"
    thresholds = PROFILE_THRESHOLDS.get(
        mode,
        PROFILE_THRESHOLDS["normal"],
    )

    processes = processes if isinstance(processes, dict) else {}
    by_cpu = processes.get("by_cpu", [])
    by_ram = processes.get("by_ram", [])
    by_cpu = by_cpu if isinstance(by_cpu, (list, tuple)) else []
    by_ram = by_ram if isinstance(by_ram, (list, tuple)) else []

    findings = []

    if cpu >= thresholds["cpu"]:
        if cpu >= 95:
            severity = "critical"
            problem = "Критически высокая загрузка процессора"
        elif cpu >= 85:
            severity = "warning"
            problem = "Высокая загрузка процессора"
        else:
            severity = "warning"
            problem = "Повышенная загрузка процессора"
        findings.append({
            "severity": severity,
            "component": "Процессор",
            "problem": problem,
            "recommendation": (
                "Проверьте приложения с высокой нагрузкой на процессор. "
                "Повторите измерение, чтобы понять, сохраняется ли нагрузка."
            ),
        })

    if ram >= thresholds["ram"]:
        findings.append({
            "severity": "critical" if ram >= 95 else "warning",
            "component": "Оперативная память",
            "problem": "Высокое использование оперативной памяти",
            "recommendation": (
                "Проверьте приложения, потребляющие больше всего RAM. "
                "Закройте только те из них, которые сейчас не нужны."
            ),
        })

    if by_ram and isinstance(by_ram[0], dict):
        top_ram = by_ram[0]
        total_ram_gb = _number(info.get("ram_total_gb"))
        memory_mb = _number(top_ram.get("memory_mb"))
        name = top_ram.get("name")
        if (
            total_ram_gb is not None
            and total_ram_gb > 0
            and memory_mb is not None
            and memory_mb >= 0
            and isinstance(name, str)
            and name.strip()
        ):
            ram_share = memory_mb / (total_ram_gb * 1024) * 100
            if ram_share >= 25:
                findings.append({
                    "severity": "info",
                    "component": "Потребитель RAM",
                    "problem": f"{name} использует заметную долю оперативной памяти",
                    "process_name": name,
                    "process_memory_mb": memory_mb,
                    "ram_share": round(ram_share, 1),
                    "recommendation": (
                        "Если компьютер работает медленно, проверьте необходимость "
                        "этого приложения и количество открытых в нём задач."
                    ),
                })

    if disk >= thresholds["disk"]:
        findings.append({
            "severity": "critical" if disk >= 97 else "warning",
            "component": "Диск",
            "problem": "Заканчивается свободное место",
            "recommendation": (
                "Проверьте большие файлы и приложения, занимающие место "
                "на системном диске."
            ),
        })

    if cpu >= thresholds["cpu"] and ram >= thresholds["ram"]:
        findings.append({
            "severity": "warning",
            "component": "Общая производительность",
            "problem": (
                "Одновременно повышена нагрузка на процессор "
                "и оперативную память"
            ),
            "recommendation": (
                "Проверьте активные приложения и повторите диагностику "
                "после снижения нагрузки."
            ),
        })

    if not findings:
        findings.append({
            "severity": "info",
            "component": "Система",
            "problem": "Критических отклонений не обнаружено",
            "recommendation": (
                "Продолжайте наблюдение за состоянием компьютера."
            ),
        })

    return findings
