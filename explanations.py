
def generate_explanations(findings, processes=None):
    explanations = []

    processes = processes or {}

    by_cpu = processes.get("by_cpu", [])
    by_ram = processes.get("by_ram", [])

    for finding in findings:
        component = finding["component"]

        result = {
            "component": component,
            "cause": "Недостаточно данных для определения причины.",
            "confidence": "Низкая"
        }

        # ПРОЦЕССОР

        if component == "Процессор":
            if by_cpu:
                top = by_cpu[0]

                result["cause"] = (
                    f"Наибольшая измеренная нагрузка среди "
                    f"групп процессов приходится на "
                    f"{top['name']} ({top['cpu_percent']}%). "
                    "Это возможный источник нагрузки, "
                    "но не доказанная причина."
                )

                result["confidence"] = "Средняя"

            else:
                result["cause"] = (
                    "Загрузка процессора повышена, "
                    "но определить наиболее активное "
                    "приложение не удалось."
                )

        # ОПЕРАТИВНАЯ ПАМЯТЬ

        elif component == "Оперативная память":
            if by_ram:
                top = by_ram[0]

                result["cause"] = (
                    f"Среди измеренных групп процессов "
                    f"больше всего RAM использует "
                    f"{top['name']} ({top['memory_mb']} МБ). "
                    "Возможно, оно вносит заметный вклад "
                    "в общее потребление памяти."
                )

                result["confidence"] = "Средняя"

        # ОТДЕЛЬНЫЙ ПОТРЕБИТЕЛЬ RAM

        elif component == "Потребитель RAM":
            name = finding["process_name"]
            memory = finding["process_memory_mb"]
            share = finding["ram_share"]

            result["cause"] = (
                f"{name} использует {memory} МБ, "
                f"что составляет около {share}% "
                "установленной оперативной памяти. "
                "Это заметное потребление, но само по себе "
                "оно не доказывает неисправность или проблему."
            )

            result["confidence"] = "Высокая"

        # ДИСК

        elif component == "Диск":
            result["cause"] = (
                "На системном диске осталось мало "
                "свободного места. Это может затруднять "
                "установку программ и сохранение файлов."
            )

            result["confidence"] = "Высокая"

        # ОБЩАЯ ПРОИЗВОДИТЕЛЬНОСТЬ

        elif component == "Общая производительность":
            result["cause"] = (
                "Одновременно повышены загрузка процессора "
                "и использование оперативной памяти. "
                "Возможно, несколько приложений создают "
                "совокупную нагрузку."
            )

            result["confidence"] = "Средняя"

        # НОРМАЛЬНОЕ СОСТОЯНИЕ

        elif component == "Система":
            result["cause"] = (
                "Проверенные показатели не превысили "
                "пороговые значения выбранного профиля."
            )

            result["confidence"] = "Высокая"

        explanations.append(result)

    return explanations
