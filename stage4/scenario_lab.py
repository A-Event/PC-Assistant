"""Interactive, offline scenario lab for reviewing Stage 4 recommendations.

All inputs are synthetic. This window never reads live processes, changes Windows
settings, or writes recommendation feedback.
"""
import tkinter as tk
from tkinter import ttk
from datetime import datetime, timezone

from pc_assistant.stage4.recommendation_engine import build_recommendations


BG = "#171b24"
CARD = "#222938"
TEXT = "#ffffff"
MUTED = "#aab6c8"
ACCENT = "#58a6ff"

SCENARIOS = {
    "healthy": "Нет активных предупреждений",
    "cpu": "Высокая нагрузка CPU",
    "ram": "Высокое использование RAM + процесс",
    "critical": "Критическое предупреждение RAM",
    "history": "CPU + повторяющаяся история Stage 2",
    "personal": "RAM + индивидуальный контекст Stage 3",
    "stale": "Устаревший снимок процесса",
    "unknown": "Неизвестный тип сигнала",
}


def build_scenario(name, now=None):
    """Return synthetic engine inputs for one named scenario."""
    now = now or datetime.now(timezone.utc)
    stamp = now.timestamp()
    diagnoses = []
    process_snapshot = None
    device_profile = {"ram_total_gb": 16.0, "system_drive": "C:"}
    load_context = None
    historical_insights = None
    personal_context = None
    diagnostic_status = "healthy"

    def diagnosis(issue_id, category, level="warning", priority=2,
                  confidence="medium", title="Тестовое диагностическое предупреждение"):
        return {
            "issue_id": issue_id,
            "category": category,
            "level": level,
            "priority": priority,
            "confidence": confidence,
            "title": title,
            "evidence": "Это синтетический пример для проверки рекомендаций.",
            "actions": [],
        }

    if name == "healthy":
        return {
            "diagnoses": [], "diagnostic_status": "healthy",
            "process_snapshot": None, "device_profile": device_profile,
            "load_context": None, "historical_insights": None,
            "personal_context": None, "now_monotonic": 100.0,
            "now_utc": now,
        }

    if name == "cpu":
        diagnoses = [diagnosis("cpu_pressure", "cpu", priority=1,
                               confidence="high", title="Продолжительная высокая нагрузка CPU")]
        process_snapshot = {
            "timestamp": 100.0,
            "by_cpu": [{"name": "sample_game.exe", "cpu_percent": 42.5}],
            "by_ram": [],
        }
    elif name == "ram":
        diagnoses = [diagnosis("ram_pressure", "ram", priority=1,
                               confidence="high", title="Высокое использование RAM")]
        process_snapshot = {
            "timestamp": 100.0, "by_cpu": [],
            "by_ram": [{"name": "sample_browser.exe", "memory_mb": 1850.0}],
        }
    elif name == "critical":
        diagnoses = [diagnosis("ram_pressure", "ram", level="critical",
                               priority=1, confidence="high",
                               title="Критическое давление на оперативную память")]
    elif name == "history":
        diagnoses = [diagnosis("cpu_pressure", "cpu", priority=2,
                               confidence="medium")]
        historical_insights = {
            "source": {"reference_timestamp": now.isoformat()},
            "system_patterns": {
                "reference_timestamp": now.isoformat(),
                "windows": {"24h": {"patterns": [{
                    "id": "high_cpu_usage", "status": "recurring",
                    "confidence": "high",
                }]}}
            },
            "process_summaries": {
                "reference_timestamp": now.isoformat(), "windows": {},
            },
        }
    elif name == "personal":
        diagnoses = [diagnosis("ram_pressure", "ram", priority=2,
                               confidence="medium")]
        personal_context = {
            "source": {"history_status": "fresh"},
            "comparison": {
                "context": "moderate_load",
                "metrics": {"ram_percent": {
                    "status": "higher_than_usual",
                    "confidence": "high", "difference": 12.5,
                }},
            },
            "load_context": {"context": "moderate_load", "status": "stable"},
        }
        load_context = {"context": "moderate_load", "tracker_status": "stable"}
    elif name == "stale":
        diagnoses = [diagnosis("cpu_pressure", "cpu")]
        process_snapshot = {
            "timestamp": 70.0,
            "by_cpu": [{"name": "old_sample.exe", "cpu_percent": 95.0}],
            "by_ram": [],
        }
    elif name == "unknown":
        diagnoses = [diagnosis("unlisted_demo_issue", "unknown",
                               title="Неизвестный демонстрационный сигнал")]
    else:
        raise ValueError("Неизвестный сценарий.")

    return {
        "diagnoses": diagnoses,
        "diagnostic_status": diagnostic_status,
        "process_snapshot": process_snapshot,
        "device_profile": device_profile,
        "load_context": load_context,
        "historical_insights": historical_insights,
        "personal_context": personal_context,
        "now_monotonic": 100.5 if name != "stale" else 100.5,
        "now_utc": now,
    }


class Stage4ScenarioLab:
    def __init__(self, parent):
        self.window = tk.Toplevel(parent)
        self.window.title("PC Assistant — Лаборатория рекомендаций")
        self.window.geometry("900x760")
        self.window.minsize(680, 560)
        self.window.configure(bg=BG)
        self._build_ui()
        self.run_scenario()

    def _build_ui(self):
        header = tk.Frame(self.window, bg=BG)
        header.pack(fill="x", padx=22, pady=(18, 8))
        tk.Label(header, text="ЛАБОРАТОРИЯ РЕКОМЕНДАЦИЙ",
                 font=("Segoe UI", 18, "bold"), fg=TEXT, bg=BG).pack(anchor="w")
        tk.Label(
            header,
            text=("Офлайн-симулятор этапа 4. Все показатели и процессы вымышлены; "
                  "систему программа не сканирует и не изменяет."),
            font=("Segoe UI", 9), fg=MUTED, bg=BG, wraplength=820,
            justify="left",
        ).pack(anchor="w", pady=(5, 0))

        controls = tk.Frame(self.window, bg=CARD, padx=14, pady=12)
        controls.pack(fill="x", padx=22, pady=10)
        tk.Label(controls, text="Сценарий:", font=("Segoe UI", 10, "bold"),
                 fg=TEXT, bg=CARD).pack(side="left")
        self.scenario_var = tk.StringVar(value=SCENARIOS["cpu"])
        self.scenario_box = ttk.Combobox(
            controls, textvariable=self.scenario_var,
            values=list(SCENARIOS.values()), state="readonly", width=43,
        )
        self.scenario_box.pack(side="left", padx=10)
        self.scenario_box.bind("<<ComboboxSelected>>", lambda _event: self.run_scenario())
        tk.Button(
            controls, text="Симулировать", command=self.run_scenario,
            font=("Segoe UI", 10, "bold"), bg="#315b87", fg=TEXT,
            activebackground="#4079b5", activeforeground=TEXT,
            relief="flat", padx=14, pady=7, cursor="hand2",
        ).pack(side="right")

        self.status_label = tk.Label(
            self.window, text="", font=("Segoe UI", 10, "bold"),
            fg="#7ee0a1", bg=BG, anchor="w",
        )
        self.status_label.pack(fill="x", padx=24, pady=(4, 0))

        body = tk.Frame(self.window, bg=CARD)
        body.pack(fill="both", expand=True, padx=22, pady=(8, 18))
        self.output = tk.Text(
            body, wrap="word", bg=CARD, fg=TEXT, insertbackground=TEXT,
            relief="flat", borderwidth=0, padx=16, pady=14,
            font=("Segoe UI", 10), spacing1=2, spacing3=5,
        )
        scrollbar = ttk.Scrollbar(body, orient="vertical", command=self.output.yview)
        self.output.configure(yscrollcommand=scrollbar.set, state="disabled")
        scrollbar.pack(side="right", fill="y")
        self.output.pack(side="left", fill="both", expand=True)

    def run_scenario(self):
        selected = self.scenario_var.get()
        scenario_name = next(
            (key for key, label in SCENARIOS.items() if label == selected), "cpu"
        )
        try:
            inputs = build_scenario(scenario_name)
            result = build_recommendations(**inputs)
            self._render_result(result, selected)
        except Exception as error:
            self.status_label.configure(
                text="Не удалось выполнить сценарий: " + str(error),
                fg="#ff8585",
            )

    def _render_result(self, result, title):
        self.status_label.configure(
            text="Сценарий выполнен · " + result.get("status", "unknown"),
            fg="#7ee0a1",
        )
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.insert("end", title.upper() + "\n")
        self.output.insert("end", "─" * 58 + "\n\n")
        self.output.insert("end", result.get("summary", "") + "\n")
        self.output.insert(
            "end",
            "Активных исходных предупреждений: "
            + str(result.get("source_warning_count", 0)) + "\n\n",
        )
        items = result.get("items", [])
        if not items:
            self.output.insert("end", "Рекомендации не сформированы.\n")
        for index, item in enumerate(items, 1):
            level = item.get("diagnostic_level", "—").upper()
            self.output.insert("end", f"{index}. {item.get('title', 'Рекомендация')}\n")
            self.output.insert(
                "end",
                f"   Исходный уровень: {level} · приоритет: "
                f"{item.get('diagnostic_priority', '—')} · уверенность: "
                f"{item.get('diagnostic_confidence', '—')}\n",
            )
            for label, key in (
                ("Что сделать", "action"),
                ("Почему", "rationale"),
                ("Ожидаемый результат", "expected_result"),
                ("Как проверить", "verification"),
            ):
                value = item.get(key)
                if value:
                    self.output.insert("end", f"   {label}: {value}\n")
            for note in item.get("context_notes", []):
                self.output.insert("end", f"   Контекст: {note}\n")
            evidence = item.get("evidence")
            if evidence:
                self.output.insert("end", f"   Доказательства: {evidence}\n")
            self.output.insert("end", "\n")
        self.output.insert(
            "end",
            "ВАЖНО: это демонстрация рекомендаций на искусственных данных. "
            "Она не подтверждает реальную проблему компьютера и не выполняет "
            "предлагаемые действия. Stage 2/3 могут только добавлять контекст; "
            "диагноз и его уровень задаются исходными сигналами Stage 1.\n",
        )
        self.output.configure(state="disabled")


def open_stage4_scenario_lab(parent):
    return Stage4ScenarioLab(parent)
