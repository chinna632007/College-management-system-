"""College Management System desktop application built with CustomTkinter."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from tkinter import messagebox

import customtkinter as ctk

from db import check_connection

MODULES = (
    {
        "key": "timetable",
        "title": "Time Table Generator",
        "category": "SCHEDULING",
        "description": (
            "Organize weekly class timetables, faculty allocations, and room "
            "slots into conflict-free academic schedules."
        ),
        "highlights": ("Weekly Grids", "Faculty Slots", "Room Sync"),
        "cta": "Open Generator",
        "accent": "#4F46E5",
        "tint": "#E8ECFA",
        "icon": "▦",
    },
    {
        "key": "question_paper",
        "title": "Exam Paper Generator",
        "category": "EXAMINATIONS",
        "description": (
            "Design structured exam papers with balanced difficulty, section "
            "blueprints, and customizable mark distributions."
        ),
        "highlights": ("Blueprints", "Mark Splits", "Paper Sets"),
        "cta": "Open Generator",
        "accent": "#0D9488",
        "tint": "#E2F3F0",
        "icon": "▤",
    },
)

MODULE_BY_KEY = {module["key"]: module for module in MODULES}

COLORS = {
    "background": "#E9EDF4",
    "surface": "#F7F9FC",
    "surface_alt": "#F1F4F9",
    "text": "#1E293B",
    "muted": "#64748B",
    "border": "#D6DFEC",
    "primary": "#4F46E5",
    "primary_hover": "#4338CA",
    "success": "#059669",
    "warning": "#D97706",
}


class ModuleCard(ctk.CTkFrame):
    """Dashboard card for an individual CMS module."""

    def __init__(self, master, module: dict, on_open) -> None:
        super().__init__(
            master,
            fg_color=COLORS["surface"],
            border_color=COLORS["border"],
            border_width=1,
            corner_radius=18,
        )
        self.module = module
        self.on_open = on_open
        self.grid_columnconfigure(0, weight=1)

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=22, pady=(22, 16))
        header.grid_columnconfigure(1, weight=1)

        icon = ctk.CTkLabel(
            header,
            text=module["icon"],
            width=48,
            height=48,
            corner_radius=13,
            fg_color=module["tint"],
            text_color=module["accent"],
            font=ctk.CTkFont(size=25, weight="bold"),
        )
        icon.grid(row=0, column=0, sticky="w")

        category = ctk.CTkLabel(
            header,
            text=module["category"],
            text_color=module["accent"],
            fg_color=module["tint"],
            corner_radius=9,
            padx=10,
            pady=5,
            font=ctk.CTkFont(size=10, weight="bold"),
        )
        category.grid(row=0, column=1, sticky="e", padx=(8, 0))

        ctk.CTkLabel(
            self,
            text=module["title"],
            text_color=COLORS["text"],
            font=ctk.CTkFont(size=20, weight="bold"),
            anchor="w",
        ).grid(row=1, column=0, sticky="ew", padx=22)

        ctk.CTkLabel(
            self,
            text=module["description"],
            text_color="#526075",
            font=ctk.CTkFont(size=13),
            justify="left",
            anchor="w",
            wraplength=390,
        ).grid(row=2, column=0, sticky="ew", padx=22, pady=(8, 18))

        chips = ctk.CTkFrame(self, fg_color="transparent")
        chips.grid(row=3, column=0, sticky="w", padx=22)
        for index, label in enumerate(module["highlights"]):
            ctk.CTkLabel(
                chips,
                text=label,
                fg_color=COLORS["surface_alt"],
                text_color="#334155",
                corner_radius=7,
                padx=9,
                pady=5,
                font=ctk.CTkFont(size=11, weight="bold"),
            ).grid(row=0, column=index, padx=(0, 7))

        ctk.CTkFrame(self, height=1, fg_color="#E2E8F0").grid(
            row=4, column=0, sticky="ew", padx=22, pady=(20, 14)
        )

        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=5, column=0, sticky="ew", padx=22, pady=(0, 22))
        footer.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            footer,
            text="Module ready",
            text_color=COLORS["muted"],
            font=ctk.CTkFont(size=12),
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkButton(
            footer,
            text=f'{module["cta"]}  →',
            width=145,
            height=38,
            corner_radius=9,
            fg_color=module["accent"],
            hover_color="#4338CA" if module["key"] == "timetable" else "#0F766E",
            command=lambda: self.on_open(module["key"]),
        ).grid(row=0, column=1, sticky="e")


class CMSApp(ctk.CTk):
    """Main CMS window with a responsive module dashboard."""

    def __init__(self, db_checker=check_connection) -> None:
        ctk.set_appearance_mode("light")
        ctk.set_default_color_theme("blue")
        super().__init__()

        self.title("College Management System")
        self.geometry("1060x700")
        self.minsize(560, 540)
        self.configure(fg_color=COLORS["background"])

        self.active_view = "dashboard"
        self.cards: list[ModuleCard] = []
        self._db_checker = db_checker
        self._db_results: queue.Queue[tuple[bool, str]] = queue.Queue()
        self._db_checking = False
        self._resize_job = None
        self._grid_columns = 0
        self._page_indices = {"dashboard": "dashboard"}
        self._build_shell()
        self._build_dashboard()
        self.show_dashboard()
        self.refresh_db_status()

    def _build_shell(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        topbar = ctk.CTkFrame(
            self,
            height=72,
            corner_radius=0,
            fg_color="#F4F6FA",
            border_color=COLORS["border"],
            border_width=0,
        )
        topbar.grid(row=0, column=0, sticky="ew")
        topbar.grid_propagate(False)
        topbar.grid_columnconfigure(1, weight=1)

        brand_icon = ctk.CTkLabel(
            topbar,
            text="C",
            width=40,
            height=40,
            corner_radius=11,
            fg_color=COLORS["primary"],
            text_color="#FFFFFF",
            font=ctk.CTkFont(size=20, weight="bold"),
        )
        brand_icon.grid(row=0, column=0, padx=(30, 12), pady=15)

        brand_text = ctk.CTkFrame(topbar, fg_color="transparent")
        brand_text.grid(row=0, column=1, sticky="w")
        ctk.CTkLabel(
            brand_text,
            text="College Management System",
            text_color=COLORS["text"],
            font=ctk.CTkFont(size=15, weight="bold"),
        ).pack(anchor="w")
        ctk.CTkLabel(
            brand_text,
            text="Academic Operations Suite",
            text_color=COLORS["muted"],
            font=ctk.CTkFont(size=11),
        ).pack(anchor="w")

        self.content = ctk.CTkFrame(self, fg_color="transparent", corner_radius=0)
        self.content.grid(row=1, column=0, sticky="nsew")
        self.content.grid_columnconfigure(0, weight=1)
        self.content.grid_rowconfigure(0, weight=1)

        statusbar = ctk.CTkFrame(
            self,
            height=38,
            corner_radius=0,
            fg_color="#F4F6FA",
            border_color=COLORS["border"],
            border_width=0,
        )
        statusbar.grid(row=2, column=0, sticky="ew")
        statusbar.grid_propagate(False)
        statusbar.grid_columnconfigure(1, weight=1)

        self.db_dot = ctk.CTkLabel(
            statusbar, text="●", text_color="#94A3B8", font=ctk.CTkFont(size=10)
        )
        self.db_dot.grid(row=0, column=0, padx=(30, 8), pady=8)

        self.db_status_label = ctk.CTkLabel(
            statusbar,
            text="PostgreSQL: Checking...",
            text_color=COLORS["muted"],
            font=ctk.CTkFont(size=11),
            anchor="w",
        )
        self.db_status_label.grid(row=0, column=1, sticky="w")

        self.db_retry_btn = ctk.CTkButton(
            statusbar,
            text="Reconnect",
            width=90,
            height=26,
            fg_color="transparent",
            hover_color="#E7EBF3",
            text_color=COLORS["primary"],
            command=self.refresh_db_status,
        )
        self.db_retry_btn.grid(row=0, column=2, padx=(8, 30), pady=5)

    def _build_dashboard(self) -> None:
        self.dashboard = ctk.CTkScrollableFrame(
            self.content,
            fg_color="transparent",
            corner_radius=0,
            scrollbar_button_color="#CBD5E1",
            scrollbar_button_hover_color="#94A3B8",
        )
        self.dashboard.grid(row=0, column=0, sticky="nsew")
        self.dashboard.grid_columnconfigure(0, weight=1)

        body = ctk.CTkFrame(self.dashboard, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=38, pady=(34, 42))
        for column in range(2):
            body.grid_columnconfigure(column, weight=1, uniform="module_cards")

        ctk.CTkLabel(
            body,
            text="ACADEMIC DASHBOARD",
            text_color="#3730A3",
            fg_color="#E2E7F7",
            corner_radius=9,
            padx=11,
            pady=5,
            font=ctk.CTkFont(size=10, weight="bold"),
        ).grid(row=0, column=0, columnspan=2, sticky="w")

        ctk.CTkLabel(
            body,
            text="Choose a workspace to begin",
            text_color=COLORS["text"],
            font=ctk.CTkFont(size=27, weight="bold"),
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(14, 4))

        ctk.CTkLabel(
            body,
            text="Select a module below to open its workspace.",
            text_color="#526075",
            font=ctk.CTkFont(size=13),
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(0, 25))

        ctk.CTkLabel(
            body,
            text="WORKSPACE MODULES",
            text_color=COLORS["muted"],
            font=ctk.CTkFont(size=10, weight="bold"),
        ).grid(row=3, column=0, columnspan=2, sticky="w", pady=(0, 12))

        self.cards_container = ctk.CTkFrame(body, fg_color="transparent")
        self.cards_container.grid(row=4, column=0, columnspan=2, sticky="ew")
        for column in range(2):
            self.cards_container.grid_columnconfigure(column, weight=1, uniform="module_cards")

        for module in MODULES:
            self.cards.append(ModuleCard(self.cards_container, module, self.open_module))

        self.after_idle(self._reflow_cards)
        self.bind("<Configure>", self._on_window_resize)

    def _on_window_resize(self, event) -> None:
        if event.widget is not self:
            return
        if self._resize_job is not None:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(120, self._reflow_cards)

    def _reflow_cards(self) -> None:
        self._resize_job = None
        columns = 1 if self.winfo_width() < 760 else 2
        if columns == self._grid_columns:
            return
        self._grid_columns = columns
        for index, card in enumerate(self.cards):
            card.grid_forget()
            card.grid(
                row=index // columns,
                column=index % columns,
                sticky="nsew",
                padx=(0, 10) if index % columns == 0 and columns == 2 else (10, 0) if columns == 2 else 0,
                pady=(0, 18),
            )
        for column in range(2):
            self.cards_container.grid_columnconfigure(
                column, weight=1 if column < columns else 0
            )

    def _clear_content(self) -> None:
        for child in self.content.winfo_children():
            child.grid_forget()

    def show_dashboard(self) -> None:
        self.active_view = "dashboard"
        self._clear_content()
        self.dashboard.grid(row=0, column=0, sticky="nsew")

    def open_module(self, key: str) -> None:
        if key not in MODULE_BY_KEY:
            raise ValueError(f"Unknown module key: {key}")

        self.active_view = key
        self._clear_content()
        module = MODULE_BY_KEY[key]

        page = ctk.CTkFrame(self.content, fg_color="transparent")
        page.grid(row=0, column=0, sticky="nsew", padx=38, pady=34)
        page.grid_columnconfigure(0, weight=1)

        ctk.CTkButton(
            page,
            text="←  Back to Dashboard",
            width=165,
            height=36,
            fg_color="#F5F7FB",
            hover_color="#E7EBF3",
            text_color=COLORS["text"],
            border_color="#CBD5E1",
            border_width=1,
            command=self.show_dashboard,
        ).grid(row=0, column=0, sticky="w", pady=(0, 22))

        panel = ctk.CTkFrame(
            page,
            fg_color=COLORS["surface"],
            border_color=COLORS["border"],
            border_width=1,
            corner_radius=18,
        )
        panel.grid(row=1, column=0, sticky="ew")
        panel.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            panel,
            text=f'{module["icon"]}   {module["category"]}  •  NOT IMPLEMENTED YET',
            text_color=module["accent"],
            fg_color=module["tint"],
            corner_radius=9,
            padx=12,
            pady=8,
            font=ctk.CTkFont(size=11, weight="bold"),
        ).grid(row=0, column=0, sticky="w", padx=30, pady=(30, 20))

        ctk.CTkLabel(
            panel,
            text=module["title"],
            text_color=COLORS["text"],
            font=ctk.CTkFont(size=25, weight="bold"),
        ).grid(row=1, column=0, sticky="w", padx=30)

        ctk.CTkLabel(
            panel,
            text=module["description"],
            text_color="#526075",
            font=ctk.CTkFont(size=13),
            wraplength=760,
            justify="left",
        ).grid(row=2, column=0, sticky="w", padx=30, pady=(8, 26))

        ctk.CTkButton(
            panel,
            text="Return to Dashboard",
            fg_color=module["accent"],
            hover_color="#4338CA" if key == "timetable" else "#0F766E",
            command=self.show_dashboard,
        ).grid(row=3, column=0, sticky="w", padx=30, pady=(0, 30))

    def refresh_db_status(self) -> None:
        """Check PostgreSQL in a worker thread without freezing the window."""
        if self._db_checking:
            return
        self._db_checking = True
        self.db_dot.configure(text_color="#94A3B8")
        self.db_status_label.configure(text="PostgreSQL: Checking...")
        self.db_retry_btn.configure(state="disabled")

        def worker() -> None:
            try:
                result = self._db_checker()
            except Exception as exc:  # Keep unexpected connector errors out of Tk's thread.
                result = (False, f"Connection check failed: {exc}")
            self._db_results.put(result)

        threading.Thread(target=worker, daemon=True).start()
        self.after(100, self._poll_db_status)

    def _poll_db_status(self) -> None:
        try:
            ok, message = self._db_results.get_nowait()
        except queue.Empty:
            if self.winfo_exists():
                self.after(100, self._poll_db_status)
            return

        self._db_checking = False
        self.db_retry_btn.configure(state="normal")
        self.db_dot.configure(text_color=COLORS["success"] if ok else COLORS["warning"])
        self.db_status_label.configure(
            text=f"PostgreSQL: {message}",
            text_color="#334155" if ok else COLORS["muted"],
        )

    def on_escape(self, _event=None) -> None:
        if self.active_view != "dashboard":
            self.show_dashboard()


def main() -> None:
    app = CMSApp()
    app.bind("<Escape>", app.on_escape)
    app.mainloop()


if __name__ == "__main__":
    main()
