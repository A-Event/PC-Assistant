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
    return resolve_system_drive(
        system_drive=os.environ.get("SystemDrive"),
        home_drive=Path.home().drive,
        platform_name=os.name,
    )


def get_system_info():
    memory = psutil.virtual_memory()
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

    try:
        cpu_frequency = psutil.cpu_freq()
    except (AttributeError, OSError, psutil.Error):
        cpu_frequency = None

    return {
        "os": platform.system(),
        "os_version": platform.version(),
        "architecture": platform.machine(),
        "processor": platform.processor() or platform.machine(),
        "cpu_cores": psutil.cpu_count(logical=False),
        "cpu_threads": psutil.cpu_count(logical=True),
        "cpu_frequency_mhz": (
            round(cpu_frequency.current, 0)
            if cpu_frequency and cpu_frequency.current
            else None
        ),
        "cpu_usage_percent": psutil.cpu_percent(interval=None),
        "ram_total_gb": round(memory.total / (1024 ** 3), 2),
        "ram_available_gb": round(memory.available / (1024 ** 3), 2),
        "ram_used_percent": memory.percent,
        "system_drive": drive,
        "disk_total_gb": disk_total_gb,
        "disk_free_gb": disk_free_gb,
        "disk_used_percent": disk_used_percent,
    }
