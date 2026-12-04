
import math
import time

import psutil


class ProcessMonitor:
    """
    Неблокирующий сборщик процессов.

    update() вызывается периодически, например раз в секунду.
    CPU измеряется между последовательными обновлениями.
    """

    def __init__(self):
        self.process_objects = {}
        self.process_start_times = {}
        self.last_update = None
        self.by_ram = []
        self.by_cpu = []

    def update(self, limit=10):
        limit = max(1, int(limit))

        grouped = {}
        current_pids = set()

        cpu_count = psutil.cpu_count(logical=True) or 1

        for process in psutil.process_iter(
            ["pid", "name", "memory_info", "create_time"]
        ):
            try:
                pid = process.info["pid"]

                if not pid:
                    continue

                current_pids.add(pid)

                # Используем объект, полученный от process_iter().
                # Это сохраняет совместимость с тестами и не создаёт
                # лишний объект через psutil.Process(pid).
                process_start_time = process.info.get("create_time")
                proc = self.process_objects.get(pid)
                cached_start_time = self.process_start_times.get(pid)

                # PID может быть повторно выдан уже другому процессу.
                # В таком случае нельзя использовать старый psutil.Process.
                if (
                    proc is not None
                    and process_start_time is not None
                    and cached_start_time is not None
                    and process_start_time != cached_start_time
                ):
                    proc = None

                if proc is None:
                    proc = process
                    self.process_objects[pid] = proc
                    self.process_start_times[pid] = process_start_time

                    # Первое измерение нужно для инициализации
                    # внутреннего счётчика psutil.
                    proc.cpu_percent(interval=None)

                # Получаем очередное показание CPU.
                cpu = proc.cpu_percent(interval=None)
                cpu = max(0.0, cpu / cpu_count)

                name = process.info.get("name") or "Unknown"
                memory_info = process.info.get("memory_info")

                memory_mb = (
                    memory_info.rss / (1024 ** 2)
                    if memory_info
                    else 0.0
                )

                if name not in grouped:
                    grouped[name] = {
                        "name": name,
                        "process_count": 0,
                        "cpu_percent": 0.0,
                        "memory_mb": 0.0,
                        "pids": [],
                        "instances": [],
                    }

                item = grouped[name]

                item["process_count"] += 1
                item["cpu_percent"] += cpu
                item["memory_mb"] += memory_mb
                item["pids"].append(pid)

                try:
                    identity_create_time = (
                        float(process_start_time)
                        if process_start_time is not None
                        else None
                    )
                except (TypeError, ValueError, OverflowError):
                    identity_create_time = None
                if (
                    identity_create_time is not None
                    and not math.isfinite(identity_create_time)
                ):
                    identity_create_time = None

                item["instances"].append({
                    "pid": int(pid),
                    "create_time": identity_create_time,
                    "memory_mb": round(memory_mb, 1),
                    "cpu_percent": round(cpu, 1),
                })

            except (
                psutil.NoSuchProcess,
                psutil.AccessDenied,
                psutil.ZombieProcess,
                KeyError,
                AttributeError,
                TypeError,
            ):
                continue

        # Удаляем завершившиеся процессы из кэша.
        self.process_objects = {
            pid: process
            for pid, process in self.process_objects.items()
            if pid in current_pids
        }
        self.process_start_times = {
            pid: start_time
            for pid, start_time in self.process_start_times.items()
            if pid in current_pids
        }

        results = list(grouped.values())

        for item in results:
            item["cpu_percent"] = round(
                item["cpu_percent"], 1
            )
            item["memory_mb"] = round(
                item["memory_mb"], 1
            )
            item["pids"].sort()

        self.by_ram = sorted(
            results,
            key=lambda item: item["memory_mb"],
            reverse=True,
        )[:limit]

        self.by_cpu = sorted(
            results,
            key=lambda item: item["cpu_percent"],
            reverse=True,
        )[:limit]

        self.last_update = time.monotonic()

        return self.get_snapshot()

    @staticmethod
    def _copy_process_item(item):
        copied = dict(item)
        copied["pids"] = list(item.get("pids", []))
        copied["instances"] = [
            dict(instance)
            for instance in item.get("instances", [])
        ]
        return copied

    def get_snapshot(self):
        return {
            "by_ram": [
                self._copy_process_item(item)
                for item in self.by_ram
            ],
            "by_cpu": [
                self._copy_process_item(item)
                for item in self.by_cpu
            ],
            "timestamp": self.last_update,
        }

    def reset(self):
        self.process_objects.clear()
        self.process_start_times.clear()
        self.by_ram = []
        self.by_cpu = []
        self.last_update = None


# Совместимый интерфейс для старого кода.

_default_monitor = ProcessMonitor()


def get_top_processes(limit=10):
    """
    Совместимая функция для старого кода.

    Не блокирует выполнение на одну секунду.
    Для точного CPU вызывай её повторно через интервал.
    """
    return _default_monitor.update(limit=limit)


def reset_default_monitor():
    _default_monitor.reset()
