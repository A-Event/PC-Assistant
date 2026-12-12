
import tkinter as tk
from tkinter import ttk
import math
import queue
import sqlite3
import threading
import time
import uuid
import psutil

from datetime import datetime
from collections import deque

from pc_assistant import history
from pc_assistant.analytics import format_trend, summarize_system_history
from pc_assistant.device_profile import build_device_profile, format_device_profile
from pc_assistant.diagnostic_engine import DiagnosticEngine
from pc_assistant.explanation_styles import (
    STYLES,
    adapt_explanation,
    default_style_for_profile,
    normalize_style,
)
from pc_assistant.live_diagnostics import analyze_system
from pc_assistant.live_trends import SystemTrendAnalyzer
from pc_assistant.preferences import load_settings, save_settings
from pc_assistant.process_monitor import ProcessMonitor
from pc_assistant.recommendations import build_recommendation_guidance
from pc_assistant.system_correlations import SystemCorrelationAnalyzer
from pc_assistant.system_info import get_system_drive, get_system_info
from pc_assistant.user_profiles import get_profile_limits
from pc_assistant.ui_layout import (
    calculate_section_offset,
    calculate_wraplength,
    format_process_snapshot,
)
from pc_assistant.stage2.history_integration import analyze_saved_history
from pc_assistant.stage2.presentation import format_long_term_summary
from pc_assistant.stage3.load_context import classify_load_context
from pc_assistant.stage3.context_tracker import LoadContextTracker
from pc_assistant.stage3.history_integration import analyze_saved_device_context
from pc_assistant.stage3.presentation import format_device_context_summary
from pc_assistant.stage4.recommendation_engine import build_recommendations
from pc_assistant.stage4.presentation import (
    format_feedback_summary,
    format_recommendations,
)
from pc_assistant.stage4.feedback_store import RecommendationFeedbackStore


# =====================================
# НАСТРОЙКИ
# =====================================

UI_INTERVAL = 30
METRICS_INTERVAL = 250
MAX_METRICS_SAMPLE_GAP_SECONDS = 2.0
PROCESS_INTERVAL = 1000
DISK_INTERVAL = 5000
HISTORY_INTERVAL = 5000
STAGE3_HISTORY_INTERVAL = 15.0

SMOOTHING_SAMPLES = 10

ALERT_COOLDOWN = 60
ANIMATION_SPEED = 0.12

CPU_SUSTAINED_SECONDS = 2.0
PROCESS_DATA_MAX_AGE = 2.5
DIAGNOSTIC_WARMUP_SECONDS = 24.0
DIAGNOSTIC_WARMUP_SAMPLES = 24
ANALYTICS_REFRESH_SECONDS = 15.0
STAGE2_ANALYTICS_REFRESH_SECONDS = 60.0
STAGE3_ANALYTICS_REFRESH_SECONDS = 60.0


class LiveMonitor:

    def __init__(self, profile):

        self.profile = profile if isinstance(profile, dict) else {}
        self.limits = get_profile_limits(self.profile)

        stored_style = load_settings().get("explanation_style")
        self.explanation_style = normalize_style(
            stored_style or default_style_for_profile(self.profile.get("mode"))
        )
        self.device_facts = get_system_info()
        self.device_profile = build_device_profile(
            self.profile,
            facts=self.device_facts,
        )
        self.last_analytics_update = 0.0
        self.last_stage2_analytics_update = 0.0
        self.stage2_analytics_queue = queue.Queue(maxsize=1)
        self.stage2_analytics_data = None
        self.stage2_analytics_running = False
        self.stage2_analytics_thread = None
        self.last_stage3_analytics_update = 0.0
        self.stage3_analytics_queue = queue.Queue(maxsize=1)
        self.stage3_analytics_data = None
        self.stage3_analytics_running = False
        self.stage3_analytics_thread = None
        self.system_drive = get_system_drive()

        self.root = tk.Tk()
        self.root.title("PC Assistant — Мониторинг")
        self.root.geometry("900x900")
        self.root.minsize(750, 600)
        self.root.configure(bg="#171b24")
        # The window remains interactive while monitoring is paused.
        # Keep UI lifetime separate from the data-collection state.
        self._window_alive = True

        # =====================================
        # ОБЛАСТЬ ПРОКРУТКИ
        # =====================================

        # Keep the content in a clipped Frame viewport. This is the
        # rendering path used by Beta75, which did not show the Canvas
        # repaint artifacts reported in later builds.
        self.viewport = tk.Frame(
            self.root,
            bg="#171b24",
            highlightthickness=0,
        )
        self.viewport.pack(side="left", fill="both", expand=True)

        self.scrollbar = ttk.Scrollbar(
            self.root,
            orient="vertical",
            command=self.scroll_content,
        )
        self.scrollbar.pack(side="right", fill="y")
        self.scrollbar.bind(
            "<ButtonPress-1>",
            self._on_scrollbar_press,
            add="+",
        )
        self.scrollbar.bind(
            "<ButtonRelease-1>",
            self._on_scrollbar_release,
            add="+",
        )

        self.main_frame = tk.Frame(
            self.viewport,
            bg="#171b24",
        )
        self.main_frame.place(x=0, y=0, relwidth=1)

        self._scroll_region_job = None
        self._scroll_offset = 0.0
        self._content_height = 0
        self._viewport_height = 0
        self._last_content_size = None
        self._wheel_delta_remainder = 0.0
        self._pending_scroll_delta = 0.0
        self._scroll_update_job = None
        self._pending_scroll_offset = None
        self._scrollbar_update_job = None
        self._scrollbar_dragging = False
        self._responsive_wrap_labels = []

        self.main_frame.bind(
            "<Configure>",
            self.update_scroll_region,
        )
        self.viewport.bind(
            "<Configure>",
            self.resize_scroll_frame,
        )
        self.viewport.bind(
            "<Configure>",
            self._update_responsive_wrap_lengths,
            add="+",
        )
        self.viewport.bind_all(
            "<MouseWheel>",
            self.on_mousewheel,
        )

        # =====================================
        # СОСТОЯНИЕ
        # =====================================

        self.running = True
        self._monitoring_generation = 0
        self._monitoring_after_jobs = {}

        # User feedback is optional, local-only, and isolated from diagnosis.
        self.stage4_feedback_store = RecommendationFeedbackStore()
        self.stage4_feedback_summary = None
        self._stage4_feedback_storage_ready = False
        self._stage4_feedback_tokens = {}
        self._stage4_feedback_values = {}
        self._stage4_feedback_status = {}
        self._stage4_feedback_signature = None
        self.stage4_recommendation_result = None
        try:
            self.stage4_feedback_store.initialize()
            self.stage4_feedback_summary = (
                self.stage4_feedback_store.get_feedback_summary()
            )
            self._stage4_feedback_storage_ready = True
        except (OSError, sqlite3.Error):
            # A feedback-storage failure must never interrupt monitoring.
            pass

        self.start_time = time.monotonic()

        self.raw_cpu = 0.0
        self.raw_ram = 0.0

        self.cpu = 0.0
        self.ram = 0.0

        self.available_ram = 0.0

        self.cpu_history = deque(maxlen=SMOOTHING_SAMPLES)
        self.ram_history = deque(maxlen=SMOOTHING_SAMPLES)

        # Stage 3 tracks recent measurements separately from diagnostics.
        self.stage3_recent_samples = deque(maxlen=600)
        self.stage3_context_tracker = LoadContextTracker(
            confirmations=2,
            minimum_dwell_seconds=45.0,
            stale_after_seconds=90.0,
        )
        self.current_load_context = {
            "context": "unknown",
            "status": "insufficient_data",
            "confidence": "none",
        }

        self.display_cpu = 0.0
        self.display_ram = 0.0

        try:
            self.disk = psutil.disk_usage(self.system_drive)
        except (OSError, PermissionError, psutil.Error):
            self.disk = None

        self.last_metrics_update = 0.0
        self.last_process_update = 0.0
        self.last_disk_update = 0.0
        self.last_history_update = 0.0
        self.last_stage3_history_update = None

        # =====================================
        # МОНИТОРИНГ ПРОЦЕССОВ
        # =====================================

        self.process_monitor = ProcessMonitor()

        self.process_snapshot = {
            "by_ram": [],
            "by_cpu": [],
            "timestamp": None,
        }

        self.by_ram = []
        self.by_cpu = []

        # =====================================
        # ДИАГНОСТИКА
        # =====================================

        self.cpu_high_since = None
        self.cpu_high_streak = 0

        self.ram_pressure_since = None
        self.ram_pressure_streak = 0

        self.diagnoses = []
        self.diagnostic_status = "collecting"
        self.trend_diagnoses = []
        self.correlation_diagnoses = []

        self.trend_analyzer = SystemTrendAnalyzer(
            history_seconds=30,
            ram_growth_threshold=8,
        )

        self.correlation_analyzer = SystemCorrelationAnalyzer(
            window_seconds=30,
            min_samples=8,
            cpu_limit=self.limits["cpu"],
            ram_limit=self.limits["ram"],
            available_ram_limit=1.5,
        )

        self.diagnostic_engine = DiagnosticEngine()

        # =====================================
        # СОБЫТИЯ
        # =====================================

        self.events = []
        self.event_times = {}
        self.previous_ram = None

        # =====================================
        # ЗАПУСК
        # =====================================

        psutil.cpu_percent(interval=None)

        self.create_interface()

        self.root.protocol(
            "WM_DELETE_WINDOW",
            self.close,
        )

        self.update_metrics()
        self.update_processes()
        self.update_disk()
        self.update_interface()

    # =====================================
    # ПРОКРУТКА
    # =====================================

    def update_scroll_region(self, event=None, force=False):
        """Debounce layout measurement until Tk has processed geometry changes."""
        if not getattr(self, "_window_alive", True):
            return

        if event is not None and getattr(event, "widget", None) is self.main_frame:
            size = (event.width, event.height)
            if size == getattr(self, "_last_content_size", None) and not force:
                return
            self._last_content_size = size

        pending_job = getattr(self, "_scroll_region_job", None)
        if pending_job is not None:
            if not force:
                return
            # A width change can schedule this callback before responsive
            # labels have recalculated their wrapped height. Restart the
            # debounce window after the final layout-affecting change.
            try:
                self.root.after_cancel(pending_job)
            except (tk.TclError, AttributeError):
                pass

        # A short delay lets Tk process label wrapping and pack geometry
        # before the content height is measured.
        self._scroll_region_job = self.root.after(
            16,
            self._apply_scroll_region,
        )

    def _apply_scroll_region(self):
        """Recalculate the clipped viewport's content and scrollbar bounds."""
        self._scroll_region_job = None
        if not getattr(self, "_window_alive", True):
            return

        # Flush pending geometry calculations first. Measuring winfo_reqheight
        # before this point can return the previous layout after wraplength or
        # live text changes, leaving the placed frame too short for its panels.
        try:
            self.root.update_idletasks()
        except (AttributeError, tk.TclError):
            pass

        # A Frame managed by place does not automatically adopt a larger
        # requested height when its packed children grow. Explicitly resize
        # the content frame to its latest requested height so pack never has
        # to squeeze the panels into the previous frame height.
        self._content_height = max(
            1,
            int(self.main_frame.winfo_reqheight()),
        )
        self._viewport_height = max(0, self.viewport.winfo_height())
        self.main_frame.place_configure(height=self._content_height)

        # A geometry refresh must not consume or replay queued wheel input.
        # The pending movement is applied later against the current offset.
        self._apply_scroll_offset(self._scroll_offset)

    def _flush_pending_scroll(self):
        """Apply the latest wheel position once per scheduled render interval."""
        self._scroll_update_job = None
        delta = getattr(self, "_pending_scroll_delta", 0.0)
        self._pending_scroll_delta = 0.0
        if delta:
            self._apply_scroll_offset(self._scroll_offset + delta)

    def _commit_pending_wheel_scroll(self):
        """Apply queued wheel input before processing another scroll command."""
        job = getattr(self, "_scroll_update_job", None)
        if job is not None:
            try:
                self.root.after_cancel(job)
            except (tk.TclError, AttributeError):
                pass
            self._scroll_update_job = None
        self._flush_pending_scroll()

    def _commit_pending_scroll(self):
        """Finish queued drag and wheel movement before another scroll action."""
        self._flush_pending_scrollbar_move()
        self._commit_pending_wheel_scroll()

    def _apply_scroll_offset(self, offset):
        """Move the content frame inside its clipped parent viewport."""
        maximum = max(
            0.0,
            float(self._content_height - self._viewport_height),
        )
        try:
            requested = float(offset)
        except (TypeError, ValueError, OverflowError):
            requested = 0.0

        self._scroll_offset = min(max(requested, 0.0), maximum)
        self.main_frame.place_configure(y=-int(round(self._scroll_offset)))
        self._update_scrollbar()

    def _update_scrollbar(self):
        content_height = max(0, int(self._content_height))
        viewport_height = max(0, int(self._viewport_height))

        # Do not call ttk.Scrollbar.set() while the user is dragging its
        # thumb. Repositioning the thumb from inside its own command callback
        # can fight pointer tracking and produce stale/repeated redraws.
        if getattr(self, "_scrollbar_dragging", False):
            return

        if content_height <= 0 or viewport_height >= content_height:
            self.scrollbar.set(0.0, 1.0)
            return

        first = self._scroll_offset / content_height
        last = min(1.0, (self._scroll_offset + viewport_height) / content_height)
        self.scrollbar.set(first, last)

    def _on_scrollbar_press(self, event=None):
        """Suspend programmatic thumb updates for the duration of a drag."""
        self._scrollbar_dragging = True

    def _on_scrollbar_release(self, event=None):
        """Apply the final drag position and synchronize the thumb once."""
        self._flush_pending_scrollbar_move()
        self._scrollbar_dragging = False
        self._update_scrollbar()

    def _schedule_scrollbar_move(self, offset):
        """Keep only the newest thumb position and render at most ~60 FPS."""
        self._pending_scroll_offset = float(offset)
        if getattr(self, "_scrollbar_update_job", None) is None:
            self._scrollbar_update_job = self.root.after(
                16,
                self._flush_pending_scrollbar_move,
            )

    def _flush_pending_scrollbar_move(self):
        """Apply the latest queued absolute position from scrollbar dragging."""
        job = getattr(self, "_scrollbar_update_job", None)
        if job is not None:
            try:
                self.root.after_cancel(job)
            except (tk.TclError, AttributeError):
                pass
            self._scrollbar_update_job = None

        offset = getattr(self, "_pending_scroll_offset", None)
        self._pending_scroll_offset = None
        if offset is not None:
            self._apply_scroll_offset(offset)

    def scroll_content(self, *args):
        """Handle ttk.Scrollbar's moveto/scroll commands without a Canvas."""
        if not args:
            return

        command = str(args[0])
        if command == "moveto" and len(args) >= 2:
            try:
                fraction = float(args[1])
            except (TypeError, ValueError, OverflowError):
                return
            if not math.isfinite(fraction):
                return
            fraction = min(max(fraction, 0.0), 1.0)
            # Apply any pending wheel movement before translating the thumb
            # fraction into an absolute content offset.
            self._commit_pending_wheel_scroll()
            maximum = max(0, self._content_height - self._viewport_height)
            # Scrollbar drag events can arrive much faster than Tk can
            # repaint a tall widget tree. Coalesce them and apply only the
            # newest absolute position once per frame.
            self._schedule_scrollbar_move(maximum * fraction)
            return

        self._commit_pending_wheel_scroll()
        if command == "scroll" and len(args) >= 3:
            try:
                amount = int(args[1])
            except (TypeError, ValueError, OverflowError):
                return
            unit = 48 if str(args[2]) == "units" else max(
                48,
                self._viewport_height - 48,
            )
            self._apply_scroll_offset(self._scroll_offset + amount * unit)

    def resize_scroll_frame(self, event):
        """Refresh viewport bounds when the visible parent changes size."""
        self.update_scroll_region()

    def on_mousewheel(self, event):
        """Scroll by accumulated Windows wheel steps, preserving partial deltas."""
        try:
            delta = float(event.delta)
        except (AttributeError, TypeError, ValueError, OverflowError):
            return "break"

        if not math.isfinite(delta) or delta == 0:
            return "break"

        self._wheel_delta_remainder += delta
        steps = int(self._wheel_delta_remainder / 120)
        if steps:
            self._wheel_delta_remainder -= steps * 120
            # Keep queued input as a relative delta, not an absolute
            # position that can become stale after a geometry refresh.
            self._pending_scroll_delta = (
                getattr(self, "_pending_scroll_delta", 0.0)
                - steps * 48.0
            )

            # Coalesce bursts of wheel events into at most one frame move
            # per ~16 ms instead of moving the whole widget for every event.
            if getattr(self, "_scroll_update_job", None) is None:
                self._scroll_update_job = self.root.after(
                    16,
                    self._flush_pending_scroll,
                )

        return "break"

    # =====================================
    # ИНТЕРФЕЙС
    # =====================================

    def create_interface(self):

        style = ttk.Style()
        style.theme_use("clam")

        style.configure(
            "CPU.Horizontal.TProgressbar",
            troughcolor="#303746",
            background="#36a2eb",
            bordercolor="#303746",
            lightcolor="#36a2eb",
            darkcolor="#36a2eb",
        )

        style.configure(
            "RAM.Horizontal.TProgressbar",
            troughcolor="#303746",
            background="#a879f5",
            bordercolor="#303746",
            lightcolor="#a879f5",
            darkcolor="#a879f5",
        )

        style.configure(
            "TCombobox",
            fieldbackground="#303746",
            background="#303746",
            foreground="#e6edf7",
            arrowcolor="#cbd5e1",
            bordercolor="#46556b",
            lightcolor="#46556b",
            darkcolor="#46556b",
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", "#303746")],
            foreground=[("readonly", "#e6edf7")],
            selectbackground=[("readonly", "#303746")],
            selectforeground=[("readonly", "#e6edf7")],
        )

        tk.Label(
            self.main_frame,
            text="PC ASSISTANT",
            font=("Segoe UI", 22, "bold"),
            fg="white",
            bg="#171b24",
        ).pack(pady=(15, 2))

        tk.Label(
            self.main_frame,
            text="Мониторинг системы в реальном времени",
            font=("Segoe UI", 10),
            fg="#9ba7ba",
            bg="#171b24",
        ).pack(pady=(0, 10))

        # Быстрая навигация по длинному экрану мониторинга.
        navigation = tk.Frame(
            self.main_frame,
            bg="#171b24",
        )
        navigation.pack(fill="x", padx=20, pady=(0, 12))

        self.navigation_targets = {}
        navigation_items = (
            ("Состояние", "metrics"),
            ("Диагностика", "diagnostics"),
            ("Рекомендации", "recommendations"),
            ("Процессы", "processes"),
            ("События", "events"),
        )
        for column, (label, target) in enumerate(navigation_items):
            button = tk.Button(
                navigation,
                text=label,
                command=lambda key=target: self.scroll_to_section(key),
                font=("Segoe UI", 9, "bold"),
                bg="#26364b",
                fg="#dce8f7",
                activebackground="#365273",
                activeforeground="white",
                relief="flat",
                padx=10,
                pady=6,
                cursor="hand2",
                takefocus=True,
            )
            button.grid(row=0, column=column, padx=3, sticky="ew")
            navigation.grid_columnconfigure(column, weight=1)

        metrics = tk.Frame(
            self.main_frame,
            bg="#222938",
            padx=20,
            pady=15,
        )
        self._style_panel(metrics, accent=True)

        metrics.pack(fill="x", padx=20)
        self.navigation_targets["metrics"] = metrics

        tk.Label(
            metrics,
            text="ТЕКУЩАЯ НАГРУЗКА",
            font=("Segoe UI", 10, "bold"),
            fg="#8fbfff",
            bg="#222938",
        ).pack(anchor="w", pady=(0, 5))

        self.cpu_label = self.create_metric(
            metrics,
            "CPU",
            "CPU.Horizontal.TProgressbar",
        )

        self.ram_label = self.create_metric(
            metrics,
            "RAM",
            "RAM.Horizontal.TProgressbar",
        )

        disk_frame = tk.Frame(
            self.main_frame,
            bg="#222938",
            padx=15,
            pady=10,
        )
        self._style_panel(disk_frame)
        disk_frame.pack(
            fill="x",
            padx=20,
            pady=(8, 5),
        )

        tk.Label(
            disk_frame,
            text="ПАМЯТЬ И СИСТЕМНЫЙ ДИСК",
            font=("Segoe UI", 11, "bold"),
            fg="white",
            bg="#222938",
        ).pack(anchor="w")

        self.disk_label = tk.Label(
            disk_frame,
            text="Получение данных о памяти и диске...",
            font=("Segoe UI", 9),
            fg="#cbd5e1",
            bg="#222938",
            justify="left",
            anchor="w",
        )
        self.disk_label.pack(fill="x", pady=(5, 0))

        # Индивидуальный профиль устройства
        device_frame = tk.Frame(
            self.main_frame,
            bg="#222938",
            padx=15,
            pady=10,
        )
        self._style_panel(device_frame)
        device_frame.pack(fill="x", padx=20, pady=5)

        tk.Label(
            device_frame,
            text="ПРОФИЛЬ ЭТОГО УСТРОЙСТВА",
            font=("Segoe UI", 11, "bold"),
            fg="white",
            bg="#222938",
        ).pack(anchor="w")

        self.device_label = tk.Label(
            device_frame,
            text=format_device_profile(self.device_profile),
            font=("Segoe UI", 9),
            fg="#cbd5e1",
            bg="#222938",
            justify="left",
            anchor="w",
        )
        self.device_label.pack(fill="x", pady=(5, 0))

        # Историческая аналитика
        analytics_frame = tk.Frame(
            self.main_frame,
            bg="#222938",
            padx=15,
            pady=10,
        )
        self._style_panel(analytics_frame)
        analytics_frame.pack(fill="x", padx=20, pady=5)

        tk.Label(
            analytics_frame,
            text="ИСТОРИЯ И ТЕНДЕНЦИИ",
            font=("Segoe UI", 11, "bold"),
            fg="white",
            bg="#222938",
        ).pack(anchor="w")

        self.analytics_label = tk.Label(
            analytics_frame,
            text="Сбор истории для анализа...",
            font=("Segoe UI", 9),
            fg="#cbd5e1",
            bg="#222938",
            justify="left",
            anchor="w",
        )
        self.analytics_label.pack(fill="x", pady=(5, 0))

        # Долгосрочная аналитика второго этапа
        stage2_frame = tk.Frame(
            self.main_frame,
            bg="#222938",
            padx=15,
            pady=10,
        )
        self._style_panel(stage2_frame)
        stage2_frame.pack(fill="x", padx=20, pady=5)

        tk.Label(
            stage2_frame,
            text="ДОЛГОСРОЧНАЯ АНАЛИТИКА",
            font=("Segoe UI", 11, "bold"),
            fg="white",
            bg="#222938",
        ).pack(anchor="w")

        self.stage2_analytics_label = tk.Label(
            stage2_frame,
            text="Подготовка анализа сохранённой истории...",
            font=("Segoe UI", 9),
            fg="#cbd5e1",
            bg="#222938",
            justify="left",
            anchor="w",
            wraplength=self._current_wraplength(),
        )
        self.stage2_analytics_label.pack(fill="x", pady=(5, 0))
        self._register_responsive_wrap_label(self.stage2_analytics_label)

        # Индивидуальная аналитика третьего этапа
        stage3_frame = tk.Frame(
            self.main_frame,
            bg="#222938",
            padx=15,
            pady=10,
        )
        self._style_panel(stage3_frame)
        stage3_frame.pack(fill="x", padx=20, pady=5)

        tk.Label(
            stage3_frame,
            text="ИНДИВИДУАЛЬНАЯ НОРМА УСТРОЙСТВА",
            font=("Segoe UI", 11, "bold"),
            fg="white",
            bg="#222938",
        ).pack(anchor="w")

        self.stage3_analytics_label = tk.Label(
            stage3_frame,
            text="Сбор наблюдений для индивидуальной нормы...",
            font=("Segoe UI", 9),
            fg="#cbd5e1",
            bg="#222938",
            justify="left",
            anchor="w",
            wraplength=self._current_wraplength(),
        )
        self.stage3_analytics_label.pack(fill="x", pady=(5, 0))
        self._register_responsive_wrap_label(self.stage3_analytics_label)

        # Диагностика

        diagnosis_frame = tk.Frame(
            self.main_frame,
            bg="#222938",
            padx=15,
            pady=12,
        )

        self._style_panel(diagnosis_frame, accent=True)

        diagnosis_frame.pack(
            fill="x",
            padx=20,
            pady=5,
        )
        self.navigation_targets["diagnostics"] = diagnosis_frame

        diagnosis_header = tk.Frame(
            diagnosis_frame,
            bg="#222938",
        )
        diagnosis_header.pack(fill="x", pady=(0, 10))

        tk.Label(
            diagnosis_header,
            text="ИНТЕЛЛЕКТУАЛЬНАЯ ДИАГНОСТИКА",
            font=("Segoe UI", 12, "bold"),
            fg="white",
            bg="#222938",
        ).pack(side="left", anchor="w")

        tk.Label(
            diagnosis_header,
            text="Стиль объяснений:",
            font=("Segoe UI", 9),
            fg="#aab6c8",
            bg="#222938",
        ).pack(side="left", padx=(15, 5))

        self.style_names = {
            item["name"]: item["id"]
            for item in (
                {"id": key, "name": value["name"]}
                for key, value in STYLES.items()
            )
        }
        self.style_selector = ttk.Combobox(
            diagnosis_header,
            values=list(self.style_names),
            state="readonly",
            width=23,
        )
        self.style_selector.set(STYLES[self.explanation_style]["name"])
        self.style_selector.pack(side="left")
        self.style_selector.bind(
            "<<ComboboxSelected>>",
            self.on_explanation_style_changed,
        )

        self.diagnostic_status_label = tk.Label(
            diagnosis_frame,
            text="ПРОВЕРКА СИСТЕМЫ",
            font=("Segoe UI", 9, "bold"),
            fg="#a9d1ff",
            bg="#2b3c50",
            justify="left",
            anchor="w",
            padx=9,
            pady=5,
        )
        self.diagnostic_status_label.pack(anchor="w", pady=(0, 7))

        self.diagnosis_label = tk.Label(
            diagnosis_frame,
            text="Сбор данных для диагностики...",
            font=("Segoe UI", 10),
            fg="#cbd5e1",
            bg="#222938",
            justify="left",
            anchor="w",
            wraplength=self._current_wraplength(),
        )

        self.diagnosis_label.pack(
            fill="x",
            pady=5,
        )
        self._register_responsive_wrap_label(self.diagnosis_label)

        # Контекстные рекомендации четвёртого этапа
        stage4_frame = tk.Frame(
            self.main_frame,
            bg="#222938",
            padx=15,
            pady=10,
        )
        self._style_panel(stage4_frame)
        stage4_frame.pack(fill="x", padx=20, pady=5)
        self.navigation_targets["recommendations"] = stage4_frame

        tk.Label(
            stage4_frame,
            text="ПОДХОДЯЩИЕ ДЕЙСТВИЯ",
            font=("Segoe UI", 11, "bold"),
            fg="white",
            bg="#222938",
        ).pack(anchor="w")

        self.stage4_recommendation_label = tk.Label(
            stage4_frame,
            text="Ожидание результатов диагностики...",
            font=("Segoe UI", 9),
            fg="#cbd5e1",
            bg="#222938",
            justify="left",
            anchor="w",
            wraplength=self._current_wraplength(),
        )
        self.stage4_recommendation_label.pack(fill="x", pady=(5, 0))
        self._register_responsive_wrap_label(self.stage4_recommendation_label)

        self.stage4_feedback_frame = tk.Frame(
            stage4_frame,
            bg="#222938",
            padx=0,
            pady=3,
        )
        self.stage4_feedback_frame.pack(fill="x", pady=(8, 0))

        # Процессы

        processes = tk.Frame(
            self.main_frame,
            bg="#222938",
            padx=15,
            pady=10,
        )
        self._style_panel(processes)

        processes.pack(
            fill="both",
            expand=True,
            padx=20,
            pady=5,
        )
        self.navigation_targets["processes"] = processes

        tk.Label(
            processes,
            text="10 ПРОЦЕССОВ С НАИБОЛЬШИМ ПОТРЕБЛЕНИЕМ RAM",
            font=("Segoe UI", 11, "bold"),
            fg="white",
            bg="#222938",
        ).pack(anchor="w")

        tk.Label(
            processes,
            text="Снимки обновляются примерно раз в секунду.",
            font=("Segoe UI", 8),
            fg="#94a3b8",
            bg="#222938",
        ).pack(anchor="w", pady=(2, 5))

        self.ram_processes = self.create_text_area(processes)

        tk.Label(
            processes,
            text="10 ПРОЦЕССОВ С НАИБОЛЬШЕЙ ЗАГРУЗКОЙ CPU",
            font=("Segoe UI", 11, "bold"),
            fg="white",
            bg="#222938",
        ).pack(anchor="w", pady=(10, 0))

        self.cpu_processes = self.create_text_area(processes)

        # События

        events_frame = tk.Frame(
            self.main_frame,
            bg="#222938",
            padx=15,
            pady=10,
        )
        self._style_panel(events_frame)

        events_frame.pack(
            fill="x",
            padx=20,
            pady=5,
        )
        self.navigation_targets["events"] = events_frame

        tk.Label(
            events_frame,
            text="ИСТОРИЯ СОБЫТИЙ",
            font=("Segoe UI", 11, "bold"),
            fg="white",
            bg="#222938",
        ).pack(anchor="w")

        self.events_label = tk.Label(
            events_frame,
            text="Пока событий нет.",
            font=("Segoe UI", 10),
            fg="#b9c5d8",
            bg="#222938",
            justify="left",
            anchor="w",
        )

        self.events_label.pack(
            fill="x",
            pady=5,
        )

        # Нижняя панель

        footer = tk.Frame(
            self.main_frame,
            bg="#171b24",
        )

        footer.pack(
            fill="x",
            padx=20,
            pady=12,
        )

        self.uptime_label = tk.Label(
            footer,
            text="Время работы: 00:00:00",
            font=("Segoe UI", 10),
            fg="#9ba7ba",
            bg="#171b24",
        )

        self.uptime_label.pack(side="left")

        self.monitor_status_label = tk.Label(
            footer,
            text="Мониторинг активен",
            font=("Segoe UI", 9, "bold"),
            fg="#55c58a",
            bg="#171b24",
        )
        self.monitor_status_label.pack(side="left", padx=(16, 0))

        self.stop_monitoring_button = tk.Button(
            footer,
            text="Остановить мониторинг",
            command=self.stop_monitoring,
            bg="#b83c48",
            fg="white",
            activebackground="#d34b58",
            activeforeground="white",
            relief="flat",
            padx=15,
            pady=8,
            font=("Segoe UI", 10, "bold"),
            cursor="hand2",
        )
        self.stop_monitoring_button.pack(side="right")

        self.resume_monitoring_button = tk.Button(
            footer,
            text="Возобновить мониторинг",
            command=self.resume_monitoring,
            bg="#23865b",
            fg="white",
            activebackground="#2da873",
            activeforeground="white",
            relief="flat",
            padx=15,
            pady=8,
            font=("Segoe UI", 10, "bold"),
            cursor="hand2",
        )

        # Every section can grow when live text is replaced. Track geometry
        # changes throughout the content tree, not only on the outer frame.
        self._bind_content_geometry_notifications()

    def scroll_to_section(self, section):
        """Scroll to a named section without disturbing pending user input."""
        target = getattr(self, "navigation_targets", {}).get(section)
        if target is None:
            return

        try:
            if not target.winfo_exists():
                return
            self.root.update_idletasks()
            self._commit_pending_scroll()
            target_top = target.winfo_y()
            self._apply_scroll_offset(calculate_section_offset(target_top))
        except (tk.TclError, AttributeError):
            return

    def _current_wraplength(self):
        """Return a readable text width for the current monitoring viewport."""
        return calculate_wraplength(self.viewport.winfo_width())

    def _register_responsive_wrap_label(self, widget):
        """Track a long-text label so it follows the available window width."""
        if widget not in self._responsive_wrap_labels:
            self._responsive_wrap_labels.append(widget)
        widget.configure(wraplength=self._current_wraplength())

    def _update_responsive_wrap_lengths(self, event=None):
        """Reflow all long-text labels, including dynamically rendered feedback."""
        width = getattr(event, "width", None)
        wraplength = calculate_wraplength(
            width if width is not None else self.viewport.winfo_width()
        )

        widgets = set(self._responsive_wrap_labels)
        pending = [self.main_frame]
        while pending:
            parent = pending.pop()
            try:
                children = parent.winfo_children()
            except tk.TclError:
                continue
            for child in children:
                pending.append(child)
                try:
                    if "wraplength" in child.keys():
                        widgets.add(child)
                except (AttributeError, tk.TclError):
                    continue

        active = []
        wraplength_changed = False
        for widget in widgets:
            try:
                if not widget.winfo_exists():
                    continue

                try:
                    current_wraplength = int(float(widget.cget("wraplength")))
                except (AttributeError, TypeError, ValueError, OverflowError, tk.TclError):
                    current_wraplength = None

                if current_wraplength != wraplength:
                    widget.configure(wraplength=wraplength)
                    wraplength_changed = True
                active.append(widget)
            except tk.TclError:
                continue
        self._responsive_wrap_labels = active

        # The viewport's Configure handler may have scheduled a measurement
        # before these labels changed their requested height. Force the
        # pending measurement to run after this reflow has settled.
        if wraplength_changed:
            self.update_scroll_region(force=True)

    def _bind_content_geometry_notifications(self, widget=None):
        """Schedule scroll sizing when any content section changes geometry."""
        if widget is None:
            widget = self.main_frame

        try:
            widget.bind(
                "<Configure>",
                self.update_scroll_region,
                add="+",
            )
        except (AttributeError, tk.TclError):
            pass

        try:
            children = widget.winfo_children()
        except (AttributeError, tk.TclError):
            children = ()

        for child in children:
            self._bind_content_geometry_notifications(child)

    def on_explanation_style_changed(self, event=None):
        """Change only presentation; diagnostic profile and thresholds stay intact."""
        selected = self.style_names.get(self.style_selector.get(), "casual")
        self.explanation_style = normalize_style(selected)
        save_settings({
            "explanation_style": self.explanation_style,
        })
        if hasattr(self, "diagnosis_label"):
            self.diagnosis_label.config(text=self.render_diagnostics())

    def refresh_historical_analytics(self, now=None, force=False):
        if now is None:
            now = time.monotonic()

        if (
            not force
            and now - self.last_analytics_update < ANALYTICS_REFRESH_SECONDS
        ):
            return

        try:
            rows = history.get_history(limit=30)
            summary = summarize_system_history(rows)
            self.device_profile = build_device_profile(
                self.profile,
                samples=rows,
                facts=self.device_facts,
            )
            self.device_label.config(
                text=format_device_profile(self.device_profile)
            )

            lines = [
                f"Измерений в окне: {summary['sample_count']}",
                format_trend("CPU", summary["cpu"]),
                format_trend("RAM", summary["ram"]),
                format_trend("Занятое место на диске", summary["disk"]),
            ]

            # Show trends only for processes active in the current snapshot.
            process_names = []
            for item in self.by_ram[:3] + self.by_cpu[:3]:
                name = item.get("name")
                if name and name not in process_names:
                    process_names.append(name)

            process_lines = []
            for name in process_names[:3]:
                process_result = history.analyze_process_history(
                    name,
                    limit=60,
                )
                memory_trend = process_result["memory"]
                cpu_trend = process_result["cpu"]
                if (
                    memory_trend["status"] == "insufficient_data"
                    and cpu_trend["status"] == "insufficient_data"
                ):
                    continue
                process_lines.append(
                    f"{name}: "
                    f"RAM {memory_trend['status']} "
                    f"({memory_trend['change']:+.1f} МБ); "
                    f"CPU {cpu_trend['status']} "
                    f"({cpu_trend['change']:+.1f} п.п.)"
                )

            if process_lines:
                lines.append("Активные процессы:")
                lines.extend(process_lines)

            self.analytics_label.config(text="\n".join(lines))
            self.last_analytics_update = now

        except Exception as error:
            self.analytics_label.config(
                text=f"Историческая аналитика временно недоступна: {error}"
            )
            self.last_analytics_update = now

    def refresh_stage2_analytics(self, now=None, force=False):
        """Start Stage 2 analytics off the Tkinter UI thread."""
        if now is None:
            now = time.monotonic()

        if not getattr(self, "running", False):
            return
        if getattr(self, "stage2_analytics_running", False):
            return
        if (
            not force
            and now - getattr(self, "last_stage2_analytics_update", 0.0)
            < STAGE2_ANALYTICS_REFRESH_SECONDS
        ):
            return

        self.last_stage2_analytics_update = now
        self.stage2_analytics_running = True

        label = getattr(self, "stage2_analytics_label", None)
        if label is not None:
            label.config(
                text="Анализ истории за часы и дни выполняется в фоновом режиме..."
            )

        worker = threading.Thread(
            target=self._collect_stage2_analytics,
            name="PCAssistant-Stage2Analytics",
            daemon=True,
        )
        self.stage2_analytics_thread = worker
        try:
            worker.start()
        except RuntimeError as error:
            self.stage2_analytics_running = False
            self.stage2_analytics_thread = None
            if label is not None:
                label.config(
                    text=f"Не удалось запустить долгосрочную аналитику: {error}"
                )

    def _collect_stage2_analytics(self):
        """Worker target: perform database reads and calculations only."""
        try:
            result = analyze_saved_history()
            message = (True, result)
        except Exception as error:
            message = (False, str(error))

        try:
            self.stage2_analytics_queue.put_nowait(message)
        except queue.Full:
            # The UI will consume the already queued result on its next tick.
            pass

    def poll_stage2_analytics_result(self):
        """Apply a completed worker result on the Tkinter main thread."""
        result_queue = getattr(self, "stage2_analytics_queue", None)
        if result_queue is None:
            return

        try:
            succeeded, payload = result_queue.get_nowait()
        except queue.Empty:
            return

        self.stage2_analytics_running = False
        self.stage2_analytics_thread = None

        if not getattr(self, "running", False):
            return

        label = getattr(self, "stage2_analytics_label", None)
        if label is None:
            return

        if succeeded:
            self.stage2_analytics_data = payload
            label.config(text=format_long_term_summary(payload))
        else:
            label.config(
                text=(
                    "Долгосрочная аналитика временно недоступна: "
                    f"{payload}"
                )
            )


    def refresh_stage3_analytics(self, now=None, force=False):
        """Start Stage 3 personal-baseline analysis in a worker thread."""
        if now is None:
            now = time.monotonic()

        if not getattr(self, "running", False):
            return
        if getattr(self, "stage3_analytics_running", False):
            return
        if (
            not force
            and now - getattr(self, "last_stage3_analytics_update", 0.0)
            < STAGE3_ANALYTICS_REFRESH_SECONDS
        ):
            return

        self.last_stage3_analytics_update = now
        self.stage3_analytics_running = True

        label = getattr(self, "stage3_analytics_label", None)
        if label is not None:
            label.config(
                text="Сопоставление с индивидуальной историей выполняется..."
            )

        worker = threading.Thread(
            target=self._collect_stage3_analytics,
            name="PCAssistant-Stage3Analytics",
            daemon=True,
        )
        self.stage3_analytics_thread = worker
        try:
            worker.start()
        except RuntimeError as error:
            self.stage3_analytics_running = False
            self.stage3_analytics_thread = None
            if label is not None:
                label.config(
                    text=f"Не удалось запустить индивидуальную аналитику: {error}"
                )

    def _collect_stage3_analytics(self):
        """Worker target: read persisted context history and format a summary."""
        try:
            result = analyze_saved_device_context(self.device_facts)
            message = (True, result)
        except Exception as error:
            message = (False, str(error))

        try:
            self.stage3_analytics_queue.put_nowait(message)
        except queue.Full:
            pass

    def poll_stage3_analytics_result(self):
        """Apply a completed Stage 3 worker result on the Tkinter main thread."""
        result_queue = getattr(self, "stage3_analytics_queue", None)
        if result_queue is None:
            return

        try:
            succeeded, payload = result_queue.get_nowait()
        except queue.Empty:
            return

        self.stage3_analytics_running = False
        self.stage3_analytics_thread = None

        if not getattr(self, "running", False):
            return

        label = getattr(self, "stage3_analytics_label", None)
        if label is None:
            return

        if succeeded:
            self.stage3_analytics_data = payload
            label.config(text=format_device_context_summary(payload))
        else:
            label.config(
                text=(
                    "Индивидуальная аналитика временно недоступна: "
                    f"{payload}"
                )
            )

    def _style_panel(self, frame, accent=False):
        """Apply one consistent card outline across monitoring sections."""
        border = "#47698f" if accent else "#344154"
        frame.configure(
            highlightthickness=1,
            highlightbackground=border,
            highlightcolor=border,
        )

    def create_metric(self, parent, name, style_name):

        frame = tk.Frame(
            parent,
            bg="#222938",
        )

        frame.pack(fill="x", pady=8)

        label = tk.Label(
            frame,
            text=f"{name}: 0.0%",
            font=("Segoe UI", 16, "bold"),
            fg="white",
            bg="#222938",
        )

        label.pack(anchor="w")

        bar = ttk.Progressbar(
            frame,
            maximum=100,
            style=style_name,
        )

        bar.pack(fill="x", pady=(7, 0))

        return label, bar

    def create_text_area(self, parent):

        label = tk.Label(
            parent,
            text="Ожидание данных...",
            font=("Consolas", 9),
            fg="#cbd5e1",
            bg="#222938",
            justify="left",
            anchor="w",
        )

        label.pack(fill="x", pady=3)

        return label

    # =====================================
    # СГЛАЖИВАНИЕ
    # =====================================

    @staticmethod
    def calculate_average(values):

        if not values:
            return 0.0

        return sum(values) / len(values)

    def smooth_values(self):

        self.cpu = self.calculate_average(
            self.cpu_history
        )

        self.ram = self.calculate_average(
            self.ram_history
        )

    # =====================================
    # ДЛИТЕЛЬНОСТЬ НАГРУЗКИ CPU
    # =====================================

    def update_cpu_duration(self, now=None):

        if now is None:
            now = time.monotonic()

        if self.raw_cpu >= self.limits["cpu"]:

            if self.cpu_high_since is None:
                self.cpu_high_since = now

            elapsed = max(
                0.0,
                now - self.cpu_high_since,
            )

            self.cpu_high_streak = (
                int(elapsed / (METRICS_INTERVAL / 1000))
                + 1
            )

        else:
            self.cpu_high_since = None
            self.cpu_high_streak = 0

    def update_ram_pressure_duration(self, now=None):
        """Отслеживает непрерывное давление на оперативную память."""

        if now is None:
            now = time.monotonic()

        ram_pressure = (
            self.raw_ram >= self.limits["ram"]
            or self.available_ram <= 1.5
        )

        if ram_pressure:
            if self.ram_pressure_since is None:
                self.ram_pressure_since = now

            elapsed = max(0.0, now - self.ram_pressure_since)
            self.ram_pressure_streak = (
                int(elapsed / (METRICS_INTERVAL / 1000)) + 1
            )
        else:
            self.ram_pressure_since = None
            self.ram_pressure_streak = 0

    # =====================================
    # СБОР МЕТРИК
    # =====================================

    def reset_diagnostic_sampling_state(self, status="collecting"):
        """Clear time-series continuity after monitoring data is interrupted."""
        self.cpu_high_since = None
        self.cpu_high_streak = 0
        self.ram_pressure_since = None
        self.ram_pressure_streak = 0

        for name in (
            "trend_analyzer",
            "correlation_analyzer",
            "diagnostic_engine",
        ):
            analyzer = getattr(self, name, None)
            reset = getattr(analyzer, "reset", None)
            if callable(reset):
                try:
                    reset()
                except Exception:
                    pass

        # Stage 3 has its own short rolling window and hysteresis state.
        # Clear both so observations on opposite sides of a long pause are
        # never classified as one continuous workload.
        recent = getattr(self, "stage3_recent_samples", None)
        if hasattr(recent, "clear"):
            recent.clear()
        tracker = getattr(self, "stage3_context_tracker", None)
        reset_tracker = getattr(tracker, "reset", None)
        if callable(reset_tracker):
            try:
                reset_tracker()
            except Exception:
                pass
        self.current_load_context = {
            "context": "unknown",
            "status": "insufficient_data",
            "confidence": "none",
        }
        self.previous_ram = None

        self.trend_diagnoses = []
        self.correlation_diagnoses = []
        self.diagnoses = []
        self.diagnostic_status = status

    def handle_metric_sampling_gap(self, now=None):
        """Reset live diagnostic windows when expected samples were missed."""
        if now is None:
            now = time.monotonic()
        try:
            last_sample = float(getattr(self, "last_metrics_update", 0.0))
            current_time = float(now)
        except (TypeError, ValueError, OverflowError):
            return False

        if (
            last_sample <= 0
            or not math.isfinite(last_sample)
            or not math.isfinite(current_time)
            or current_time - last_sample <= MAX_METRICS_SAMPLE_GAP_SECONDS
        ):
            return False

        self.reset_diagnostic_sampling_state()
        if hasattr(self, "events") and hasattr(self, "event_times"):
            self.add_event(
                "metrics_sampling_gap",
                "Обнаружен перерыв в сборе показателей; серии нагрузки и тренды сброшены.",
            )
        return True

    def update_metrics(self):

        if not self.running:
            return

        self._schedule_monitoring_callback(METRICS_INTERVAL, self.update_metrics)
        now = time.monotonic()
        self.handle_metric_sampling_gap(now)

        try:
            self.raw_cpu = psutil.cpu_percent(interval=None)
            memory = psutil.virtual_memory()
            self.raw_ram = memory.percent
            self.available_ram = memory.available / (1024 ** 3)
        except Exception as error:
            self.reset_diagnostic_sampling_state(status="insufficient_data")
            self.last_metrics_update = now
            self.add_event(
                "metrics_collection_error",
                f"Не удалось получить системные показатели: {error}",
            )
            return

        self.cpu_history.append(self.raw_cpu)
        self.ram_history.append(self.raw_ram)
        self.stage3_recent_samples.append({
            "timestamp": datetime.now().astimezone().isoformat(
                timespec="milliseconds"
            ),
            "cpu_percent": self.raw_cpu,
            "ram_percent": self.raw_ram,
        })

        self.smooth_values()
        self.update_cpu_duration(now)
        self.update_ram_pressure_duration(now)

        # Анализ трендов

        try:
            self.trend_analyzer.add_sample(
                timestamp=now,
                cpu=self.raw_cpu,
                ram=self.raw_ram,
            )
            self.trend_diagnoses = self.trend_analyzer.analyze()
        except Exception as error:
            self.trend_diagnoses = []
            self.add_event(
                "trend_analysis_error",
                f"Не удалось обновить анализ тенденций: {error}",
            )

        # Анализ взаимосвязей
        try:
            self.correlation_analyzer.add_sample(
                timestamp=now,
                cpu=self.raw_cpu,
                ram=self.raw_ram,
                available_ram=self.available_ram,
            )
            self.correlation_diagnoses = self.correlation_analyzer.analyze()
        except Exception as error:
            self.correlation_diagnoses = []
            self.add_event(
                "correlation_analysis_error",
                f"Не удалось обновить анализ взаимосвязей: {error}",
            )

        # События и диагностика
        self.analyze_events(now)
        try:
            self.run_diagnostics(now)
        except Exception as error:
            self.diagnoses = []
            self.diagnostic_status = "collecting"
            self.add_event(
                "diagnostic_engine_error",
                f"Ошибка диагностического ядра: {error}",
            )

        # Сохранение истории

        self.save_history_if_due(now)

        self.last_metrics_update = now

    # =====================================
    # МОНИТОРИНГ ПРОЦЕССОВ
    # =====================================

    def update_processes(self):

        if not self.running:
            return

        self._schedule_monitoring_callback(PROCESS_INTERVAL, self.update_processes)
        try:
            self.process_snapshot = (
                self.process_monitor.update(limit=10)
            )

            self.last_process_update = time.monotonic()

            # Приводим данные к единому формату.
            # Старые ключи memory и cpu оставлены
            # для совместимости с остальным кодом.

            self.by_ram = [
                {
                    **item,
                    "memory": item["memory_mb"],
                    "cpu": item["cpu_percent"],
                }
                for item in self.process_snapshot["by_ram"]
            ]

            self.by_cpu = [
                {
                    **item,
                    "memory": item["memory_mb"],
                    "cpu": item["cpu_percent"],
                }
                for item in self.process_snapshot["by_cpu"]
            ]

        except Exception as error:
            self.add_event(
                "process_monitor_error",
                f"Ошибка мониторинга процессов: {error}",
            )

    # =====================================
    # ОБНОВЛЕНИЕ ДИСКА
    # =====================================

    def update_disk(self):

        if not self.running:
            return

        self._schedule_monitoring_callback(DISK_INTERVAL, self.update_disk)
        try:
            self.disk = psutil.disk_usage(self.system_drive)
            self.last_disk_update = time.monotonic()

        except (OSError, PermissionError, psutil.Error) as error:
            self.disk = None
            self.add_event(
                "disk_monitor_error",
                f"Не удалось прочитать системный диск {self.system_drive}: {error}",
            )

    # =====================================
    # СОХРАНЕНИЕ ИСТОРИИ
    # =====================================

    def build_load_context_observation(self, now=None):
        """Classify recent system load and stabilize context transitions."""
        if now is None:
            now = time.monotonic()

        samples = list(getattr(self, "stage3_recent_samples", []))
        try:
            classification = classify_load_context(
                samples,
                window_seconds=60,
                min_samples=20,
                min_coverage_ratio=0.5,
            )
        except (TypeError, ValueError, OverflowError):
            classification = {
                "context": "unknown",
                "status": "insufficient_data",
                "confidence": "none",
                "samples": 0,
                "coverage_ratio": 0.0,
                "max_gap_seconds": 0.0,
            }

        tracker = getattr(self, "stage3_context_tracker", None)
        if tracker is None:
            tracker = LoadContextTracker()
            self.stage3_context_tracker = tracker

        tracked = tracker.update(classification, now=now)
        observation = dict(classification)
        observation["context"] = tracked["context"]
        observation["confidence"] = tracked["confidence"]
        observation["tracker_status"] = tracked["status"]
        observation["candidate_context"] = tracked["candidate_context"]
        observation["candidate_count"] = tracked["candidate_count"]
        self.current_load_context = observation
        return observation

    def save_history_if_due(self, now=None):

        if now is None:
            now = time.monotonic()

        if (
            now - self.last_history_update
            < HISTORY_INTERVAL / 1000
        ):
            return

        disk = getattr(self, "disk", None)
        if disk is None:
            self.add_event(
                "history_disk_unavailable",
                "Системный диск не прочитан; история CPU/RAM и процессов будет сохранена без дисковых показателей.",
            )

        info = {
            "cpu_usage_percent": self.raw_cpu,
            "ram_used_percent": self.raw_ram,
            "ram_available_gb": self.available_ram,
            "disk_used_percent": (
                getattr(disk, "percent", None) if disk is not None else None
            ),
            "disk_free_gb": (
                disk.free / (1024 ** 3)
                if disk is not None and getattr(disk, "free", None) is not None
                else None
            ),
        }

        processes = None

        process_age = now - self.last_process_update

        if (
            self.last_process_update > 0
            and process_age <= PROCESS_DATA_MAX_AGE
        ):
            processes = self.process_snapshot

        # Stage 3 tracking still updates on every system-history pass, but its
        # own persisted series is sampled less often. This keeps the 14-day
        # baseline window bounded without reducing live classification cadence.
        try:
            observation = self.build_load_context_observation(now=now)
            last_stage3_update = getattr(
                self, "last_stage3_history_update", None
            )
            if (
                last_stage3_update is None
                or now - last_stage3_update >= STAGE3_HISTORY_INTERVAL
            ):
                load_context = observation
                self.last_stage3_history_update = now
            else:
                load_context = None
        except Exception as error:
            load_context = None
            if hasattr(self, "events") and hasattr(self, "event_times"):
                self.add_event(
                    "stage3_context_error",
                    f"Не удалось определить контекст нагрузки: {error}",
                )

        try:
            save_result = history.record_and_compare(
                info,
                processes,
                load_context=load_context,
            )
            if (
                load_context is not None
                and isinstance(save_result, dict)
                and not save_result.get("load_context_saved", 0)
            ):
                detail = save_result.get("load_context_error") or "причина не определена"
                self.add_event(
                    "stage3_history_save_error",
                    f"Индивидуальная история не сохранена: {detail}",
                )

            self.last_history_update = now

        except Exception as error:
            # Avoid retrying SQLite writes on every metrics tick after a persistent error.
            self.last_history_update = now
            self.add_event(
                "history_save_error",
                f"Не удалось сохранить историю: {error}",
            )

    # =====================================
    # СОБЫТИЯ
    # =====================================

    def add_event(self, key, message):

        now = time.monotonic()

        if (
            now - self.event_times.get(key, 0)
            < ALERT_COOLDOWN
        ):
            return

        self.event_times[key] = now

        self.events.append(
            f"[{datetime.now().strftime('%H:%M:%S')}] {message}"
        )

        self.events = self.events[-5:]

    def analyze_events(self, now=None):

        if now is None:
            now = time.monotonic()

        if (
            self.cpu_high_since is not None
            and now - self.cpu_high_since >= CPU_SUSTAINED_SECONDS
        ):
            self.add_event(
                "high_cpu",
                f"Длительная высокая загрузка CPU: "
                f"{self.raw_cpu:.1f}%",
            )

        if (
            getattr(self, "ram_pressure_streak", 0) >= 8
            and (
                self.raw_ram >= self.limits["ram"]
                or self.available_ram <= 1.5
            )
        ):
            self.add_event(
                "high_ram",
                f"Продолжительное давление на RAM: "
                f"{self.raw_ram:.1f}%, доступно "
                f"{self.available_ram:.2f} ГБ",
            )

        if self.previous_ram is not None:

            change = self.raw_ram - self.previous_ram

            if change >= 5:
                self.add_event(
                    "ram_spike",
                    f"Резкий рост RAM: +{change:.1f} п.п.",
                )

        self.previous_ram = self.raw_ram

    # =====================================
    # ИНТЕЛЛЕКТУАЛЬНАЯ ДИАГНОСТИКА
    # =====================================

    def get_fresh_process_data(self, now=None):

        if now is None:
            now = time.monotonic()

        age = now - self.last_process_update

        if (
            self.last_process_update <= 0
            or age > PROCESS_DATA_MAX_AGE
        ):
            return [], []

        return self.by_cpu, self.by_ram

    def has_sufficient_diagnostic_history(self):
        """
        Проверяет, накоплено ли достаточно наблюдений для вывода
        об отсутствии проблем, включая анализ тенденций.
        """
        samples = getattr(
            getattr(self, "trend_analyzer", None),
            "samples",
            (),
        )

        try:
            if len(samples) < DIAGNOSTIC_WARMUP_SAMPLES:
                return False
            duration = (
                float(samples[-1]["time"])
                - float(samples[0]["time"])
            )
        except (KeyError, TypeError, ValueError, IndexError):
            return False

        return duration >= DIAGNOSTIC_WARMUP_SECONDS

    def collect_diagnostic_signals(self, now=None):

        if now is None:
            now = time.monotonic()

        by_cpu, by_ram = self.get_fresh_process_data(now)

        disk = getattr(self, "disk", None)
        disk_free_gb = (
            disk.free / (1024 ** 3)
            if disk is not None and getattr(disk, "free", None) is not None
            else None
        )

        base_diagnoses = analyze_system(
            cpu=self.raw_cpu,
            ram=self.raw_ram,
            available_ram=self.available_ram,
            cpu_high_streak=self.cpu_high_streak,
            by_cpu=by_cpu,
            by_ram=by_ram,
            cpu_limit=self.limits["cpu"],
            ram_limit=self.limits["ram"],
            ram_pressure_streak=getattr(
                self,
                "ram_pressure_streak",
                0,
            ),
            disk_used_percent=(
                getattr(disk, "percent", None) if disk is not None else None
            ),
            disk_free_gb=disk_free_gb,
            disk_limit=self.limits.get("disk", 90),
        )

        # Не объявляем систему здоровой по одному корректному
        # измерению: для такого вывода нужна минимальная история.
        if not self.has_sufficient_diagnostic_history():
            base_diagnoses = [
                item for item in base_diagnoses
                if item.get("level") != "normal"
            ]

        return (
            base_diagnoses
            + self.trend_diagnoses
            + self.correlation_diagnoses
        )

    def run_diagnostics(self, now=None):

        signals = self.collect_diagnostic_signals(now)

        self.diagnoses = self.diagnostic_engine.analyze(
            signals
        )

        if any(
            item.get("issue_id") == "insufficient_system_metrics"
            for item in self.diagnoses
        ):
            self.diagnostic_status = "insufficient_data"
        elif any(
            item.get("level") in ("warning", "critical")
            for item in self.diagnoses
        ):
            self.diagnostic_status = "problems"
        elif any(
            item.get("level") == "normal"
            for item in self.diagnoses
        ):
            self.diagnostic_status = "healthy"
        else:
            self.diagnostic_status = "collecting"

    # =====================================
    # ОТОБРАЖЕНИЕ ДИАГНОСТИКИ
    # =====================================

    @staticmethod
    def format_diagnostic_value(value):

        if isinstance(value, (list, tuple)):
            return "; ".join(
                str(item) for item in value
            )

        if isinstance(value, dict):
            return "; ".join(
                f"{key}: {item}"
                for key, item in value.items()
            )

        return str(value) if value else ""

    def build_stage4_recommendation_result(self):
        """Build recommendations from current Stage 1 and fresh Stage 2/3 data."""
        return build_recommendations(
            diagnoses=getattr(self, "diagnoses", []),
            process_snapshot=getattr(self, "process_snapshot", {}),
            device_profile=getattr(self, "device_profile", {}),
            load_context=getattr(self, "current_load_context", {}),
            historical_insights=getattr(self, "stage2_analytics_data", None),
            personal_context=getattr(self, "stage3_analytics_data", None),
            diagnostic_status=getattr(self, "diagnostic_status", "collecting"),
            now_monotonic=time.monotonic(),
            process_max_age_seconds=PROCESS_DATA_MAX_AGE,
            max_items=5,
        )

    def render_stage4_recommendations(self):
        """Format the latest Stage 4 result without changing diagnostic facts."""
        result = self.build_stage4_recommendation_result()
        self.stage4_recommendation_result = result
        return format_recommendations(result)

    def save_stage4_feedback(
        self,
        feedback_id,
        recommendation_id,
        issue_id,
        field,
        choice,
    ):
        """Save one explicit user choice; never feed it into live diagnosis."""
        if field not in ("helpfulness", "outcome"):
            return

        store = getattr(self, "stage4_feedback_store", None)
        if store is None:
            self._stage4_feedback_status[feedback_id] = "error"
        else:
            values = {field: choice}
            try:
                store.record_feedback(
                    recommendation_id=recommendation_id,
                    issue_id=issue_id,
                    feedback_id=feedback_id,
                    **values,
                )
            except (OSError, sqlite3.Error, ValueError):
                self._stage4_feedback_status[feedback_id] = "error"
            else:
                self._stage4_feedback_values.setdefault(
                    feedback_id, {}
                )[field] = choice
                self._stage4_feedback_status[feedback_id] = "saved"
                self._stage4_feedback_storage_ready = True
                try:
                    self.stage4_feedback_summary = (
                        store.get_feedback_summary()
                    )
                except (OSError, sqlite3.Error):
                    # The rating is saved even if the optional summary refresh fails.
                    pass

        self._stage4_feedback_signature = None
        self.render_stage4_feedback_controls(
            getattr(self, "stage4_recommendation_result", None)
        )

    def render_stage4_feedback_controls(self, result):
        """Render optional local ratings for the recommendations currently shown."""
        frame = getattr(self, "stage4_feedback_frame", None)
        if frame is None:
            return

        items = []
        if isinstance(result, dict) and result.get("status") == "available":
            raw_items = result.get("items", [])
            if isinstance(raw_items, (list, tuple)):
                for item in raw_items:
                    if not isinstance(item, dict):
                        continue
                    recommendation_id = item.get("recommendation_id")
                    issue_id = item.get("issue_id")
                    title = item.get("title")
                    if not all(
                        isinstance(value, str) and value.strip()
                        for value in (recommendation_id, issue_id, title)
                    ):
                        continue
                    items.append((
                        (recommendation_id, title),
                        recommendation_id,
                        issue_id,
                        title,
                    ))

        active_keys = {item[0] for item in items}
        for old_key in list(self._stage4_feedback_tokens):
            if old_key not in active_keys:
                feedback_id = self._stage4_feedback_tokens.pop(old_key)
                self._stage4_feedback_values.pop(feedback_id, None)
                self._stage4_feedback_status.pop(feedback_id, None)

        rendered_items = []
        for key, recommendation_id, issue_id, title in items:
            feedback_id = self._stage4_feedback_tokens.get(key)
            if feedback_id is None:
                feedback_id = str(uuid.uuid4())
                self._stage4_feedback_tokens[key] = feedback_id
            values = self._stage4_feedback_values.get(feedback_id, {})
            rendered_items.append((
                key,
                feedback_id,
                recommendation_id,
                issue_id,
                title,
                values.get("helpfulness"),
                values.get("outcome"),
                self._stage4_feedback_status.get(feedback_id),
            ))

        signature = (
            self._stage4_feedback_storage_ready,
            tuple(rendered_items),
        )
        if signature == self._stage4_feedback_signature:
            return

        for child in frame.winfo_children():
            child.destroy()

        if not rendered_items:
            message = (
                "Оценка появится вместе с рекомендациями."
                if result and result.get("status") != "available"
                else "Оценка необязательна. Она помогает улучшать качество советов."
            )
            tk.Label(
                frame,
                text=message,
                font=("Segoe UI", 8),
                fg="#94a3b8",
                bg="#222938",
                justify="left",
                anchor="w",
                wraplength=self._current_wraplength(),
            ).pack(fill="x", pady=(2, 4))
            tk.Label(
                frame,
                text=format_feedback_summary(
                    getattr(self, "stage4_feedback_summary", None)
                ),
                font=("Segoe UI", 7),
                fg="#8290a5",
                bg="#222938",
                justify="left",
                anchor="w",
                wraplength=self._current_wraplength(),
            ).pack(fill="x", pady=(2, 2))
            self._stage4_feedback_signature = signature
            return

        tk.Label(
            frame,
            text=(
                "Оценка необязательна. Выберите, был ли совет полезен, "
                "и при желании отметьте результат после проверки."
            ),
            font=("Segoe UI", 8),
            fg="#94a3b8",
            bg="#222938",
            justify="left",
            anchor="w",
            wraplength=self._current_wraplength(),
        ).pack(fill="x", pady=(2, 6))

        helpfulness_options = (
            ("helpful", "Полезно"),
            ("not_helpful", "Не помогло"),
            ("unsure", "Не уверен"),
        )
        outcome_options = (
            ("improved", "Лучше"),
            ("unchanged", "Без изменений"),
            ("worsened", "Хуже"),
            ("not_checked", "Не проверял"),
        )

        for (
            key,
            feedback_id,
            recommendation_id,
            issue_id,
            title,
            selected_helpfulness,
            selected_outcome,
            status,
        ) in rendered_items:
            card = tk.Frame(
                frame,
                bg="#1c2330",
                padx=8,
                pady=6,
            )
            card.pack(fill="x", pady=3)

            tk.Label(
                card,
                text=f"Оценка совета: {title[:110]}",
                font=("Segoe UI", 8, "bold"),
                fg="#cbd5e1",
                bg="#1c2330",
                justify="left",
                anchor="w",
                wraplength=self._current_wraplength(),
            ).pack(fill="x", pady=(0, 3))

            helpful_row = tk.Frame(card, bg="#1c2330")
            helpful_row.pack(fill="x", pady=1)
            tk.Label(
                helpful_row,
                text="Полезность:",
                font=("Segoe UI", 8),
                fg="#94a3b8",
                bg="#1c2330",
            ).pack(side="left", padx=(0, 6))

            for value, label in helpfulness_options:
                selected = value == selected_helpfulness
                tk.Button(
                    helpful_row,
                    text=label,
                    command=lambda token=feedback_id, rec=recommendation_id,
                    issue=issue_id, answer=value: self.save_stage4_feedback(
                        token, rec, issue, "helpfulness", answer
                    ),
                    font=("Segoe UI", 8),
                    relief="flat",
                    borderwidth=0,
                    padx=8,
                    pady=3,
                    bg="#315b4a" if selected else "#303b4f",
                    fg="#f8fafc",
                    activebackground="#46566f",
                    activeforeground="#ffffff",
                    cursor="hand2",
                ).pack(side="left", padx=2)

            outcome_row = tk.Frame(card, bg="#1c2330")
            outcome_row.pack(fill="x", pady=1)
            tk.Label(
                outcome_row,
                text="Результат:",
                font=("Segoe UI", 8),
                fg="#94a3b8",
                bg="#1c2330",
            ).pack(side="left", padx=(0, 6))

            for value, label in outcome_options:
                selected = value == selected_outcome
                tk.Button(
                    outcome_row,
                    text=label,
                    command=lambda token=feedback_id, rec=recommendation_id,
                    issue=issue_id, answer=value: self.save_stage4_feedback(
                        token, rec, issue, "outcome", answer
                    ),
                    font=("Segoe UI", 8),
                    relief="flat",
                    borderwidth=0,
                    padx=8,
                    pady=3,
                    bg="#315b4a" if selected else "#303b4f",
                    fg="#f8fafc",
                    activebackground="#46566f",
                    activeforeground="#ffffff",
                    cursor="hand2",
                ).pack(side="left", padx=2)

            if status == "saved":
                status_text = "Оценка сохранена на этом устройстве."
            elif status == "error":
                status_text = (
                    "Не удалось сохранить оценку. Мониторинг продолжается; "
                    "попробуйте ещё раз позже."
                )
            else:
                status_text = "Ответы можно изменить в любое время."
            tk.Label(
                card,
                text=status_text,
                font=("Segoe UI", 7),
                fg="#86bfa7" if status == "saved" else "#8290a5",
                bg="#1c2330",
                justify="left",
                anchor="w",
            ).pack(fill="x", pady=(3, 0))

        tk.Label(
            frame,
            text=(
                "Ответы хранятся локально и пока не меняют диагнозы, "
                "уверенность или порядок рекомендаций. Отметка результата "
                "сама по себе не доказывает, что изменение вызвано советом."
            ),
            font=("Segoe UI", 7),
            fg="#8290a5",
            bg="#222938",
            justify="left",
            anchor="w",
            wraplength=self._current_wraplength(),
        ).pack(fill="x", pady=(4, 2))

        tk.Label(
            frame,
            text=format_feedback_summary(
                getattr(self, "stage4_feedback_summary", None)
            ),
            font=("Segoe UI", 7),
            fg="#8290a5",
            bg="#222938",
            justify="left",
            anchor="w",
            wraplength=self._current_wraplength(),
        ).pack(fill="x", pady=(2, 2))

        self._stage4_feedback_signature = signature

    def render_diagnostics(self):

        if not self.diagnoses:
            status = getattr(self, "diagnostic_status", "collecting")
            if status == "insufficient_data":
                return (
                    "Недостаточно корректных данных для диагностики. "
                    "Проверяется получение системных показателей..."
                )
            if status == "healthy":
                return "Серьёзных отклонений не обнаружено."
            return "Сбор данных для диагностики: требуется больше наблюдений..."

        output = []

        priority_names = {
            1: "Высокий",
            2: "Средний",
            3: "Низкий",
        }

        confidence_names = {
            "low": "Низкая",
            "medium": "Средняя",
            "high": "Высокая",
        }

        for diagnosis in self.diagnoses:

            level = diagnosis.get("level", "info")
            presentation = adapt_explanation(
                diagnosis,
                self.explanation_style,
            )
            guidance = build_recommendation_guidance(
                diagnosis,
                getattr(self, "device_profile", {}),
            )

            if level == "critical":
                symbol = "‼"
            elif level == "warning":
                symbol = "⚠"
            else:
                symbol = "✓"

            title = diagnosis.get("title", "Диагностический сигнал")
            prefix = presentation.get("style_prefix", "")
            output.append(f"{symbol} {prefix} {title}".strip())

            output.append(
                f"{presentation['priority_label']}: "
                f"{priority_names.get(diagnosis.get('priority'), 'Средний')} "
                f"| {presentation['certainty_label']}: "
                f"{confidence_names.get(diagnosis.get('confidence'), 'Средняя')}"
            )

            confidence_reason = self.format_diagnostic_value(
                diagnosis.get("confidence_reason")
                or diagnosis.get("confidence_reasons")
            )
            if confidence_reason:
                output.append(
                    f"{presentation['confidence_reason_label']}: "
                    f"{confidence_reason}"
                )

            sources = diagnosis.get("sources", [])
            if sources:
                output.append(
                    f"{presentation['sources_label']}: "
                    + ", ".join(map(str, sources))
                )

            explanation = self.format_diagnostic_value(
                diagnosis.get("explanation")
            )
            if explanation:
                output.append("")
                output.append(f"{presentation['title_label']}: {explanation}")

            output.append("")
            output.append(
                f"{presentation['context_label']}: {guidance['context']}"
            )

            evidence = self.format_diagnostic_value(
                diagnosis.get("evidence")
            )
            if evidence:
                output.append("")
                output.append(f"{presentation['evidence_label']}: {evidence}")

            possible_cause = self.format_diagnostic_value(
                diagnosis.get("possible_cause")
            )
            if possible_cause:
                output.append("")
                output.append(
                    f"{presentation['possible_cause_label']}: {possible_cause}"
                )

            actions = diagnosis.get("actions", [])
            if actions:
                output.append("")
                output.append(f"{presentation['action_label']}:")
                for action in actions:
                    output.append(f"  • {action}")

            output.append("")
            output.append(
                f"{presentation['expected_label']}: "
                f"{guidance['expected_result']}"
            )
            output.append(
                f"{presentation['verify_label']}: "
                f"{guidance['verification']}"
            )
            output.append("")
            output.append("-" * 45)
            output.append("")

        return "\n".join(output[:-2])

    def update_diagnostic_status_display(self):
        """Show the current diagnostic state without changing its severity."""
        label = getattr(self, "diagnostic_status_label", None)
        if label is None:
            return

        diagnoses = getattr(self, "diagnoses", [])
        if any(item.get("level") == "critical" for item in diagnoses):
            text = "КРИТИЧЕСКОЕ ОТКЛОНЕНИЕ"
            foreground, background = "#ffb3bd", "#512b35"
        elif any(item.get("level") == "warning" for item in diagnoses):
            text = "ЕСТЬ ПРЕДУПРЕЖДЕНИЯ"
            foreground, background = "#ffd28a", "#4a3b25"
        elif getattr(self, "diagnostic_status", "collecting") == "healthy":
            text = "СЕРЬЁЗНЫХ ОТКЛОНЕНИЙ НЕ ОБНАРУЖЕНО"
            foreground, background = "#9be0b8", "#234334"
        elif getattr(self, "diagnostic_status", "collecting") == "insufficient_data":
            text = "НАКАПЛИВАЕМ ДАННЫЕ"
            foreground, background = "#a9d1ff", "#2b3c50"
        else:
            text = "ПРОВЕРКА СИСТЕМЫ"
            foreground, background = "#a9d1ff", "#2b3c50"

        label.config(
            text=text,
            fg=foreground,
            bg=background,
        )

    # =====================================
    # АНИМАЦИЯ
    # =====================================

    def animate_value(self, current, target):

        difference = target - current

        if abs(difference) < 0.05:
            return target

        return current + difference * ANIMATION_SPEED

    # =====================================
    # ОБНОВЛЕНИЕ ИНТЕРФЕЙСА
    # =====================================

    def update_interface(self):

        if not self.running:
            return

        self._schedule_monitoring_callback(UI_INTERVAL, self.update_interface)
        self.display_cpu = self.animate_value(
            self.display_cpu,
            self.cpu,
        )

        self.display_ram = self.animate_value(
            self.display_ram,
            self.ram,
        )

        self.cpu_label[0].config(
            text=f"CPU: {self.display_cpu:.1f}%"
        )

        self.cpu_label[1]["value"] = self.display_cpu

        self.ram_label[0].config(
            text=f"RAM: {self.display_ram:.1f}%"
        )

        self.ram_label[1]["value"] = self.display_ram

        if self.disk is None:
            disk_text = (
                f"Системный диск {self.system_drive}: "
                "данные временно недоступны"
            )
        else:
            disk_text = (
                f"Свободно на диске {self.system_drive}: "
                f"{self.disk.free / (1024 ** 3):.2f} ГиБ\n"
                f"Занято на диске: {self.disk.percent:.1f}%"
            )

        self.disk_label.config(
            text=f"Свободная RAM: {self.available_ram:.2f} ГиБ\n{disk_text}"
        )

        self.refresh_historical_analytics()
        self.poll_stage2_analytics_result()
        self.refresh_stage2_analytics()
        self.poll_stage3_analytics_result()
        self.refresh_stage3_analytics()

        process_display_time = time.monotonic()
        ram_text = format_process_snapshot(
            self.by_ram,
            "memory_mb",
            "МБ",
            self.last_process_update,
            process_display_time,
            PROCESS_DATA_MAX_AGE,
        )

        cpu_text = format_process_snapshot(
            self.by_cpu,
            "cpu_percent",
            "%",
            self.last_process_update,
            process_display_time,
            PROCESS_DATA_MAX_AGE,
        )

        self.ram_processes.config(
            text=ram_text or "Нет данных"
        )

        self.cpu_processes.config(
            text=cpu_text or "Нет данных"
        )

        self.update_diagnostic_status_display()
        self.diagnosis_label.config(
            text=self.render_diagnostics()
        )

        self.stage4_recommendation_label.config(
            text=self.render_stage4_recommendations()
        )
        self.render_stage4_feedback_controls(
            self.stage4_recommendation_result
        )

        self.events_label.config(
            text="\n".join(self.events)
            if self.events
            else "Пока событий нет."
        )

        elapsed = int(
            time.monotonic() - self.start_time
        )

        uptime = (
            f"{elapsed // 3600:02}:"
            f"{(elapsed % 3600) // 60:02}:"
            f"{elapsed % 60:02}"
        )

        self.uptime_label.config(
            text=f"Время работы: {uptime}"
        )

    # =====================================
    # УПРАВЛЕНИЕ МОНИТОРИНГОМ
    # =====================================

    def _schedule_monitoring_callback(self, interval, callback):
        """Schedule one loop callback tied to the current monitoring session."""
        generation = getattr(self, "_monitoring_generation", 0)
        jobs = getattr(self, "_monitoring_after_jobs", {})
        key = callback.__name__

        def run_if_current():
            jobs.pop(key, None)
            if (
                not getattr(self, "running", False)
                or generation != getattr(self, "_monitoring_generation", 0)
            ):
                return
            callback()

        job_id = self.root.after(interval, run_if_current)
        jobs[key] = job_id

    def stop_monitoring(self):
        """Stop data collection while keeping the current window visible."""
        if not self.running:
            return

        self.running = False
        self._monitoring_generation = getattr(self, "_monitoring_generation", 0) + 1

        # Cancel scheduled monitoring loops so a quick resume cannot duplicate them.
        for job_id in getattr(self, "_monitoring_after_jobs", {}).values():
            try:
                self.root.after_cancel(job_id)
            except tk.TclError:
                pass
        self._monitoring_after_jobs = {}

        pending_jobs = (
            getattr(self, "_scroll_region_job", None),
            getattr(self, "_scroll_update_job", None),
            getattr(self, "_scrollbar_update_job", None),
        )
        for pending_job in pending_jobs:
            if pending_job is not None:
                try:
                    self.root.after_cancel(pending_job)
                except tk.TclError:
                    pass

        self._scroll_region_job = None
        self._scroll_update_job = None
        self._scrollbar_update_job = None
        self._pending_scroll_offset = None
        self._scrollbar_dragging = False
        self._pending_scroll_delta = 0.0
        self._wheel_delta_remainder = 0.0

        self.process_monitor.reset()
        self.diagnostic_engine.reset()

        # Keep the last measurements and event history visible.
        stop_button = getattr(self, "stop_monitoring_button", None)
        resume_button = getattr(self, "resume_monitoring_button", None)
        if stop_button is not None:
            stop_button.pack_forget()
        if resume_button is not None:
            resume_button.pack(side="right")
        status_label = getattr(self, "monitor_status_label", None)
        if status_label is not None:
            status_label.config(
                text="Мониторинг приостановлен",
                fg="#e0b45c",
            )

    def resume_monitoring(self):
        """Resume data collection and restore the stop button."""
        if self.running:
            return

        self.running = True
        self._monitoring_generation = getattr(self, "_monitoring_generation", 0) + 1

        # Reset sampling continuity: the pause must not count as monitored time.
        now = time.monotonic()
        self.last_metrics_update = now
        self.last_process_update = now
        self.last_disk_update = now
        self.cpu_high_since = None
        self.cpu_high_streak = 0
        self.ram_pressure_since = None
        self.ram_pressure_streak = 0
        if hasattr(self, "trend_analyzer"):
            self.trend_analyzer.reset()
        if hasattr(self, "correlation_analyzer"):
            self.correlation_analyzer.reset()

        resume_button = getattr(self, "resume_monitoring_button", None)
        stop_button = getattr(self, "stop_monitoring_button", None)
        if resume_button is not None:
            resume_button.pack_forget()
        if stop_button is not None:
            stop_button.pack(side="right")
            stop_button.config(
                text="Остановить мониторинг",
                state="normal",
            )

        status_label = getattr(self, "monitor_status_label", None)
        if status_label is not None:
            status_label.config(
                text="Мониторинг активен",
                fg="#55c58a",
            )

        # Restart each periodic loop exactly once.
        self.update_metrics()
        self.update_processes()
        self.update_disk()
        self.update_interface()

    def close(self):
        """Stop monitoring, cancel UI callbacks, then close the window."""
        if getattr(self, "running", False):
            self.stop_monitoring()

        self._window_alive = False
        pending_jobs = (
            getattr(self, "_scroll_region_job", None),
            getattr(self, "_scroll_update_job", None),
            getattr(self, "_scrollbar_update_job", None),
        )
        for pending_job in pending_jobs:
            if pending_job is not None:
                try:
                    self.root.after_cancel(pending_job)
                except (tk.TclError, AttributeError):
                    pass

        self._scroll_region_job = None
        self._scroll_update_job = None
        self._scrollbar_update_job = None
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def run_live_monitor(profile):

    monitor = LiveMonitor(profile)
    monitor.run()
