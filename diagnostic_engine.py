
class DiagnosticEngine:
    """
    Центральный движок диагностических результатов.

    Отвечает за:
    - нормализацию диагностических сигналов;
    - объединение сигналов одной проблемы;
    - сохранение доказательств и источников;
    - выбор наиболее серьёзного уровня и приоритета;
    - консервативную оценку уверенности;
    - сортировку итоговых проблем.

    Объединение выполняется только по одинаковому
    непустому issue_id.
    """

    LEVEL_ORDER = {
        "normal": 0,
        "info": 1,
        "warning": 2,
        "critical": 3,
    }

    PRIORITY_LABELS = {
        1: "Высокий",
        2: "Средний",
        3: "Низкий",
    }

    CONFIDENCE_ORDER = {
        "low": 0,
        "medium": 1,
        "high": 2,
    }

    CONFIDENCE_LABELS = {
        "low": "Низкая",
        "medium": "Средняя",
        "high": "Высокая",
    }

    def __init__(self):
        self.last_results = []

    @staticmethod
    def _unique(values):
        """Удаляет пустые и повторяющиеся значения, сохраняя порядок."""
        result = []
        seen = set()

        for value in values:
            if value is None:
                continue

            value = str(value).strip()

            if not value or value in seen:
                continue

            seen.add(value)
            result.append(value)

        return result

    @staticmethod
    def _as_list(value):
        """Нормализует одиночное значение или коллекцию."""
        if value is None:
            return []

        if isinstance(value, (list, tuple, set)):
            return list(value)

        return [value]

    @classmethod
    def _safe_priority(cls, value):
        """
        Допустимы только целые значения 1, 2 и 3.
        Некорректные значения получают нейтральный приоритет 2.
        """
        if isinstance(value, bool) or not isinstance(value, int):
            return 2

        if value not in cls.PRIORITY_LABELS:
            return 2

        return value

    @classmethod
    def _safe_level(cls, value):
        if not isinstance(value, str):
            return "info"

        value = value.strip().lower()

        if value not in cls.LEVEL_ORDER:
            return "info"

        return value

    @classmethod
    def _safe_confidence(cls, value):
        if not isinstance(value, str):
            return "medium"

        value = value.strip().lower()

        if value not in cls.CONFIDENCE_ORDER:
            return "medium"

        return value

    @staticmethod
    def _collect_text(diagnosis, primary_key, secondary_key=None):
        """Собирает текстовые значения из одного результата."""
        values = []

        if secondary_key:
            values.extend(
                DiagnosticEngine._as_list(
                    diagnosis.get(secondary_key)
                )
            )

        values.extend(
            DiagnosticEngine._as_list(
                diagnosis.get(primary_key)
            )
        )

        return DiagnosticEngine._unique(values)

    def _prepare(self, diagnosis, index):
        """Создаёт нормализованную копию диагностического сигнала."""
        if not isinstance(diagnosis, dict):
            return None

        prepared = dict(diagnosis)

        prepared["level"] = self._safe_level(
            prepared.get("level")
        )

        prepared["priority"] = self._safe_priority(
            prepared.get("priority")
        )

        prepared["confidence"] = self._safe_confidence(
            prepared.get("confidence")
        )

        prepared["category"] = str(
            prepared.get("category") or "general"
        ).strip()

        prepared["title"] = str(
            prepared.get("title") or "Обнаружен диагностический сигнал"
        ).strip()

        issue_id = prepared.get("issue_id")

        if isinstance(issue_id, str):
            issue_id = issue_id.strip()
        else:
            issue_id = None

        prepared["issue_id"] = issue_id or None

        sources = self._collect_text(
            prepared, "source", "sources"
        )

        if not sources:
            sources = [f"source_{index}"]

        prepared["sources"] = sources

        signal_ids = self._collect_text(
            prepared, "signal_id", "signal_ids"
        )
        prepared["signal_ids"] = signal_ids

        evidence_items = self._collect_text(
            prepared, "evidence", "evidence_items"
        )
        prepared["evidence_items"] = evidence_items
        prepared["evidence"] = "\n".join(evidence_items)

        prepared["actions"] = self._collect_text(
            prepared, "actions"
        )

        prepared["explanations"] = self._collect_text(
            prepared, "explanation", "explanations"
        )

        prepared["possible_causes"] = self._collect_text(
            prepared, "possible_cause", "possible_causes"
        )

        prepared["confidence_reasons"] = self._collect_text(
            prepared, "confidence_reason", "confidence_reasons"
        )

        prepared["priority_label"] = self.PRIORITY_LABELS[
            prepared["priority"]
        ]

        prepared["confidence_label"] = self.CONFIDENCE_LABELS[
            prepared["confidence"]
        ]

        return prepared

    def _merge_group(self, group):
        """Объединяет сигналы одной проблемы."""
        primary = dict(group[0])

        sources = []
        signal_ids = []
        evidence_items = []
        actions = []
        explanations = []
        possible_causes = []
        confidence_reasons = []

        for item in group:
            sources.extend(item.get("sources", []))
            signal_ids.extend(item.get("signal_ids", []))
            evidence_items.extend(item.get("evidence_items", []))
            actions.extend(item.get("actions", []))
            explanations.extend(item.get("explanations", []))
            possible_causes.extend(item.get("possible_causes", []))
            confidence_reasons.extend(
                item.get("confidence_reasons", [])
            )

        sources = self._unique(sources)
        signal_ids = self._unique(signal_ids)
        evidence_items = self._unique(evidence_items)
        actions = self._unique(actions)
        explanations = self._unique(explanations)
        possible_causes = self._unique(possible_causes)
        confidence_reasons = self._unique(confidence_reasons)

        level = max(
            (item["level"] for item in group),
            key=lambda value: self.LEVEL_ORDER[value],
        )

        priority = min(item["priority"] for item in group)

        confidence = min(
            (item["confidence"] for item in group),
            key=lambda value: self.CONFIDENCE_ORDER[value],
        )

        primary.update({
            "sources": sources,
            "source": sources[0] if sources else None,

            "signal_ids": signal_ids,
            "signal_id": signal_ids[0] if signal_ids else None,

            "evidence_items": evidence_items,
            "evidence": "\n".join(evidence_items),

            "actions": actions,

            "explanations": explanations,
            "explanation": "\n".join(explanations),

            "possible_causes": possible_causes,
            "possible_cause": "\n".join(possible_causes),

            "confidence_reasons": confidence_reasons,
            "confidence_reason": "\n".join(confidence_reasons),

            "level": level,
            "priority": priority,
            "priority_label": self.PRIORITY_LABELS[priority],

            "confidence": confidence,
            "confidence_label": self.CONFIDENCE_LABELS[confidence],

            "related_signals": len(signal_ids) if signal_ids else len(group),
        })

        return primary

    def analyze(self, diagnoses):
        """
        Принимает список диагностических сигналов
        и возвращает объединённые проблемы.
        """
        if not isinstance(diagnoses, (list, tuple)):
            self.last_results = []
            return []

        groups = {}
        independent = []

        for index, diagnosis in enumerate(diagnoses):
            prepared = self._prepare(diagnosis, index)

            if prepared is None:
                continue

            issue_id = prepared.get("issue_id")

            if not issue_id:
                independent.append([prepared])
                continue

            groups.setdefault(issue_id, []).append(prepared)

        merged = []

        for group in groups.values():
            merged.append(self._merge_group(group))

        for group in independent:
            merged.append(self._merge_group(group))

        # Нормальное состояние не должно противоречить
        # обнаруженным предупреждениям или критическим проблемам.
        has_problem = any(
            item["level"] in ("warning", "critical")
            for item in merged
        )

        if has_problem:
            merged = [
                item for item in merged
                if item["level"] != "normal"
            ]

        merged.sort(
            key=lambda item: (
                -self.LEVEL_ORDER[item["level"]],
                item["priority"],
                -item["related_signals"],
            )
        )

        self.last_results = merged
        return merged

    def reset(self):
        """Очищает сохранённые результаты."""
        self.last_results = []
