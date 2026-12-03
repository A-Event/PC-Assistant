
import platform
import psutil


def get_system_info():
    memory = psutil.virtual_memory()
    disk = psutil.disk_usage("C:\\")

    info = {
        "os": platform.system(),
        "os_version": platform.version(),
        "architecture": platform.machine(),
        "processor": platform.processor(),

        "cpu_cores": psutil.cpu_count(logical=False),
        "cpu_threads": psutil.cpu_count(logical=True),
        "cpu_usage_percent": psutil.cpu_percent(interval=1),

        "ram_total_gb": round(
            memory.total / (1024 ** 3), 2
        ),
        "ram_available_gb": round(
            memory.available / (1024 ** 3), 2
        ),
        "ram_used_percent": memory.percent,

        "disk_total_gb": round(
            disk.total / (1024 ** 3), 2
        ),
        "disk_free_gb": round(
            disk.free / (1024 ** 3), 2
        ),
        "disk_used_percent": disk.percent,
    }

    return info
