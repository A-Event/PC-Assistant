"""Normalized, read-only hardware profile for Stage 3.

This module accepts facts supplied by the existing system-information layer.
It does not query hardware itself, so unavailable fields remain explicitly
unknown instead of being guessed.
"""

import math


SCHEMA_VERSION = 1


def _text(value, fallback=""):
    if value is None:
        return fallback
    result = str(value).strip()
    return result if result else fallback


def _number(value, minimum=0.0, maximum=None):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(result) or result < minimum:
        return None
    if maximum is not None and result > maximum:
        return None
    return result


def _positive_integer(value):
    number = _number(value, minimum=1)
    if number is None or not number.is_integer():
        return None
    return int(number)


def build_hardware_profile(facts):
    """Normalize known device facts and expose explicit capability flags."""
    facts = facts if isinstance(facts, dict) else {}

    total_ram = _number(facts.get("ram_total_gb"), minimum=0.001)
    available_ram = _number(facts.get("ram_available_gb"))
    if (
        total_ram is not None
        and available_ram is not None
        and available_ram > total_ram
    ):
        available_ram = None

    disk_total = _number(facts.get("disk_total_gb"), minimum=0.001)
    disk_free = _number(facts.get("disk_free_gb"))
    if disk_total is not None and disk_free is not None and disk_free > disk_total:
        disk_free = None

    disk_used = _number(facts.get("disk_used_percent"), maximum=100)
    if disk_used is None and disk_total and disk_free is not None:
        disk_used = round((disk_total - disk_free) / disk_total * 100, 2)

    gpu_memory = _number(facts.get("gpu_memory_gb"), minimum=0.001)
    cpu_frequency = _number(facts.get("cpu_frequency_mhz"), minimum=0.001)

    cpu = {
        "model": _text(facts.get("processor"), "Модель не определена"),
        "physical_cores": _positive_integer(facts.get("cpu_cores")),
        "logical_threads": _positive_integer(facts.get("cpu_threads")),
        "current_frequency_mhz": cpu_frequency,
    }
    memory = {
        "total_gb": total_ram,
        "available_gb": available_ram,
    }
    gpu = {
        "model": _text(facts.get("gpu_name"), "Не определена"),
        "memory_gb": gpu_memory,
        "driver_version": _text(facts.get("gpu_driver_version")),
    }
    system_disk = {
        "mount_point": _text(facts.get("system_drive"), "Не определён"),
        "total_gb": disk_total,
        "free_gb": disk_free,
        "used_percent": disk_used,
        "kind": _text(facts.get("system_disk_kind"), "Не определён"),
    }

    return {
        "schema_version": SCHEMA_VERSION,
        "platform": {
            "os": _text(facts.get("os"), "Неизвестно"),
            "os_version": _text(facts.get("os_version")),
            "architecture": _text(facts.get("architecture"), "Неизвестно"),
        },
        "cpu": cpu,
        "memory": memory,
        "gpu": gpu,
        "system_disk": system_disk,
        "capabilities": {
            "cpu_model": cpu["model"] != "Модель не определена",
            "cpu_topology": (
                cpu["physical_cores"] is not None
                or cpu["logical_threads"] is not None
            ),
            "memory_capacity": total_ram is not None,
            "gpu_model": gpu["model"] != "Не определена",
            "gpu_memory": gpu_memory is not None,
            "disk_capacity": disk_total is not None,
            "disk_free_space": disk_free is not None,
        },
    }


def format_hardware_profile(profile):
    """Create a compact Russian summary without hiding unknown fields."""
    if not isinstance(profile, dict):
        return "Профиль оборудования пока недоступен."

    platform_info = profile.get("platform", {})
    cpu = profile.get("cpu", {})
    memory = profile.get("memory", {})
    gpu = profile.get("gpu", {})
    disk = profile.get("system_disk", {})

    core_count = cpu.get("physical_cores")
    thread_count = cpu.get("logical_threads")
    topology = ""
    if core_count is not None or thread_count is not None:
        topology = (
            f" ({core_count if core_count is not None else '?'} ядер / "
            f"{thread_count if thread_count is not None else '?'} потоков)"
        )

    ram = memory.get("total_gb")
    ram_text = f"{ram:.1f} ГиБ" if isinstance(ram, (int, float)) else "не определена"
    gpu_name = gpu.get("model") or "Не определена"
    disk_name = disk.get("mount_point") or "Не определён"
    disk_free = disk.get("free_gb")
    if isinstance(disk_free, (int, float)):
        disk_text = f"{disk_name}, свободно {disk_free:.1f} ГиБ"
    else:
        disk_text = disk_name

    return (
        f"ОС: {platform_info.get('os', 'Неизвестно')} "
        f"{platform_info.get('os_version', '')}".rstrip()
        + f" ({platform_info.get('architecture', 'Неизвестно')})\n"
        + f"CPU: {cpu.get('model', 'Модель не определена')}{topology}\n"
        + f"RAM: {ram_text}\n"
        + f"GPU: {gpu_name}\n"
        + f"Системный диск: {disk_text}"
    )
