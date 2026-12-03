
PROFILE_THRESHOLDS = {
    "gaming": {
        "cpu": 70,
        "ram": 85,
        "disk": 90
    },
    "normal": {
        "cpu": 85,
        "ram": 90,
        "disk": 90
    },
    "advanced": {
        "cpu": 60,
        "ram": 80,
        "disk": 85
    }
}


def analyze_system(info, processes=None, profile=None):
    findings = []

    processes = processes or {}

    profile_mode = (
        profile["mode"] if profile else "normal"
    )

    thresholds = PROFILE_THRESHOLDS.get(
        profile_mode,
        PROFILE_THRESHOLDS["normal"]
    )

    cpu = info["cpu_usage_percent"]
    ram = info["ram_used_percent"]
    disk = info["disk_used_percent"]

    by_cpu = processes.get("by_cpu", [])
    by_ram = processes.get("by_ram", [])

    # 1. ОБЩАЯ ЗАГРУЗКА CPU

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
                "Проверьте приложения с высокой нагрузкой "
                "на процессор. Повторите измерение, чтобы "
                "понять, сохраняется ли нагрузка."
            )
        })

    # 2. ОБЩЕЕ ИСПОЛЬЗОВАНИЕ RAM

    if ram >= thresholds["ram"]:
        severity = "critical" if ram >= 95 else "warning"

        findings.append({
            "severity": severity,
            "component": "Оперативная память",
            "problem": "Высокое использование оперативной памяти",
            "recommendation": (
                "Проверьте приложения, потребляющие больше "
                "всего RAM. Закройте только те из них, "
                "которые сейчас не нужны."
            )
        })

    # 3. ОТДЕЛЬНЫЙ ПОТРЕБИТЕЛЬ RAM

    if by_ram:
        top_ram = by_ram[0]

        total_ram_mb = info["ram_total_gb"] * 1024

        ram_share = (
            top_ram["memory_mb"] / total_ram_mb
        ) * 100

        if ram_share >= 25:
            findings.append({
                "severity": "info",
                "component": "Потребитель RAM",
                "problem": (
                    f"{top_ram['name']} использует "
                    "заметную долю оперативной памяти"
                ),
                "process_name": top_ram["name"],
                "process_memory_mb": top_ram["memory_mb"],
                "ram_share": round(ram_share, 1),
                "recommendation": (
                    "Если компьютер работает медленно, "
                    "проверьте необходимость этого приложения "
                    "и количество открытых в нём задач."
                )
            })

    # 4. ЗАГРУЗКА ДИСКА

    if disk >= thresholds["disk"]:
        severity = "critical" if disk >= 97 else "warning"

        findings.append({
            "severity": severity,
            "component": "Диск",
            "problem": "Заканчивается свободное место",
            "recommendation": (
                "Проверьте большие файлы и приложения, "
                "занимающие место на системном диске."
            )
        })

    # 5. ОДНОВРЕМЕННАЯ НАГРУЗКА

    if (
        cpu >= thresholds["cpu"]
        and ram >= thresholds["ram"]
    ):
        findings.append({
            "severity": "warning",
            "component": "Общая производительность",
            "problem": (
                "Одновременно повышена нагрузка "
                "на процессор и оперативную память"
            ),
            "recommendation": (
                "Проверьте активные приложения и повторите "
                "диагностику после снижения нагрузки."
            )
        })

    # 6. ЕСЛИ ПРОБЛЕМЫ НЕ НАЙДЕНЫ

    if not findings:
        findings.append({
            "severity": "info",
            "component": "Система",
            "problem": "Критических отклонений не обнаружено",
            "recommendation": (
                "Продолжайте наблюдение за состоянием компьютера."
            )
        })

    return findings
