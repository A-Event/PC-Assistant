"""Read-only hardware and operating-system information."""
import os
import platform
from pathlib import Path

import psutil


def resolve_system_drive(system_drive=None, home_drive=None, platform_name=None):
    """Resolve the OS drive without assuming Windows is installed on C:."""
    platform_name = platform_name or os.name
    if platform_name == "nt":
        drive = system_drive or home_drive or "C:"
        drive = str(drive).strip().rstrip("\\/")
        return drive + "\\"
    return "/"


def get_system_drive():
    try:
        home_drive = Path.home().drive
    except (OSError, RuntimeError):
        home_drive = None

    return resolve_system_drive(
        system_drive=os.environ.get("SystemDrive"),
        home_drive=home_drive,
        platform_name=os.name,
    )


def _read_memory_info():
    try:
        return psutil.virtual_memory()
    except (OSError, PermissionError, psutil.Error):
        return None


def _read_cpu_frequency():
    try:
        return psutil.cpu_freq()
    except (AttributeError, OSError, PermissionError, psutil.Error):
        return None


def _read_cpu_usage():
    try:
        value = float(psutil.cpu_percent(interval=None))
    except (AttributeError, OSError, PermissionError, psutil.Error, TypeError, ValueError):
        return None
    return value if 0 <= value <= 100 else None


def _read_cpu_count(logical):
    try:
        value = psutil.cpu_count(logical=logical)
    except (AttributeError, OSError, PermissionError, psutil.Error):
        return None
    return value if isinstance(value, int) and value > 0 else None


def get_system_info():
    """Collect best-effort facts; an unavailable subsystem stays explicitly unknown."""
    memory = _read_memory_info()
    drive = get_system_drive()

    try:
        disk = psutil.disk_usage(drive)
        disk_total_gb = round(disk.total / (1024 ** 3), 2)
        disk_free_gb = round(disk.free / (1024 ** 3), 2)
        disk_used_percent = disk.percent
    except (OSError, PermissionError, psutil.Error):
        disk_total_gb = None
        disk_free_gb = None
        disk_used_percent = None

    cpu_frequency = _read_cpu_frequency()
    frequency = (
        round(cpu_frequency.current, 0)
        if cpu_frequency and cpu_frequency.current
        else None
    )

    return {
        "os": platform.system(),
        "os_version": platform.version(),
        "architecture": platform.machine(),
        "processor": platform.processor() or platform.machine(),
        "cpu_cores": _read_cpu_count(logical=False),
        "cpu_threads": _read_cpu_count(logical=True),
        "cpu_frequency_mhz": frequency,
        "cpu_usage_percent": _read_cpu_usage(),
        "ram_total_gb": (
            round(memory.total / (1024 ** 3), 2) if memory is not None else None
        ),
        "ram_available_gb": (
            round(memory.available / (1024 ** 3), 2) if memory is not None else None
        ),
        "ram_used_percent": memory.percent if memory is not None else None,
        "system_drive": drive,
        "disk_total_gb": disk_total_gb,
        "disk_free_gb": disk_free_gb,
        "disk_used_percent": disk_used_percent,
    }
