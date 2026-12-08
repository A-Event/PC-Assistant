
import tkinter as tk
from tkinter import ttk

from pc_assistant.user_profiles import PROFILES
from pc_assistant.live_monitor import run_live_monitor
from pc_assistant.stage4.scenario_lab import open_stage4_scenario_lab


# =====================================
# НАСТРОЙКИ ОКНА
# =====================================

BG = "#171b24"
CARD_BG = "#222938"
CARD_HOVER = "#2d384b"

TEXT = "#ffffff"
SECONDARY = "#aab6c8"
ACCENT = "#58a6ff"


class ProfileSelector:

    def __init__(self):

        self.root = tk.Tk()

        self.root.title("PC Assistant")
        self.root.geometry("760x650")
        self.root.minsize(650, 600)

        self.root.configure(bg=BG)

        self.create_interface()

    # =================================
    # ИНТЕРФЕЙС
    # =================================

    def create_interface(self):

        # Заголовок

        header = tk.Frame(
            self.root,
            bg=BG
        )

        header.pack(
            fill="x",
            pady=(35, 5)
        )

        tk.Label(
            header,
            text="PC ASSISTANT",
            font=("Segoe UI", 27, "bold"),
            fg=TEXT,
            bg=BG
        ).pack()

        tk.Label(
            header,
            text="Ваш персональный помощник по диагностике ПК",
            font=("Segoe UI", 11),
            fg=SECONDARY,
            bg=BG
        ).pack(pady=(7, 0))

        # Выбор профиля

        tk.Label(
            self.root,
            text="Выберите профиль",
            font=("Segoe UI", 17, "bold"),
            fg=TEXT,
            bg=BG
        ).pack(pady=(30, 18))

        profiles_frame = tk.Frame(
            self.root,
            bg=BG
        )

        profiles_frame.pack(
            fill="both",
            expand=True,
            padx=45
        )

        # Карточки профилей

        cards = [
            {
                "key": "1",
                "icon": "🎮",
                "title": "Геймер",
                "description": (
                    "Игровая производительность\n"
                    "и фоновые процессы"
                )
            },
            {
                "key": "2",
                "icon": "💻",
                "title": "Обычный пользователь",
                "description": (
                    "Состояние компьютера\n"
                    "и простые рекомендации"
                )
            },
            {
                "key": "3",
                "icon": "⚙",
                "title": "Продвинутый пользователь",
                "description": (
                    "Подробная техническая\n"
                    "диагностика системы"
                )
            }
        ]

        for card in cards:

            profile = PROFILES[card["key"]]

            self.create_profile_card(
                profiles_frame,
                card,
                profile
            )

        # Нижняя часть

        footer = tk.Frame(
            self.root,
            bg=BG
        )

        footer.pack(
            fill="x",
            pady=(10, 20)
        )

        tk.Button(
            footer,
            text="Лаборатория рекомендаций (проверка этапа 4)",
            command=lambda: open_stage4_scenario_lab(self.root),
            font=("Segoe UI", 9, "bold"),
            bg="#26384e",
            fg=TEXT,
            activebackground="#34516f",
            activeforeground=TEXT,
            relief="flat",
            padx=14,
            pady=8,
            cursor="hand2"
        ).pack(pady=(0, 10))

        tk.Label(
            footer,
            text="T.H.I.N.K. — True • Helpful • Informative • Neutral • Kind",
            font=("Segoe UI", 9),
            fg="#75839a",
            bg=BG
        ).pack()

        tk.Label(
            footer,
            text="PC Assistant",
            font=("Segoe UI", 9),
            fg="#536176",
            bg=BG
        ).pack(pady=(5, 0))

    # =================================
    # КАРТОЧКА ПРОФИЛЯ
    # =================================

    def create_profile_card(
        self,
        parent,
        card,
        profile
    ):

        frame = tk.Frame(
            parent,
            bg=CARD_BG,
            padx=15,
            pady=10
        )

        frame.pack(
            fill="x",
            pady=6
        )

        content = tk.Frame(
            frame,
            bg=CARD_BG
        )

        content.pack(
            fill="x"
        )

        # Иконка

        tk.Label(
            content,
            text=card["icon"],
            font=("Segoe UI Emoji", 23),
            fg=TEXT,
            bg=CARD_BG,
            width=3
        ).pack(side="left", padx=(0, 12))

        # Название и описание

        text_frame = tk.Frame(
            content,
            bg=CARD_BG
        )

        text_frame.pack(
            side="left",
            fill="both",
            expand=True
        )

        tk.Label(
            text_frame,
            text=card["title"],
            font=("Segoe UI", 12, "bold"),
            fg=TEXT,
            bg=CARD_BG,
            anchor="w"
        ).pack(anchor="w")

        tk.Label(
            text_frame,
            text=card["description"],
            font=("Segoe UI", 9),
            fg=SECONDARY,
            bg=CARD_BG,
            justify="left",
            anchor="w"
        ).pack(anchor="w", pady=(3, 0))

        # Кнопка выбора

        button = tk.Button(
            content,
            text="Выбрать",
            command=lambda: self.select_profile(profile),
            font=("Segoe UI", 10, "bold"),
            bg="#315b87",
            fg=TEXT,
            activebackground="#4079b5",
            activeforeground=TEXT,
            relief="flat",
            padx=16,
            pady=8,
            cursor="hand2"
        )

        button.pack(side="right", padx=(10, 0))

    # =================================
    # ЗАПУСК ПРОФИЛЯ
    # =================================

    def select_profile(self, profile):

        self.root.destroy()

        run_live_monitor(profile)

    # =================================
    # ЗАПУСК ПРИЛОЖЕНИЯ
    # =================================

    def run(self):

        self.root.mainloop()


if __name__ == "__main__":

    app = ProfileSelector()
    app.run()
