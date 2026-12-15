"""Contextual, non-destructive guidance for diagnostic findings."""
import re


GUIDANCE = {
    "cpu_pressure": {
        "context": "Нагрузка CPU сохраняется выше порога выбранного диагностического профиля.",
        "expected": "Если нагрузку создаёт необязательное приложение, после завершения его задачи загрузка процессора может снизиться.",
        "verify": "Сравните показатель CPU до и после изменения нагрузки. Не завершайте незнакомые системные процессы.",
    },
    "ram_pressure": {
        "context": "Высокое использование RAM сочетается с продолжительным давлением на память.",
        "expected": "После закрытия действительно ненужных приложений доступный объём памяти может увеличиться.",
        "verify": "Проверьте доступную RAM и список процессов повторно через несколько измерений.",
    },
    "ram_growth": {
        "context": "Несколько временных интервалов показывают рост потребления RAM; это само по себе не доказывает утечку памяти.",
        "expected": "Наблюдение за процессами поможет понять, продолжается ли рост и какие приложения вносят вклад.",
        "verify": "Сравнивайте один и тот же процесс во времени, учитывая, что рабочая нагрузка приложения может меняться.",
    },
    "joint_resource_growth": {
        "context": "CPU и RAM увеличивались одновременно в течение окна наблюдения.",
        "expected": "Сопоставление активности приложений с обоими показателями поможет сузить круг возможных причин.",
        "verify": "Сравните процессы по CPU и RAM и повторите измерение после завершения текущей задачи.",
    },
    "combined_resource_pressure": {
        "context": "Одновременно наблюдается продолжительная высокая нагрузка CPU и RAM.",
        "expected": "Снижение необязательной нагрузки может улучшить общую отзывчивость системы.",
        "verify": "Проверяйте оба показателя: снижение только одного не означает, что другая нагрузка устранена.",
    },
    "disk_space_pressure": {
        "context": "На системном диске осталось мало свободного места относительно его объёма или заданного порога.",
        "expected": "Освобождение места может вернуть возможность устанавливать обновления и сохранять файлы.",
        "verify": "Повторно проверьте свободное место. Перед удалением убедитесь, что файлы действительно не нужны.",
    },
    "system_normal_state": {
        "context": "Достаточно наблюдений, и проверяемые показатели не показывают отклонений по текущим правилам.",
        "expected": "Продолжение наблюдения поможет заметить изменения, которые проявляются не сразу.",
        "verify": "Оценка относится только к тем показателям и периодам, которые сейчас собирает приложение.",
    },
}


def build_recommendation_guidance(diagnosis, device_profile=None):
    """Return context and expected outcome without changing diagnostic facts."""
    diagnosis = diagnosis if isinstance(diagnosis, dict) else {}
    device_profile = device_profile if isinstance(device_profile, dict) else {}

    issue_id = diagnosis.get("issue_id")
    guidance = GUIDANCE.get(issue_id)

    if guidance is None:
        category = diagnosis.get("category")
        if category == "cpu":
            guidance = GUIDANCE["cpu_pressure"]
        elif category == "ram":
            guidance = GUIDANCE["ram_pressure"]
        elif category == "disk":
            guidance = GUIDANCE["disk_space_pressure"]
        else:
            guidance = {
                "context": "Рекомендации основаны на собранных доказательствах этого диагностического сигнала.",
                "expected": "Результат зависит от фактической причины; эта рекомендация не гарантирует устранение проблемы.",
                "verify": "Повторите измерение и сравните показатели с исходными значениями.",
            }

    context = guidance["context"]
    evidence = str(diagnosis.get("evidence") or "")

    # Compare current measurements with this device's own recent median.
    for field, marker in (
        ("baseline_cpu_percent", r"CPU:\s*([0-9]+(?:\.[0-9]+)?)%"),
        ("baseline_ram_percent", r"RAM:\s*([0-9]+(?:\.[0-9]+)?)%"),
    ):
        baseline = device_profile.get(field)
        if not isinstance(baseline, (int, float)):
            continue
        match = re.search(marker, evidence, flags=re.IGNORECASE)
        if not match:
            continue
        current = float(match.group(1))
        difference = current - float(baseline)
        if abs(difference) >= 5:
            metric = "CPU" if field.startswith("baseline_cpu") else "RAM"
            context += (
                f" Сейчас {metric} на {abs(difference):.1f} п.п. "
                f"{'выше' if difference > 0 else 'ниже'} "
                f"типичного уровня этого устройства ({baseline:.1f}%)."
            )

    total_ram = device_profile.get("ram_total_gb")
    if diagnosis.get("category") == "ram" and isinstance(total_ram, (int, float)):
        context += f" В устройстве установлено {total_ram:.1f} ГиБ RAM."

    drive = device_profile.get("system_drive")
    if diagnosis.get("category") == "disk" and drive:
        context += f" Проверяется системный диск {drive}."

    return {
        "context": context,
        "expected_result": guidance["expected"],
        "verification": guidance["verify"],
    }
