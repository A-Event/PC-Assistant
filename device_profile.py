"""Hardware facts and a lightweight baseline for the current device."""
from statistics import median

from pc_assistant.system_info import get_system_info


PROFILE_NAMES = {
    "gaming": "Геймер",
    "normal": "Обычный пользователь",
    "advanced": "Продвинутый пользователь",
}


def _number(value):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if result != result or result in (float("inf"), float("-inf")):
        return None
    return result


def build_device_profile(profile=None, samples=None, facts=None):
    """Build a device-specific summary without changing diagnostic thresholds."""
    profile = profile if isinstance(profile, dict) else {}
    facts = facts if isinstance(facts, dict) else get_system_info()
    samples = samples if isinstance(samples, (list, tuple)) else []

    mode = profile.get("mode", "normal")
    if mode not in PROFILE_NAMES:
        mode = "normal"

    cpu_values = []
    ram_values = []
    for sample in samples[-30:]:
        if not isinstance(sample, dict):
            continue
        cpu = _number(sample.get("cpu_percent"))
        ram = _number(sample.get("ram_percent"))
        # Baselines must be computed from the same complete observations.
        if (
            cpu is not None
            and ram is not None
            and 0 <= cpu <= 100
            and 0 <= ram <= 100
        ):
            cpu_values.append(cpu)
            ram_values.append(ram)

    total_ram = _number(facts.get("ram_total_gb"))
    logical_threads = _number(facts.get("cpu_threads"))
    physical_cores = _number(facts.get("cpu_cores"))

    return {
        "profile_mode": mode,
        "profile_name": PROFILE_NAMES[mode],
        "os": str(facts.get("os") or "Неизвестно"),
        "os_version": str(facts.get("os_version") or ""),
        "architecture": str(facts.get("architecture") or "Неизвестно"),
        "processor": str(facts.get("processor") or "Модель не определена"),
        "cpu_cores": int(physical_cores) if physical_cores and physical_cores > 0 else None,
        "cpu_threads": int(logical_threads) if logical_threads and logical_threads > 0 else None,
        "cpu_frequency_mhz": _number(facts.get("cpu_frequency_mhz")),
        "ram_total_gb": total_ram,
        "system_drive": str(facts.get("system_drive") or ""),
        "disk_total_gb": _number(facts.get("disk_total_gb")),
        "disk_free_gb": _number(facts.get("disk_free_gb")),
        "baseline_samples": min(len(cpu_values), len(ram_values)),
        "baseline_cpu_percent": round(median(cpu_values), 1) if len(cpu_values) >= 5 else None,
        "baseline_ram_percent": round(median(ram_values), 1) if len(ram_values) >= 5 else None,
    }


def format_device_profile(profile):
    """Format device facts and measured baselines for a compact UI panel."""
    if not isinstance(profile, dict):
        return "Профиль устройства пока недоступен."

    cpu = profile.get("processor") or "Модель не определена"
    cores = profile.get("cpu_cores")
    threads = profile.get("cpu_threads")
    cpu_line = cpu
    if cores and threads:
        cpu_line += f" ({cores} ядер / {threads} потоков)"
    frequency = profile.get("cpu_frequency_mhz")
    if isinstance(frequency, (int, float)):
        cpu_line += f", {frequency:.0f} МГц"

    ram = profile.get("ram_total_gb")
    ram_line = f"{ram:.1f} ГиБ" if isinstance(ram, (int, float)) else "не определена"

    disk = profile.get("system_drive") or "системный диск"
    disk_free = profile.get("disk_free_gb")
    if isinstance(disk_free, (int, float)):
        disk_line = f"{disk} — свободно {disk_free:.1f} ГиБ"
    else:
        disk_line = disk

    cpu_baseline = profile.get("baseline_cpu_percent")
    ram_baseline = profile.get("baseline_ram_percent")
    if cpu_baseline is None or ram_baseline is None:
        baseline_line = "Обычная нагрузка: собираются первые наблюдения."
    else:
        baseline_line = (
            f"Типичная нагрузка за последние измерения: "
            f"CPU {cpu_baseline:.1f}%, RAM {ram_baseline:.1f}%."
        )

    os_name = profile.get("os") or "ОС не определена"
    architecture = profile.get("architecture") or "архитектура не определена"

    return (
        f"Профиль: {profile.get('profile_name', 'Обычный пользователь')}\n"
        f"ОС: {os_name} ({architecture})\n"
        f"Процессор: {cpu_line}\n"
        f"Оперативная память: {ram_line}\n"
        f"Системный диск: {disk_line}\n"
        f"{baseline_line}"
    )
