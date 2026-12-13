"""College Management System desktop application using only standard Tkinter."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from tkinter import ttk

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
        "icon": "▤",
    },
)

MODULE_BY_KEY = {module["key"]: module for module in MODULES}

COLORS = {
    "background": "#E9EDF4",
    "surface": "#FFFFFF",
    "surface_alt": "#F1F4F9",
    "text": "#1E293B",
    "muted": "#64748B",
    "border": "#D6DFEC",
    "primary": "#4F46E5",
    "success": "#059669",
    "warning": "#D97706",
}


class ModuleCard(ttk.Frame):
    """A standard-Tkinter dashboard card for a CMS module."""

    def __init__(self, master, module: dict, on_open) -> None:
        super().__init__(master, style="Card.TFrame", padding=20)
        self.module = module
        self.on_open = on_open
        self.columnconfigure(0, weight=1)

        header = ttk.Frame(self, style="Card.TFrame")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 15))
        header.columnconfigure(1, weight=1)

        icon = tk.Label(
            header,
            text=module["icon"],
            width=3,
            height=1,
            bg="#E8ECFA" if module["key"] == "timetable" else "#E2F3F0",
            fg=module["accent"],
            font=("Segoe UI", 21, "bold"),
            padx=7,
            pady=7,
        )
        icon.grid(row=0, column=0, sticky="w")

        category = tk.Label(
            header,
            text=module["category"],
            bg="#E8ECFA" if module["key"] == "timetable" else "#E2F3F0",
            fg=module["accent"],
            font=("Segoe UI", 8, "bold"),
            padx=10,
            pady=6,
        )
        category.grid(row=0, column=1, sticky="e", padx=(8, 0))

        ttk.Label(
            self,
            text=module["title"],
            style="CardTitle.TLabel",
        ).grid(row=1, column=0, sticky="w")

        description = ttk.Label(
            self,
            text=module["description"],
            style="CardDescription.TLabel",
            wraplength=410,
            justify="left",
        )
        description.grid(row=2, column=0, sticky="ew", pady=(8, 16))

        chips = ttk.Frame(self, style="Card.TFrame")
        chips.grid(row=3, column=0, sticky="w")
        for index, label in enumerate(module["highlights"]):
            tk.Label(
                chips,
                text=label,
                bg=COLORS["surface_alt"],
                fg="#334155",
                font=("Segoe UI", 8, "bold"),
                padx=9,
                pady=5,
            ).grid(row=0, column=index, padx=(0, 7))

        ttk.Separator(self, orient="horizontal").grid(
            row=4, column=0, sticky="ew", pady=(18, 13)
        )

        footer = ttk.Frame(self, style="Card.TFrame")
        footer.grid(row=5, column=0, sticky="ew")
        footer.columnconfigure(0, weight=1)

        ttk.Label(
            footer,
            text="Module ready",
            style="Muted.TLabel",
        ).grid(row=0, column=0, sticky="w")

        button_style = (
            "Primary.TButton"
            if module["key"] == "timetable"
            else "Teal.TButton"
        )
        ttk.Button(
            footer,
            text=f'{module["cta"]}  →',
            style=button_style,
            command=lambda: self.on_open(module["key"]),
        ).grid(row=0, column=1, sticky="e")


class CMSApp(tk.Tk):
    """Main CMS window with a responsive standard-Tkinter dashboard."""

    def __init__(self, db_checker=check_connection) -> None:
        super().__init__()
        self.title("College Management System")
        self.geometry("1060x700")
        self.minsize(560, 540)
        self.configure(bg=COLORS["background"])

        self.active_view = "dashboard"
        self.cards: list[ModuleCard] = []
        self._db_checker = db_checker
        self._db_results: queue.Queue[tuple[bool, str]] = queue.Queue()
        self._db_checking = False
        self._resize_job = None
        self._grid_columns = 0

        self._configure_styles()
        self._build_shell()
        self._build_dashboard()
        self.show_dashboard()
        self.refresh_db_status()

    def _configure_styles(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure("TFrame", background=COLORS["background"])
        style.configure(
            "Card.TFrame",
            background=COLORS["surface"],
            relief="solid",
            borderwidth=1,
            bordercolor=COLORS["border"],
        )
        style.configure(
            "TLabel",
            background=COLORS["background"],
            foreground=COLORS["text"],
            font=("Segoe UI", 10),
        )
        style.configure(
            "CardTitle.TLabel",
            background=COLORS["surface"],
            foreground=COLORS["text"],
            font=("Segoe UI", 16, "bold"),
        )
        style.configure(
            "CardDescription.TLabel",
            background=COLORS["surface"],
            foreground="#526075",
            font=("Segoe UI", 10),
        )
        style.configure(
            "Muted.TLabel",
            background=COLORS["surface"],
            foreground=COLORS["muted"],
            font=("Segoe UI", 9),
        )
        style.configure(
            "Eyebrow.TLabel",
            background="#E2E7F7",
            foreground="#3730A3",
            font=("Segoe UI", 8, "bold"),
            padding=(10, 6),
        )
        style.configure(
            "PageTitle.TLabel",
            background=COLORS["background"],
            foreground=COLORS["text"],
            font=("Segoe UI", 22, "bold"),
        )
        style.configure(
            "Primary.TButton",
            background=COLORS["primary"],
            foreground="#FFFFFF",
            borderwidth=0,
            padding=(13, 9),
            font=("Segoe UI", 9, "bold"),
        )
        style.map(
            "Primary.TButton",
            background=[("active", "#4338CA"), ("disabled", "#A5B4FC")],
            foreground=[("disabled", "#FFFFFF")],
        )
        style.configure(
            "Teal.TButton",
            background="#0D9488",
            foreground="#FFFFFF",
            borderwidth=0,
            padding=(13, 9),
            font=("Segoe UI", 9, "bold"),
        )
        style.map("Teal.TButton", background=[("active", "#0F766E")])
        style.configure(
            "Secondary.TButton",
            background="#F5F7FB",
            foreground=COLORS["text"],
            borderwidth=1,
            padding=(12, 8),
            font=("Segoe UI", 9, "bold"),
        )
        style.map("Secondary.TButton", background=[("active", "#E7EBF3")])
        style.configure(
            "Status.TFrame",
            background="#F4F6FA",
        )
        style.configure(
            "Status.TLabel",
            background="#F4F6FA",
            foreground=COLORS["muted"],
            font=("Segoe UI", 9),
        )

    def _build_shell(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        topbar = tk.Frame(self, bg="#F4F6FA", height=72)
        topbar.grid(row=0, column=0, sticky="ew")
        topbar.grid_propagate(False)
        topbar.columnconfigure(1, weight=1)

        brand_icon = tk.Label(
            topbar,
            text="C",
            bg=COLORS["primary"],
            fg="#FFFFFF",
            font=("Segoe UI", 19, "bold"),
            width=2,
            height=1,
            padx=5,
            pady=5,
        )
        brand_icon.grid(row=0, column=0, padx=(30, 12), pady=14)

        brand_text = tk.Frame(topbar, bg="#F4F6FA")
        brand_text.grid(row=0, column=1, sticky="w")
        tk.Label(
            brand_text,
            text="College Management System",
            bg="#F4F6FA",
            fg=COLORS["text"],
            font=("Segoe UI", 11, "bold"),
        ).pack(anchor="w")
        tk.Label(
            brand_text,
            text="Academic Operations Suite",
            bg="#F4F6FA",
            fg=COLORS["muted"],
            font=("Segoe UI", 8),
        ).pack(anchor="w")

        self.content = ttk.Frame(self)
        self.content.grid(row=1, column=0, sticky="nsew")
        self.content.columnconfigure(0, weight=1)
        self.content.rowconfigure(0, weight=1)

        statusbar = ttk.Frame(self, style="Status.TFrame", height=38)
        statusbar.grid(row=2, column=0, sticky="ew")
        statusbar.grid_propagate(False)
        statusbar.columnconfigure(1, weight=1)

        self.db_dot = tk.Label(
            statusbar,
            text="●",
            bg="#F4F6FA",
            fg="#94A3B8",
            font=("Segoe UI", 9),
        )
        self.db_dot.grid(row=0, column=0, padx=(30, 8), pady=8)

        self.db_status_label = ttk.Label(
            statusbar,
            text="PostgreSQL: Checking...",
            style="Status.TLabel",
            anchor="w",
        )
        self.db_status_label.grid(row=0, column=1, sticky="w")

        self.db_retry_btn = ttk.Button(
            statusbar,
            text="Reconnect",
            style="Secondary.TButton",
            command=self.refresh_db_status,
        )
        self.db_retry_btn.grid(row=0, column=2, padx=(8, 30), pady=4)

    def _build_dashboard(self) -> None:
        self.dashboard = ttk.Frame(self.content)
        self.dashboard.columnconfigure(0, weight=1)
        self.dashboard.rowconfigure(0, weight=1)

        canvas = tk.Canvas(
            self.dashboard,
            background=COLORS["background"],
            highlightthickness=0,
            borderwidth=0,
        )
        scrollbar = ttk.Scrollbar(
            self.dashboard,
            orient="vertical",
            command=canvas.yview,
        )
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")

        self.dashboard_canvas = canvas
        self.dashboard_body = ttk.Frame(canvas)
        self.dashboard_body.columnconfigure(0, weight=1)
        self.dashboard_body.columnconfigure(1, weight=1)
        self._dashboard_window = canvas.create_window(
            (0, 0),
            window=self.dashboard_body,
            anchor="nw",
        )

        self.dashboard_body.bind(
            "<Configure>",
            lambda _event: canvas.configure(scrollregion=canvas.bbox("all")),
        )
        canvas.bind(
            "<Configure>",
            lambda event: canvas.itemconfigure(
                self._dashboard_window, width=event.width
            ),
        )

        body = self.dashboard_body
        body.configure(padding=(38, 32, 38, 38))

        ttk.Label(
            body,
            text="ACADEMIC DASHBOARD",
            style="Eyebrow.TLabel",
        ).grid(row=0, column=0, columnspan=2, sticky="w")

        ttk.Label(
            body,
            text="Choose a workspace to begin",
            style="PageTitle.TLabel",
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(15, 4))

        ttk.Label(
            body,
            text="Select a module below to open its workspace.",
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(0, 25))

        ttk.Label(
            body,
            text="WORKSPACE MODULES",
            foreground=COLORS["muted"],
            font=("Segoe UI", 8, "bold"),
        ).grid(row=3, column=0, columnspan=2, sticky="w", pady=(0, 12))

        self.cards_container = ttk.Frame(body)
        self.cards_container.grid(row=4, column=0, columnspan=2, sticky="ew")
        self.cards_container.columnconfigure(0, weight=1, uniform="module_cards")
        self.cards_container.columnconfigure(1, weight=1, uniform="module_cards")

        for module in MODULES:
            self.cards.append(
                ModuleCard(self.cards_container, module, self.open_module)
            )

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
                padx=(0, 10) if columns == 2 and index % 2 == 0 else (
                    (10, 0) if columns == 2 else 0
                ),
                pady=(0, 18),
            )

        for column in range(2):
            self.cards_container.columnconfigure(
                column,
                weight=1 if column < columns else 0,
                uniform="module_cards" if column < columns else "",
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

        page = ttk.Frame(self.content, padding=(38, 32))
        page.grid(row=0, column=0, sticky="nsew")
        page.columnconfigure(0, weight=1)

        ttk.Button(
            page,
            text="←  Back to Dashboard",
            style="Secondary.TButton",
            command=self.show_dashboard,
        ).grid(row=0, column=0, sticky="w", pady=(0, 22))

        panel = ttk.Frame(page, style="Card.TFrame", padding=30)
        panel.grid(row=1, column=0, sticky="ew")
        panel.columnconfigure(0, weight=1)

        tk.Label(
            panel,
            text=f'{module["icon"]}   {module["category"]}  •  NOT IMPLEMENTED YET',
            bg="#E8ECFA" if key == "timetable" else "#E2F3F0",
            fg=module["accent"],
            font=("Segoe UI", 8, "bold"),
            padx=12,
            pady=8,
        ).grid(row=0, column=0, sticky="w", pady=(0, 20))

        tk.Label(
            panel,
            text=module["title"],
            bg=COLORS["surface"],
            fg=COLORS["text"],
            font=("Segoe UI", 20, "bold"),
        ).grid(row=1, column=0, sticky="w")

        tk.Label(
            panel,
            text=module["description"],
            bg=COLORS["surface"],
            fg="#526075",
            font=("Segoe UI", 10),
            wraplength=760,
            justify="left",
        ).grid(row=2, column=0, sticky="w", pady=(8, 26))

        ttk.Button(
            panel,
            text="Return to Dashboard",
            style="Primary.TButton" if key == "timetable" else "Teal.TButton",
            command=self.show_dashboard,
        ).grid(row=3, column=0, sticky="w")

    def refresh_db_status(self) -> None:
        """Check PostgreSQL in a worker thread without freezing the window."""
        if self._db_checking:
            return

        self._db_checking = True
        self.db_dot.configure(fg="#94A3B8")
        self.db_status_label.configure(text="PostgreSQL: Checking...")
        self.db_retry_btn.configure(state="disabled")

        def worker() -> None:
            try:
                result = self._db_checker()
            except Exception as exc:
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
        self.db_dot.configure(
            fg=COLORS["success"] if ok else COLORS["warning"]
        )
        self.db_status_label.configure(text=f"PostgreSQL: {message}")

    def on_escape(self, _event=None) -> None:
        if self.active_view != "dashboard":
            self.show_dashboard()


def main() -> None:
    app = CMSApp()
    app.bind("<Escape>", app.on_escape)
    app.mainloop()


if __name__ == "__main__":
    main()
