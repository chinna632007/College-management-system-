"""Multi-page Tkinter Timetable Generator with separate Subjects/Staff tabs and Randomized output."""

from __future__ import annotations

from datetime import time as dt_time
from html import escape
from pathlib import Path
import queue
import random
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any, Callable

from cms_timetable.models import ScheduleResult, ScheduledSession
from cms_timetable.service import TimetableService, WorkspaceDataset


DESIGN_THEMES: dict[str, dict[str, Any]] = {
    "Classic Indigo": {
        "canvas_bg": "#F3F6FB",
        "hdr_bg": "#FFFFFF",
        "hdr_border": "#D6DFEE",
        "accent": "#4F46E5",
        "bar_bg": "#E9EEFC",
        "bar_fg": "#3730A3",
        "row_bg": "#FFFFFF",
        "row_border": "#E1E8F2",
        "cards": (
            ("#E7ECFF", "#C6D0FF", "#3730A3"),
            ("#DDF5F3", "#A9E3DD", "#115E59"),
            ("#E4F5EB", "#B6E3C5", "#166534"),
            ("#FFF0E2", "#F3D0AB", "#9A3412"),
            ("#F0EAFE", "#D7C8F6", "#5B21B6"),
            ("#E3F2FC", "#B8DDF3", "#075985"),
            ("#FBEAF3", "#F0C3DA", "#9D174D"),
            ("#E9EEF4", "#CFD8E4", "#334155"),
        ),
    },
    "Emerald Academic": {
        "canvas_bg": "#FFFFFF",
        "hdr_bg": "#ECFDF5",
        "hdr_border": "#A7F3D0",
        "accent": "#059669",
        "bar_bg": "#D1FAE5",
        "bar_fg": "#065F46",
        "row_bg": "#F8FAFC",
        "row_border": "#D1FAE5",
        "cards": (
            ("#ECFDF5", "#6EE7B7", "#065F46"),
            ("#F0FDFA", "#99F6E4", "#115E59"),
            ("#EEF2FF", "#C7D2FE", "#3730A3"),
            ("#FFFBEB", "#FDE68A", "#92400E"),
            ("#F0F9FF", "#BAE6FD", "#075985"),
            ("#FAF5FF", "#E9D5FF", "#6B21A8"),
            ("#FFF1F2", "#FECDD3", "#9F1239"),
            ("#F1F5F9", "#CBD5E1", "#334155"),
        ),
    },
    "Minimal Clean": {
        "canvas_bg": "#FFFFFF",
        "hdr_bg": "#FFFFFF",
        "hdr_border": "#CBD5E1",
        "accent": "#0F172A",
        "bar_bg": "#F1F5F9",
        "bar_fg": "#0F172A",
        "row_bg": "#FFFFFF",
        "row_border": "#E2E8F0",
        "cards": (
            ("#F8FAFC", "#CBD5E1", "#0F172A"),
            ("#F1F5F9", "#94A3B8", "#1E293B"),
            ("#EFF6FF", "#BFDBFE", "#1E40AF"),
            ("#F0FDF4", "#BBF7D0", "#166534"),
            ("#FEFCE8", "#FEF08A", "#854D0E"),
            ("#FDF4FF", "#F5D0FE", "#86198F"),
            ("#FFF7ED", "#FED7AA", "#9A3412"),
            ("#F8FAFC", "#CBD5E1", "#334155"),
        ),
    },
    "Vibrant Cards": {
        "canvas_bg": "#F8FAFC",
        "hdr_bg": "#1E293B",
        "hdr_border": "#4F46E5",
        "accent": "#38BDF8",
        "bar_bg": "#334155",
        "bar_fg": "#FFFFFF",
        "row_bg": "#FFFFFF",
        "row_border": "#CBD5E1",
        "cards": (
            ("#4F46E5", "#4338CA", "#FFFFFF"),
            ("#0891B2", "#0E7490", "#FFFFFF"),
            ("#059669", "#047857", "#FFFFFF"),
            ("#EA580C", "#C2410C", "#FFFFFF"),
            ("#7C3AED", "#6D28D9", "#FFFFFF"),
            ("#0284C7", "#0369A1", "#FFFFFF"),
            ("#DB2777", "#BE185D", "#FFFFFF"),
            ("#475569", "#334155", "#FFFFFF"),
        ),
    },
}


def _draw_rounded(canvas: tk.Canvas, x1: float, y1: float, x2: float, y2: float, r: float, **kwargs) -> int:
    rad = min(r, max((x2 - x1) / 2, 0), max((y2 - y1) / 2, 0))
    pts = (
        x1 + rad, y1, x1 + rad, y1,
        x2 - rad, y1, x2 - rad, y1,
        x2, y1, x2, y1 + rad, x2, y1 + rad,
        x2, y2 - rad, x2, y2 - rad,
        x2, y2, x2 - rad, y2, x2 - rad, y2,
        x1 + rad, y2, x1 + rad, y2,
        x1, y2, x1, y2 - rad, x1, y2 - rad,
        x1, y1 + rad, x1, y1 + rad,
        x1, y1,
    )
    return canvas.create_polygon(pts, smooth=True, splinesteps=32, **kwargs)


class TimetableWorkspace(tk.Frame):
    """4-page Timetable Studio: Subjects, Staff, Class & Timings, Generate & Design."""

    PAGES = (
        ("subjects", "Subjects"),
        ("staff", "Staff & Teachers"),
        ("timings", "Class & Timings"),
        ("designer", "Generate & Design"),
    )

    def __init__(
        self,
        master: tk.Misc,
        service: TimetableService,
        colors: dict[str, str],
        pill_cls: type[tk.Canvas],
        panel_cls: type[tk.Canvas],
        on_back: Callable[[], None] | None = None,
        initial_sessions: list[ScheduledSession] | tuple[ScheduledSession, ...] = (),
        on_sessions_change: Callable[[list[ScheduledSession]], None] | None = None,
    ) -> None:
        super().__init__(master, bg=colors["background"])
        self.service = service
        self.colors = colors
        self._pill_cls = pill_cls
        self._panel_cls = panel_cls
        self.on_back = on_back
        self._on_sessions_change = on_sessions_change

        self._worker_queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._init_job: str | None = None
        self._poll_job: str | None = None
        self._busy = False

        self.dataset: WorkspaceDataset | None = None
        self.current_sessions: list[ScheduledSession] = list(initial_sessions)
        self.active_page = "subjects"
        self._editing_subject_id: int | None = None
        self._editing_faculty_id: int | None = None
        self._editing_slot_id: int | None = None
        self._compact_sidebar: bool | None = None

        self.columnconfigure(1, weight=1)
        self.rowconfigure(1, weight=1)

        self._configure_ttk_theme()
        self._build_status_banner()
        self._build_sidebar()
        self._build_pages()

        self.show_page("subjects")
        self.bind("<Configure>", self._on_workspace_resize)
        self._init_job = self.after(20, self.refresh_data)

    def _configure_ttk_theme(self) -> None:
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        surf = self.colors["surface"]
        chip = self.colors["chip"]
        fg = self.colors["text"]
        primary = self.colors["primary"]
        border = self.colors["border"]
        white = "#FFFFFF"
        style.configure(
            "Treeview",
            background=white,
            fieldbackground=white,
            foreground=fg,
            rowheight=32,
            borderwidth=0,
            font=("Segoe UI", 9),
        )
        style.configure(
            "Treeview.Heading",
            background=chip,
            foreground=fg,
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padding=(10, 9),
        )
        style.map(
            "Treeview",
            background=[("selected", "#E4EAFE")],
            foreground=[("selected", "#1E293B")],
        )
        style.configure(
            "TEntry",
            fieldbackground=white,
            foreground=fg,
            bordercolor=border,
            padding=(9, 7),
            font=("Segoe UI", 9),
        )
        style.configure(
            "TSpinbox",
            fieldbackground=white,
            foreground=fg,
            bordercolor=border,
            padding=(7, 6),
            font=("Segoe UI", 9),
        )
        style.configure(
            "TCombobox",
            fieldbackground=white,
            background=white,
            foreground=fg,
            bordercolor=border,
            padding=(8, 6),
            arrowsize=13,
            font=("Segoe UI", 9),
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", white), ("disabled", chip)],
            background=[("readonly", white), ("active", chip)],
            selectbackground=[("readonly", white)],
            selectforeground=[("readonly", fg)],
        )
        style.configure(
            "TButton",
            background="#F1F5F9",
            foreground=fg,
            font=("Segoe UI", 9, "bold"),
            borderwidth=0,
            relief="flat",
            focusthickness=0,
            padding=(14, 9),
        )
        style.map(
            "TButton",
            background=[("pressed", "#DCE5F0"), ("active", "#E2E8F0"), ("disabled", chip)],
            foreground=[("disabled", self.colors["muted"])],
            relief=[("pressed", "flat"), ("!pressed", "flat")],
        )
        style.configure(
            "TCheckbutton",
            background=surf,
            foreground=fg,
            font=("Segoe UI", 9),
            padding=(3, 4),
        )
        style.configure(
            "Accent.TButton",
            background=primary,
            foreground="#FFFFFF",
            font=("Segoe UI", 9, "bold"),
            padding=(16, 10),
            borderwidth=0,
            relief="flat",
            focusthickness=0,
        )
        style.map(
            "Accent.TButton",
            background=[("active", "#4338CA"), ("disabled", "#A5B4FC")],
            foreground=[("disabled", "#FFFFFF")],
        )
        style.configure(
            "Danger.TButton",
            background="#FDEBEC",
            foreground="#A83242",
            font=("Segoe UI", 9, "bold"),
            padding=(12, 7),
        )
        style.map("Danger.TButton", background=[("active", "#F8D8DC")])
        style.configure(
            "Sidebar.TButton",
            background=self.colors["bar"],
            foreground=self.colors["bar_muted"],
            font=("Segoe UI", 9, "bold"),
            padding=(10, 8),
            anchor="w",
        )
        style.map(
            "Sidebar.TButton",
            background=[("active", "#2B3A52")],
            foreground=[("active", white)],
        )
        style.configure(
            "CMS.Vertical.TScrollbar",
            background=chip,
            troughcolor=self.colors["background"],
            bordercolor=self.colors["background"],
            arrowcolor=self.colors["muted"],
            arrowsize=13,
        )
        style.configure(
            "CMS.Horizontal.TScrollbar",
            background=chip,
            troughcolor=self.colors["background"],
            bordercolor=self.colors["background"],
            arrowcolor=self.colors["muted"],
            arrowsize=13,
        )

    def _build_status_banner(self) -> None:
        self.banner_frame = tk.Frame(
            self,
            bg="#E8ECFA",
            highlightbackground="#C7D2FE",
            highlightthickness=1,
            padx=14,
            pady=9,
        )
        self.banner_frame.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 12))
        self.banner_label = tk.Label(
            self.banner_frame,
            text="Loading...",
            bg="#E8ECFA",
            fg="#3730A3",
            font=("Segoe UI", 9, "bold"),
            anchor="w",
            justify="left",
            wraplength=1100,
        )
        self.banner_label.pack(anchor="w", fill="x")

    def _set_banner(self, state: str, message: str) -> None:
        styles = {
            "loading": ("#E8ECFA", "#C7D2FE", "#3730A3"),
            "empty": ("#F1F5F9", "#CBD5E1", "#475569"),
            "error": ("#FEE2E2", "#FCA5A5", "#991B1B"),
            "success": ("#D1FAE5", "#6EE7B7", "#065F46"),
        }
        bg, border, fg = styles.get(state, styles["loading"])
        self.banner_frame.configure(bg=bg, highlightbackground=border)
        self.banner_label.configure(bg=bg, fg=fg, text=message)

    def _build_sidebar(self) -> None:
        sidebar_bg = self.colors["bar"]
        sidebar = tk.Frame(
            self,
            bg=sidebar_bg,
            width=218,
            padx=12,
            pady=18,
        )
        self.sidebar = sidebar
        sidebar.grid(row=1, column=0, sticky="nsew", padx=(0, 16))
        sidebar.grid_propagate(False)
        sidebar.columnconfigure(0, weight=1)
        sidebar.rowconfigure(7, weight=1)

        tk.Label(
            sidebar,
            text="TIMETABLE STUDIO",
            bg=sidebar_bg,
            fg=self.colors["bar_text"],
            font=("Segoe UI", 10, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="w", padx=9)
        tk.Label(
            sidebar,
            text="Plan your academic week",
            bg=sidebar_bg,
            fg=self.colors["bar_muted"],
            font=("Segoe UI", 8),
            anchor="w",
        ).grid(row=1, column=0, sticky="w", padx=9, pady=(3, 20))
        tk.Label(
            sidebar,
            text="WORKSPACE",
            bg=sidebar_bg,
            fg="#91A2BA",
            font=("Segoe UI", 8, "bold"),
            anchor="w",
        ).grid(row=2, column=0, sticky="w", padx=9, pady=(0, 8))

        self._nav_buttons: dict[str, tk.Button] = {}
        for idx, (key, label) in enumerate(self.PAGES, start=1):
            btn = tk.Button(
                sidebar,
                text=f"{idx:02d}   {label}",
                command=lambda k=key: self.show_page(k),
                bg=sidebar_bg,
                fg=self.colors["bar_muted"],
                activebackground="#2B3A52",
                activeforeground="#FFFFFF",
                bd=0,
                relief="flat",
                anchor="w",
                padx=10,
                pady=10,
                font=("Segoe UI", 9, "bold"),
                cursor="hand2",
            )
            btn.grid(row=idx + 2, column=0, sticky="ew", pady=3)
            self._nav_buttons[key] = btn
            btn.bind(
                "<Enter>",
                lambda _event, page_key=key: self._set_nav_hover(page_key, True),
            )
            btn.bind(
                "<Leave>",
                lambda _event, page_key=key: self._set_nav_hover(page_key, False),
            )

        tk.Frame(sidebar, bg="#35445B", height=1).grid(
            row=7, column=0, sticky="ew", pady=(12, 10)
        )
        ttk.Button(
            sidebar,
            text="Load Sample Data",
            style="Sidebar.TButton",
            command=self._on_load_sample,
        ).grid(row=8, column=0, sticky="ew", pady=3)
        ttk.Button(
            sidebar,
            text="Clear All Data",
            style="Danger.TButton",
            command=self._on_clear_all,
        ).grid(row=9, column=0, sticky="ew", pady=3)

    def _set_nav_hover(self, key: str, hovered: bool) -> None:
        if key == self.active_page:
            return
        self._nav_buttons[key].configure(
            bg="#2B3A52" if hovered else self.colors["bar"],
            fg=self.colors["bar_text"] if hovered else self.colors["bar_muted"],
        )

    def _on_workspace_resize(self, event) -> None:
        if event.widget is not self:
            return
        self.banner_label.configure(wraplength=max(event.width - 44, 220))
        compact = event.width < 900
        if compact == self._compact_sidebar:
            return
        self._compact_sidebar = compact
        sidebar_width = 164 if compact else 218
        self.sidebar.configure(width=sidebar_width)
        compact_labels = {
            "subjects": "Subjects",
            "staff": "Teachers",
            "timings": "Timings",
            "designer": "Design",
        }
        for index, (key, label) in enumerate(self.PAGES, start=1):
            shown_label = compact_labels[key] if compact else label
            self._nav_buttons[key].configure(text=f"{index:02d}   {shown_label}")

    def _build_pages(self) -> None:
        self.page_host = tk.Frame(self, bg=self.colors["background"])
        self.page_host.grid(row=1, column=1, sticky="nsew")
        self.page_host.columnconfigure(0, weight=1)
        self.page_host.rowconfigure(0, weight=1)

        self.pages: dict[str, tk.Frame] = {}
        self.page_views: dict[str, tk.Frame] = {}
        self.page_canvases: dict[str, tk.Canvas] = {}
        for key, _ in self.PAGES:
            view = tk.Frame(self.page_host, bg=self.colors["background"])
            view.grid(row=0, column=0, sticky="nsew")
            view.columnconfigure(0, weight=1)
            view.rowconfigure(0, weight=1)

            canvas = tk.Canvas(
                view,
                bg=self.colors["background"],
                highlightthickness=0,
                bd=0,
                yscrollincrement=24,
            )
            scrollbar = ttk.Scrollbar(
                view,
                orient="vertical",
                command=canvas.yview,
                style="CMS.Vertical.TScrollbar",
            )
            canvas.configure(yscrollcommand=scrollbar.set)
            canvas.grid(row=0, column=0, sticky="nsew")
            scrollbar.grid(row=0, column=1, sticky="ns")

            frame = tk.Frame(
                canvas,
                bg="#FFFFFF",
                highlightbackground=self.colors["border"],
                highlightthickness=1,
                padx=24,
                pady=22,
            )
            window_id = canvas.create_window((0, 0), window=frame, anchor="nw")
            frame.bind(
                "<Configure>",
                lambda _event, c=canvas: c.configure(scrollregion=c.bbox("all")),
            )
            canvas.bind(
                "<Configure>",
                lambda event, c=canvas, w=window_id: c.itemconfigure(w, width=event.width),
            )
            self.pages[key] = frame
            self.page_views[key] = view
            self.page_canvases[key] = canvas

        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.bind_all(sequence, self._on_page_mousewheel, add="+")

        self._build_subjects_page()
        self._build_staff_page()
        self._build_timings_page()
        self._build_designer_page()

    def show_page(self, key: str) -> None:
        self.active_page = key
        for k, btn in self._nav_buttons.items():
            selected = k == key
            btn.configure(
                bg=self.colors["primary"] if selected else self.colors["bar"],
                fg="#FFFFFF" if selected else self.colors["bar_muted"],
                activebackground=self.colors["primary"] if selected else "#2B3A52",
                activeforeground="#FFFFFF",
            )
        self.page_views[key].tkraise()
        if key == "designer":
            self._render_grid()

    def _on_page_mousewheel(self, event) -> str | None:
        """Route wheel input to the visible workspace or timetable preview."""
        if event.widget.winfo_class() in {"Treeview", "Listbox", "Text"}:
            try:
                number = getattr(event, "num", None)
                if number == 4:
                    units = -1
                elif number == 5:
                    units = 1
                else:
                    delta = getattr(event, "delta", 0) or 0
                    units = -int(delta / 120)
                    if not units and delta:
                        units = -1 if delta > 0 else 1
                if units:
                    event.widget.yview_scroll(units, "units")
                    return "break"
            except (AttributeError, tk.TclError):
                return None

        if self.active_page == "designer" and hasattr(self, "poster_canvas"):
            target = self.poster_canvas
        else:
            target = self.page_canvases.get(self.active_page)
        if target is None:
            return None
        number = getattr(event, "num", None)
        if number == 4:
            units = -1
        elif number == 5:
            units = 1
        else:
            delta = getattr(event, "delta", 0) or 0
            units = -int(delta / 120) if delta else 0
            if delta and not units:
                units = -1 if delta > 0 else 1
        if units:
            target.yview_scroll(units, "units")
            return "break"
        return None

    def _page_header(self, parent: tk.Misc, title: str, subtitle: str) -> None:
        hdr = tk.Frame(parent, bg="#FFFFFF")
        hdr.grid(row=0, column=0, sticky="ew", pady=(0, 18))
        hdr.columnconfigure(0, weight=1)
        page_key = next(
            (key for key, frame in self.pages.items() if parent is frame),
            self.active_page,
        )
        step = next(
            (index for index, (key, _) in enumerate(self.PAGES, start=1) if key == page_key),
            1,
        )
        tk.Label(
            hdr,
            text=title,
            bg="#FFFFFF",
            fg=self.colors["text"],
            font=("Segoe UI", 17, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        tk.Label(
            hdr,
            text=subtitle,
            bg="#FFFFFF",
            fg=self.colors["text_secondary"],
            font=("Segoe UI", 9),
            anchor="w",
        ).grid(row=1, column=0, sticky="w", pady=(4, 0))
        tk.Label(
            hdr,
            text=f"STEP {step} OF 4",
            bg="#E8ECFA",
            fg=self.colors["primary"],
            font=("Segoe UI", 8, "bold"),
            padx=11,
            pady=6,
        ).grid(row=0, column=1, rowspan=2, sticky="e", padx=(12, 0))

    def _label_frame(self, parent: tk.Misc, title: str) -> tk.LabelFrame:
        return tk.LabelFrame(
            parent,
            text=title,
            bg="#FFFFFF",
            fg=self.colors["primary"],
            font=("Segoe UI", 9, "bold"),
            padx=14,
            pady=12,
            bd=1,
            relief="solid",
            highlightthickness=0,
        )

    def _lbl(self, parent: tk.Misc, text: str) -> tk.Label:
        return tk.Label(
            parent,
            text=text,
            bg="#FFFFFF",
            fg=self.colors["text_secondary"],
            font=("Segoe UI", 9, "bold"),
        )

    def _make_tree(self, parent: tk.Misc, row: int, columns: tuple[str, ...], widths: tuple[int, ...]) -> ttk.Treeview:
        wrap = tk.Frame(
            parent,
            bg="#FFFFFF",
            highlightbackground=self.colors["border"],
            highlightthickness=1,
        )
        wrap.grid(row=row, column=0, sticky="nsew")
        wrap.columnconfigure(0, weight=1)
        wrap.rowconfigure(0, weight=1)
        tree = ttk.Treeview(wrap, columns=columns, show="headings", height=11)
        for c_name, w in zip(columns, widths):
            tree.heading(c_name, text=c_name)
            tree.column(c_name, width=w, anchor="center" if w <= 80 else "w")
        vsb = ttk.Scrollbar(
            wrap,
            orient="vertical",
            command=tree.yview,
            style="CMS.Vertical.TScrollbar",
        )
        tree.configure(yscrollcommand=vsb.set)
        tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        return tree

    # ------------------------------------------------------------------
    # Page 1: Subjects (Separate Tab, Separate Theory & Lab Columns)
    # ------------------------------------------------------------------
    def _build_subjects_page(self) -> None:
        p = self.pages["subjects"]
        p.columnconfigure(0, weight=1)
        p.rowconfigure(2, weight=1)
        self._page_header(p, "Subjects", "Add theory and lab courses, then set the weekly teaching load.")

        s_form = self._label_frame(p, "Add / Edit Subject")
        s_form.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        s_form.columnconfigure(1, weight=1)
        self.subj_select_var = tk.StringVar(value="")
        self.subj_name_var = tk.StringVar()
        self.subj_periods_var = tk.StringVar(value="3")
        self.subj_is_lab_var = tk.BooleanVar(value=False)
        self.subj_len_var = tk.StringVar(value="2")

        self._lbl(s_form, "Select Subject (to Edit):").grid(row=0, column=0, sticky="w", padx=4, pady=(0, 6))
        self.subj_select_combo = ttk.Combobox(s_form, textvariable=self.subj_select_var, state="readonly", width=24)
        self.subj_select_combo.grid(row=0, column=1, columnspan=2, sticky="ew", padx=4, pady=(0, 6))
        self.subj_select_combo.bind("<<ComboboxSelected>>", lambda _e: self._on_subject_dropdown_selected())

        self._lbl(s_form, "Subject Name*").grid(row=1, column=0, sticky="w", padx=4)
        ttk.Entry(s_form, textvariable=self.subj_name_var, width=26).grid(row=1, column=1, sticky="ew", padx=4)
        self._lbl(s_form, "Periods / Week*").grid(row=1, column=2, sticky="w", padx=4)
        ttk.Spinbox(s_form, from_=1, to=20, textvariable=self.subj_periods_var, width=6).grid(row=1, column=3, padx=4)
        ttk.Checkbutton(s_form, text="Is Lab Class", variable=self.subj_is_lab_var).grid(row=1, column=4, padx=8)
        self._lbl(s_form, "Lab Block Hrs:").grid(row=1, column=5, sticky="w", padx=4)
        ttk.Spinbox(s_form, from_=2, to=4, textvariable=self.subj_len_var, width=5).grid(row=1, column=6, padx=4)

        s_btns = tk.Frame(s_form, bg=self.colors["surface"])
        s_btns.grid(row=2, column=0, columnspan=7, sticky="e", pady=(10, 0))
        self.subj_save_btn = ttk.Button(s_btns, text="Add Subject", style="Accent.TButton", command=self._save_subject)
        self.subj_save_btn.pack(side="left", padx=4)
        ttk.Button(s_btns, text="Edit Selected", command=self._edit_subject).pack(side="left", padx=4)
        ttk.Button(s_btns, text="Delete", command=self._delete_subject).pack(side="left", padx=4)
        ttk.Button(s_btns, text="Cancel", command=self._cancel_subject_edit).pack(side="left", padx=4)

        self.subjects_tree = self._make_tree(
            p,
            2,
            ("ID", "Subject", "Theory Periods/Wk", "Lab Periods/Wk", "Lab Block Hrs"),
            (40, 240, 140, 130, 110),
        )
        self.subjects_tree.bind("<Double-1>", lambda _e: self._edit_subject())

    # ------------------------------------------------------------------
    # Page 2: Staff / Teachers (Separate Tab, Dropdown, No Max/Day)
    # ------------------------------------------------------------------
    def _build_staff_page(self) -> None:
        p = self.pages["staff"]
        p.columnconfigure(0, weight=1)
        p.rowconfigure(2, weight=1)
        self._page_header(p, "Staff & Teachers", "Connect each teacher to the subjects they teach.")

        f_form = self._label_frame(p, "Add / Edit Teacher Details")
        f_form.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        f_form.columnconfigure(1, weight=1)
        f_form.columnconfigure(3, weight=1)
        self.staff_select_var = tk.StringVar(value="")
        self.fac_name_var = tk.StringVar()

        self._lbl(f_form, "Select Staff (to Edit):").grid(row=0, column=0, sticky="w", padx=4)
        self.staff_select_combo = ttk.Combobox(f_form, textvariable=self.staff_select_var, state="readonly", width=26)
        self.staff_select_combo.grid(row=0, column=1, sticky="ew", padx=4)
        self.staff_select_combo.bind("<<ComboboxSelected>>", lambda _e: self._on_staff_dropdown_selected())

        self._lbl(f_form, "Teacher Name*").grid(row=0, column=2, sticky="w", padx=10)
        ttk.Entry(f_form, textvariable=self.fac_name_var, width=26).grid(row=0, column=3, sticky="ew", padx=4)

        self._lbl(f_form, "Subjects Taught (Ctrl+Click):").grid(row=1, column=0, sticky="nw", padx=4, pady=(10, 0))
        self.fac_subj_list = tk.Listbox(
            f_form, selectmode="multiple", height=4, width=42, exportselection=False,
            bg="#FFFFFF", fg=self.colors["text"], selectbackground=self.colors["primary"], selectforeground="#FFFFFF",
        )
        self.fac_subj_list.grid(row=1, column=1, columnspan=3, sticky="ew", padx=4, pady=(10, 0))

        f_btns = tk.Frame(f_form, bg=self.colors["surface"])
        f_btns.grid(row=2, column=0, columnspan=4, sticky="e", pady=(10, 0))
        self.fac_save_btn = ttk.Button(f_btns, text="Add Teacher", style="Accent.TButton", command=self._save_faculty)
        self.fac_save_btn.pack(side="left", padx=4)
        ttk.Button(f_btns, text="Edit Selected", command=self._edit_faculty).pack(side="left", padx=4)
        ttk.Button(f_btns, text="Delete", command=self._delete_faculty).pack(side="left", padx=4)
        ttk.Button(f_btns, text="Cancel", command=self._cancel_faculty_edit).pack(side="left", padx=4)

        self.staff_tree = self._make_tree(p, 2, ("ID", "Teacher Name", "Subjects Taught"), (40, 220, 420))
        self.staff_tree.bind("<Double-1>", lambda _e: self._edit_faculty())

    # ------------------------------------------------------------------
    # Page 3: Class & Timings
    # ------------------------------------------------------------------
    def _build_timings_page(self) -> None:
        p = self.pages["timings"]
        p.columnconfigure(0, weight=1)
        p.rowconfigure(2, weight=1)
        self._page_header(p, "Class & Timings", "Set the class identity, working days, and daily period structure.")

        form = self._label_frame(p, "Class & Period Configuration")
        form.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        form.columnconfigure(1, weight=1)
        form.columnconfigure(3, weight=1)
        form.columnconfigure(5, weight=1)

        self.term_prog_var = tk.StringVar(value="DIPLOMA \u2022 CSE")
        self.term_sem_var = tk.StringVar(value="5TH SEMESTER")
        self.class_name_var = tk.StringVar(value="CSE - 5th Sem")
        self.term_days_var = tk.StringVar(value="Monday,Tuesday,Wednesday,Thursday,Friday,Saturday")
        self.periods_per_day_var = tk.IntVar(value=7)
        self.break_after_var = tk.IntVar(value=4)

        self._lbl(form, "Branch / Program").grid(row=0, column=0, sticky="w", padx=4, pady=4)
        ttk.Entry(form, textvariable=self.term_prog_var, width=22).grid(row=0, column=1, sticky="ew", padx=4, pady=4)
        self._lbl(form, "Semester").grid(row=0, column=2, sticky="w", padx=4, pady=4)
        ttk.Entry(form, textvariable=self.term_sem_var, width=18).grid(row=0, column=3, sticky="ew", padx=4, pady=4)
        self._lbl(form, "Class Name").grid(row=0, column=4, sticky="w", padx=4, pady=4)
        ttk.Entry(form, textvariable=self.class_name_var, width=18).grid(row=0, column=5, sticky="ew", padx=4, pady=4)

        self._lbl(form, "Working Days").grid(row=1, column=0, sticky="w", padx=4, pady=4)
        ttk.Entry(form, textvariable=self.term_days_var, width=44).grid(row=1, column=1, columnspan=3, sticky="ew", padx=4, pady=4)
        self._lbl(form, "Periods/Day").grid(row=1, column=4, sticky="w", padx=4, pady=4)
        ttk.Spinbox(form, from_=3, to=12, textvariable=self.periods_per_day_var, width=6).grid(row=1, column=5, sticky="w", padx=4, pady=4)

        self._lbl(form, "Break After Period # (0=None)").grid(row=2, column=0, columnspan=2, sticky="w", padx=4, pady=4)
        ttk.Spinbox(form, from_=0, to=10, textvariable=self.break_after_var, width=6).grid(row=2, column=2, sticky="w", padx=4, pady=4)
        ttk.Button(form, text="Apply Class & Timings", style="Accent.TButton", command=self._apply_timings).grid(row=2, column=4, columnspan=2, sticky="e", padx=4, pady=4)

        self.slots_tree = self._make_tree(p, 2, ("ID", "Order", "Slot", "Start", "End", "Type"), (40, 60, 120, 90, 90, 100))
        self.slots_tree.bind("<Double-1>", lambda _e: self._edit_slot())

        slot_edit_bar = self._label_frame(p, "Edit Selected Time Slot")
        slot_edit_bar.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        self.slot_label_var = tk.StringVar()
        self.slot_start_var = tk.StringVar()
        self.slot_end_var = tk.StringVar()
        self.slot_break_var = tk.BooleanVar(value=False)

        self._lbl(slot_edit_bar, "Label").pack(side="left", padx=4)
        ttk.Entry(slot_edit_bar, textvariable=self.slot_label_var, width=10).pack(side="left", padx=4)
        self._lbl(slot_edit_bar, "Start (HH:MM)").pack(side="left", padx=4)
        ttk.Entry(slot_edit_bar, textvariable=self.slot_start_var, width=8).pack(side="left", padx=4)
        self._lbl(slot_edit_bar, "End (HH:MM)").pack(side="left", padx=4)
        ttk.Entry(slot_edit_bar, textvariable=self.slot_end_var, width=8).pack(side="left", padx=4)
        ttk.Checkbutton(slot_edit_bar, text="Break", variable=self.slot_break_var).pack(side="left", padx=6)
        ttk.Button(slot_edit_bar, text="Edit Selected", command=self._edit_slot).pack(side="left", padx=4)
        ttk.Button(slot_edit_bar, text="Update Slot", style="Accent.TButton", command=self._save_slot_edit).pack(side="left", padx=4)
        ttk.Button(slot_edit_bar, text="Cancel", command=self._cancel_slot_edit).pack(side="left", padx=4)

    # ------------------------------------------------------------------
    # Page 4: Generate & Design Timetable (with Randomize)
    # ------------------------------------------------------------------
    def _build_designer_page(self) -> None:
        p = self.pages["designer"]
        p.columnconfigure(0, weight=1)
        p.rowconfigure(2, weight=1)
        self._page_header(p, "Generate & Design", "Build a conflict-free schedule, preview it, and export a polished timetable.")

        bar = tk.Frame(p, bg=self.colors["surface"])
        bar.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        bar.columnconfigure(0, weight=1)

        bar_top = tk.Frame(bar, bg=self.colors["surface"])
        bar_top.grid(row=0, column=0, sticky="ew", pady=(0, 6))

        ttk.Button(bar_top, text="Generate Timetable", style="Accent.TButton", command=lambda: self._run_generate(randomize=True)).pack(side="left", padx=(0, 6))
        ttk.Button(bar_top, text="Randomize New", command=lambda: self._run_generate(randomize=True)).pack(side="left", padx=(0, 12))

        self._lbl(bar_top, "View:").pack(side="left", padx=(0, 4))
        self.filter_kind_var = tk.StringVar(value="Cohort")
        self.filter_kind = ttk.Combobox(bar_top, textvariable=self.filter_kind_var, values=("Cohort", "Faculty"), state="readonly", width=8)
        self.filter_kind.pack(side="left", padx=(0, 4))
        self.filter_kind.bind("<<ComboboxSelected>>", lambda _e: self._refresh_filter_values())

        self.filter_val_var = tk.StringVar(value="")
        self.filter_val = ttk.Combobox(bar_top, textvariable=self.filter_val_var, state="readonly", width=18)
        self.filter_val.pack(side="left", padx=(0, 10))
        self.filter_val.bind("<<ComboboxSelected>>", lambda _e: self._render_grid())

        ttk.Button(bar_top, text="Export HTML", command=self._export_html).pack(side="right")

        bar_bottom = tk.Frame(bar, bg=self.colors["surface"])
        bar_bottom.grid(row=1, column=0, sticky="ew")

        self._lbl(bar_bottom, "Theme:").pack(side="left", padx=(0, 4))
        self.design_theme_var = tk.StringVar(value="Classic Indigo")
        theme_cb = ttk.Combobox(bar_bottom, textvariable=self.design_theme_var, values=tuple(DESIGN_THEMES.keys()), state="readonly", width=16)
        theme_cb.pack(side="left", padx=(0, 10))
        theme_cb.bind("<<ComboboxSelected>>", lambda _e: self._render_grid())

        self._lbl(bar_bottom, "Corners:").pack(side="left", padx=(0, 4))
        self.design_radius_var = tk.StringVar(value="Rounded (10px)")
        rad_cb = ttk.Combobox(bar_bottom, textvariable=self.design_radius_var, values=("Sharp (4px)", "Rounded (10px)", "Pill (16px)"), state="readonly", width=14)
        rad_cb.pack(side="left", padx=(0, 10))
        rad_cb.bind("<<ComboboxSelected>>", lambda _e: self._render_grid())

        self.design_show_fac_var = tk.BooleanVar(value=True)
        self.design_show_time_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar_bottom, text="Show Teacher", variable=self.design_show_fac_var, command=self._render_grid).pack(side="left", padx=4)
        ttk.Checkbutton(bar_bottom, text="Show Times", variable=self.design_show_time_var, command=self._render_grid).pack(side="left", padx=4)

        poster_wrap = tk.Frame(p, bg="#FFFFFF", highlightbackground=self.colors["border"], highlightthickness=1)
        poster_wrap.grid(row=2, column=0, sticky="nsew")
        poster_wrap.columnconfigure(0, weight=1)
        poster_wrap.rowconfigure(0, weight=1)

        self.poster_canvas = tk.Canvas(poster_wrap, bg="#FFFFFF", highlightthickness=0)
        vsb = ttk.Scrollbar(
            poster_wrap,
            orient="vertical",
            command=self.poster_canvas.yview,
            style="CMS.Vertical.TScrollbar",
        )
        hsb = ttk.Scrollbar(
            poster_wrap,
            orient="horizontal",
            command=self.poster_canvas.xview,
            style="CMS.Horizontal.TScrollbar",
        )
        self.poster_canvas.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.poster_canvas.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        self.poster_canvas.bind("<Configure>", lambda _e: self._render_grid())

    # ------------------------------------------------------------------
    # CRUD Handlers
    # ------------------------------------------------------------------
    def _on_load_sample(self) -> None:
        self.current_sessions = []
        if self._on_sessions_change:
            self._on_sessions_change([])
        self._on_workspace_loaded(self.service.reset_sample_data())
        self._set_banner("success", "Loaded sample data. Go to '4. Generate & Design' and click Generate Timetable.")

    def _on_clear_all(self) -> None:
        if not messagebox.askyesno("Clear All Data", "Clear all subjects, teachers, and timings?"):
            return
        self.current_sessions = []
        if self._on_sessions_change:
            self._on_sessions_change([])
        self._on_workspace_loaded(self.service.clear_all_inputs())
        self._set_banner("empty", "Cleared. Enter your subjects, teachers, and class timings.")

    def _save_subject(self) -> None:
        name = self.subj_name_var.get().strip()
        if not name:
            self._set_banner("error", "Enter a subject name.")
            return
        try:
            periods = int(self.subj_periods_var.get().strip())
        except ValueError:
            self._set_banner("error", "Enter a valid whole number for Periods / Week.")
            return
        is_lab = bool(self.subj_is_lab_var.get())
        try:
            block_len = int(self.subj_len_var.get().strip()) if is_lab else 1
        except ValueError:
            self._set_banner("error", "Enter a valid whole number for Lab Block Hrs.")
            return
        room_type = "lab" if is_lab else "lecture"
        equip = ("computers",) if is_lab else ()
        try:
            if self._editing_subject_id is not None:
                self.service.update_subject_by_id(
                    self._editing_subject_id, name, periods, block_len, room_type, equip
                )
                self._cancel_subject_edit()
            else:
                code = "".join(ch for ch in name.upper() if ch.isalnum())[:6] or "SUB"
                if self.dataset and any(s.code == code and s.name.casefold() != name.casefold() for s in self.dataset.subjects):
                    code = f"{code}{len(self.dataset.subjects) + 1}"
                self.service.upsert_subject(code, name, periods, block_len, room_type, equip)
                self.subj_name_var.set("")
            self.refresh_data()
        except Exception as exc:
            self._set_banner("error", str(exc))

    def _on_subject_dropdown_selected(self) -> None:
        if not self.dataset:
            return
        chosen = self.subj_select_var.get()
        subj = next((s for s in self.dataset.subjects if s.name == chosen), None)
        if subj:
            self._load_subject_into_form(subj)

    def _load_subject_into_form(self, subj) -> None:
        self._editing_subject_id = subj.id
        self.subj_select_var.set(subj.name)
        self.subj_name_var.set(subj.name)
        self.subj_periods_var.set(str(subj.weekly_periods))
        self.subj_is_lab_var.set(subj.session_length > 1)
        if subj.session_length > 1:
            self.subj_len_var.set(str(subj.session_length))
        self.subj_save_btn.configure(text="Update Subject")
        self._set_banner("loading", f"Editing subject '{subj.name}'. Click 'Update Subject' to save.")

    def _edit_subject(self) -> None:
        if not self.dataset:
            return
        sel = self.subjects_tree.selection()
        if not sel:
            self._set_banner("error", "Select a subject row or use the 'Select Subject' dropdown.")
            return
        sid = int(self.subjects_tree.item(sel[0], "values")[0])
        subj = next((s for s in self.dataset.subjects if s.id == sid), None)
        if subj:
            self._load_subject_into_form(subj)

    def _cancel_subject_edit(self) -> None:
        self._editing_subject_id = None
        self.subj_select_var.set("")
        self.subj_name_var.set("")
        self.subj_periods_var.set("3")
        self.subj_is_lab_var.set(False)
        self.subj_len_var.set("2")
        self.subj_save_btn.configure(text="Add Subject")

    def _delete_subject(self) -> None:
        sel = self.subjects_tree.selection()
        if not sel:
            return
        sid = int(self.subjects_tree.item(sel[0], "values")[0])
        if self._editing_subject_id == sid:
            self._cancel_subject_edit()
        self.service.delete_subject(sid)
        self.refresh_data()

    def _on_staff_dropdown_selected(self) -> None:
        if not self.dataset:
            return
        chosen = self.staff_select_var.get()
        fac = next((f for f in self.dataset.faculty if f.name == chosen), None)
        if fac:
            self._load_faculty_into_form(fac)

    def _load_faculty_into_form(self, fac) -> None:
        if not self.dataset:
            return
        self._editing_faculty_id = fac.id
        self.staff_select_var.set(fac.name)
        self.fac_name_var.set(fac.name)
        self.fac_subj_list.selection_clear(0, "end")
        fac_subj_set = set(fac.subject_ids)
        for idx, subj in enumerate(self.dataset.subjects):
            if subj.id in fac_subj_set:
                self.fac_subj_list.selection_set(idx)
        self.fac_save_btn.configure(text="Update Teacher")
        self._set_banner("loading", f"Editing teacher '{fac.name}'. Click 'Update Teacher' to save.")

    def _save_faculty(self) -> None:
        if not self.dataset:
            return
        name = self.fac_name_var.get().strip()
        if not name:
            self._set_banner("error", "Enter a teacher name.")
            return
        selected = self.fac_subj_list.curselection()
        subj_ids = tuple(self.dataset.subjects[i].id for i in selected)
        try:
            if self._editing_faculty_id is not None:
                self.service.update_faculty_by_id(self._editing_faculty_id, name, 8, subj_ids)
                self._cancel_faculty_edit()
            else:
                emp_id = f"T{len(self.dataset.faculty) + 1:03d}"
                self.service.upsert_faculty(emp_id, name, 8, None, subj_ids)
                self.fac_name_var.set("")
            self.refresh_data()
        except Exception as exc:
            self._set_banner("error", str(exc))

    def _edit_faculty(self) -> None:
        if not self.dataset:
            return
        sel = self.staff_tree.selection()
        if not sel:
            self._set_banner("error", "Select a teacher row or use the 'Select Staff' dropdown.")
            return
        fid = int(self.staff_tree.item(sel[0], "values")[0])
        fac = next((f for f in self.dataset.faculty if f.id == fid), None)
        if fac:
            self._load_faculty_into_form(fac)

    def _cancel_faculty_edit(self) -> None:
        self._editing_faculty_id = None
        self.staff_select_var.set("")
        self.fac_name_var.set("")
        self.fac_subj_list.selection_clear(0, "end")
        self.fac_save_btn.configure(text="Add Teacher")

    def _delete_faculty(self) -> None:
        sel = self.staff_tree.selection()
        if not sel:
            return
        fid = int(self.staff_tree.item(sel[0], "values")[0])
        if self._editing_faculty_id == fid:
            self._cancel_faculty_edit()
        self.service.delete_faculty(fid)
        self.refresh_data()

    def _apply_timings(self) -> None:
        days = tuple(d.strip() for d in self.term_days_var.get().split(",") if d.strip())
        if not days:
            self._set_banner("error", "Enter at least one working day.")
            return
        ds = self.service.configure_simple_setup(
            self.term_prog_var.get(),
            self.term_sem_var.get(),
            self.class_name_var.get(),
            days,
            int(self.periods_per_day_var.get()),
            int(self.break_after_var.get()),
        )
        self._on_workspace_loaded(ds)
        self._set_banner("success", "Updated class & period timings.")

    def _edit_slot(self) -> None:
        if not self.dataset:
            return
        sel = self.slots_tree.selection()
        if not sel:
            self._set_banner("error", "Select a time slot row to edit.")
            return
        sid = int(self.slots_tree.item(sel[0], "values")[0])
        slot = next((s for s in self.dataset.time_slots if s.id == sid), None)
        if not slot:
            return
        self._editing_slot_id = slot.id
        self.slot_label_var.set(slot.label)
        self.slot_start_var.set(slot.start_time.strftime("%H:%M"))
        self.slot_end_var.set(slot.end_time.strftime("%H:%M"))
        self.slot_break_var.set(slot.is_break)
        self._set_banner("loading", f"Editing slot '{slot.label}'. Click 'Update Slot' to save.")

    def _save_slot_edit(self) -> None:
        if self._editing_slot_id is None:
            self._set_banner("error", "Select a time slot and click 'Edit Selected' first.")
            return
        try:
            def _hhmm(v: str) -> dt_time:
                h, m = v.strip().split(":")
                return dt_time(int(h), int(m))
            self.service.update_time_slot_by_id(
                self._editing_slot_id,
                self.slot_label_var.get(),
                _hhmm(self.slot_start_var.get()),
                _hhmm(self.slot_end_var.get()),
                bool(self.slot_break_var.get()),
            )
            self._cancel_slot_edit()
            self.refresh_data()
        except Exception as exc:
            self._set_banner("error", str(exc))

    def _cancel_slot_edit(self) -> None:
        self._editing_slot_id = None
        self.slot_label_var.set("")
        self.slot_start_var.set("")
        self.slot_end_var.set("")
        self.slot_break_var.set(False)

    # ------------------------------------------------------------------
    # Background worker helpers
    # ------------------------------------------------------------------
    def _start_worker(self, tag: str, fn: Callable[[], Any]) -> None:
        if self._busy:
            return
        self._busy = True
        self._set_banner("loading", f"Running {tag}...")

        def runner() -> None:
            try:
                self._worker_queue.put((tag, ("ok", fn())))
            except Exception as exc:
                self._worker_queue.put((tag, ("err", exc)))

        threading.Thread(target=runner, daemon=True).start()
        self._poll_job = self.after(100, self._poll_worker)

    def _poll_worker(self) -> None:
        self._poll_job = None
        if not self.winfo_exists():
            return
        try:
            tag, payload = self._worker_queue.get_nowait()
        except queue.Empty:
            self._poll_job = self.after(100, self._poll_worker)
            return

        self._busy = False
        kind, value = payload
        if kind == "err":
            self._set_banner("error", f"{tag} failed: {value}")
            return
        if tag == "load_workspace":
            self._on_workspace_loaded(value)
        elif tag == "generate":
            self._on_generation_finished(value)

    def refresh_data(self) -> None:
        self._init_job = None
        if not self.winfo_exists():
            return
        self._start_worker("load_workspace", self.service.load_workspace)

    def _on_workspace_loaded(self, dataset: WorkspaceDataset) -> None:
        self.dataset = dataset
        if not dataset.subjects or not dataset.faculty or not dataset.time_slots:
            self._set_banner("empty", "Add subjects, teachers, and timings to generate a timetable.")
        else:
            self._set_banner("success", f"Ready: {len(dataset.subjects)} subjects, {len(dataset.faculty)} teachers, {len(dataset.time_slots)} slots.")
        self._populate_tables()
        self._refresh_filter_values()
        self._render_grid()

    def _populate_tables(self) -> None:
        ds = self.dataset
        if ds is None:
            return
        subj_map = {s.id: s for s in ds.subjects}

        self.subj_select_combo["values"] = [s.name for s in ds.subjects]
        for item in self.subjects_tree.get_children():
            self.subjects_tree.delete(item)
        for s in ds.subjects:
            is_lab = s.session_length > 1 or s.required_room_type == "lab"
            theory_p = 0 if is_lab else s.weekly_periods
            lab_p = s.weekly_periods if is_lab else 0
            block_h = s.session_length if is_lab else "-"
            self.subjects_tree.insert("", "end", values=(s.id, s.name, theory_p, lab_p, block_h))

        self.fac_subj_list.delete(0, "end")
        for s in ds.subjects:
            self.fac_subj_list.insert("end", s.name)

        self.staff_select_combo["values"] = [f.name for f in ds.faculty]
        for item in self.staff_tree.get_children():
            self.staff_tree.delete(item)
        for f in ds.faculty:
            snames = ", ".join(subj_map[sid].name for sid in f.subject_ids if sid in subj_map)
            self.staff_tree.insert("", "end", values=(f.id, f.name, snames))

        if ds.terms:
            t0 = ds.terms[0]
            self.term_prog_var.set(t0.program)
            self.term_sem_var.set(t0.semester or t0.name)
            self.term_days_var.set(",".join(t0.working_days))
        if ds.cohorts:
            self.class_name_var.set(ds.cohorts[0].name)

        for item in self.slots_tree.get_children():
            self.slots_tree.delete(item)
        for s in ds.time_slots:
            self.slots_tree.insert("", "end", values=(s.id, s.slot_order, s.label, s.start_time.strftime("%H:%M"), s.end_time.strftime("%H:%M"), "Break" if s.is_break else "Class"))

    def _run_generate(self, randomize: bool = True) -> None:
        if self.dataset is None:
            return
        ds = self.dataset
        seed = random.randrange(1, 10**9) if randomize else None
        self._start_worker("generate", lambda: self.service.generate_draft(ds, random_seed=seed))

    def _on_generation_finished(self, result: ScheduleResult) -> None:
        if result.status == "success":
            self.current_sessions = list(result.sessions)
            if self._on_sessions_change:
                self._on_sessions_change(list(self.current_sessions))
            self._set_banner("success", f"Generated randomized timetable ({len(result.sessions)} sessions in {result.elapsed_seconds}s).")
            self.show_page("designer")
        else:
            msg = result.issues[0].message if result.issues else result.status
            self._set_banner("error", f"Could not generate: {msg}")

    def _refresh_filter_values(self) -> None:
        if not self.dataset:
            return
        vals = [c.name for c in self.dataset.cohorts] if self.filter_kind_var.get() == "Cohort" else [f.name for f in self.dataset.faculty]
        self.filter_val["values"] = vals
        if vals and self.filter_val_var.get() not in vals:
            self.filter_val_var.set(vals[0])

    # ------------------------------------------------------------------
    # Timetable Poster Canvas Renderer
    # ------------------------------------------------------------------
    def _render_grid(self) -> None:
        cv = self.poster_canvas
        cv.delete("all")
        theme = DESIGN_THEMES.get(self.design_theme_var.get(), DESIGN_THEMES["Classic Indigo"])
        cv.configure(bg=theme["canvas_bg"])

        if not self.dataset or not self.dataset.terms:
            return
        term = self.dataset.terms[0]
        days = list(term.working_days)
        slots = list(self.dataset.time_slots)
        if not slots or not days:
            return

        rad_map = {"Sharp (4px)": 4, "Rounded (10px)": 10, "Pill (16px)": 16}
        card_radius = rad_map.get(self.design_radius_var.get(), 10)

        subj_map = {s.id: s for s in self.dataset.subjects}
        fac_map = {f.id: f for f in self.dataset.faculty}
        cohort_map = {c.id: c for c in self.dataset.cohorts}

        kind = self.filter_kind_var.get()
        target_name = self.filter_val_var.get()

        filtered: list[ScheduledSession] = []
        for sess in self.current_sessions:
            if kind == "Cohort" and cohort_map.get(sess.cohort_id) and cohort_map[sess.cohort_id].name == target_name:
                filtered.append(sess)
            elif kind == "Faculty" and sess.faculty_id and fac_map.get(sess.faculty_id) and fac_map[sess.faculty_id].name == target_name:
                filtered.append(sess)

        canvas_w = max(cv.winfo_width(), 880)
        pad_x = 18
        inner_w = canvas_w - pad_x * 2
        day_col_w = 78
        brk_col_w = 34
        break_count = sum(1 for s in slots if not s.is_teachable)
        teach_count = max(1, len(slots) - break_count)
        slot_w = max(84.0, (inner_w - day_col_w - break_count * brk_col_w) / teach_count)
        total_w = max(canvas_w, pad_x * 2 + day_col_w + break_count * brk_col_w + teach_count * slot_w)

        col_x: list[tuple[float, float]] = []
        cur_x = float(pad_x + day_col_w)
        for s in slots:
            w = float(brk_col_w) if not s.is_teachable else slot_w
            col_x.append((cur_x, cur_x + w))
            cur_x += w
        slot_idx_by_id = {s.id: idx for idx, s in enumerate(slots)}

        # Header
        y = 14.0
        hdr_h = 74.0
        hdr_title_fg = "#FFFFFF" if self.design_theme_var.get() == "Vibrant Cards" else "#1E293B"
        hdr_sub_fg = "#CBD5E1" if self.design_theme_var.get() == "Vibrant Cards" else "#475569"
        _draw_rounded(cv, pad_x, y, total_w - pad_x, y + hdr_h, card_radius + 4, fill=theme["hdr_bg"], outline=theme["hdr_border"], width=1.5)
        cv.create_text(pad_x + 20, y + 18, text=term.program.upper(), fill=theme["accent"], font=("Segoe UI", 10, "bold"), anchor="w")
        cv.create_text(pad_x + 20, y + 42, text=(term.semester or term.name).upper(), fill=hdr_title_fg, font=("Segoe UI", 18, "bold"), anchor="w")
        cv.create_text(pad_x + 20, y + 62, text=f"TIMETABLE  |  {target_name}".upper(), fill=hdr_sub_fg, font=("Segoe UI", 9, "bold"), anchor="w")

        # Period bar
        y += hdr_h + 10
        bar_h = 38.0 if self.design_show_time_var.get() else 32.0
        _draw_rounded(cv, pad_x, y, total_w - pad_x, y + bar_h, card_radius, fill=theme["bar_bg"], outline=theme["row_border"], width=1)
        cv.create_text(pad_x + day_col_w / 2, y + bar_h / 2, text="DAY", fill=theme["bar_fg"], font=("Segoe UI", 9, "bold"))
        for idx, s in enumerate(slots):
            x1, x2 = col_x[idx]
            cx = (x1 + x2) / 2
            fg = "#D97706" if not s.is_teachable else theme["bar_fg"]
            if self.design_show_time_var.get() and s.is_teachable:
                cv.create_text(cx, y + 12, text=s.label.upper(), fill=fg, font=("Segoe UI", 9, "bold"))
                cv.create_text(cx, y + 27, text=f"{s.start_time.strftime('%H:%M')}-{s.end_time.strftime('%H:%M')}", fill=fg, font=("Segoe UI", 7))
            else:
                cv.create_text(cx, y + bar_h / 2, text=s.label.upper(), fill=fg, font=("Segoe UI", 9, "bold"))

        # Day rows
        y += bar_h + 8
        row_h = 64.0
        row_gap = 7.0
        palette = theme["cards"]

        for day in days:
            _draw_rounded(cv, pad_x, y, total_w - pad_x, y + row_h, card_radius, fill=theme["row_bg"], outline=theme["row_border"], width=1)
            cv.create_text(pad_x + day_col_w / 2, y + row_h / 2, text=day[:3].upper(), fill=theme["accent"], font=("Segoe UI", 11, "bold"))

            for idx, s in enumerate(slots):
                if not s.is_teachable:
                    bx = (col_x[idx][0] + col_x[idx][1]) / 2
                    cv.create_line(bx, y + 8, bx, y + row_h - 8, fill=theme["row_border"], width=2)

            day_sessions = [s for s in filtered if s.day.casefold() == day.casefold()]
            slot_entries: list[tuple[int, int, ScheduledSession]] = []
            for sess in day_sessions:
                idxs = sorted(slot_idx_by_id[sid] for sid in sess.slot_ids if sid in slot_idx_by_id)
                if idxs:
                    slot_entries.append((idxs[0], idxs[-1], sess))
            slot_entries.sort(key=lambda item: item[0])

            merged_blocks: list[tuple[int, int, ScheduledSession]] = []
            for start_i, end_i, sess in slot_entries:
                if merged_blocks:
                    prev_s, prev_e, prev_sess = merged_blocks[-1]
                    if (
                        start_i == prev_e + 1
                        and slots[start_i].is_teachable
                        and slots[prev_e].is_teachable
                        and prev_sess.subject_id == sess.subject_id
                        and prev_sess.faculty_id == sess.faculty_id
                    ):
                        merged_blocks[-1] = (prev_s, end_i, prev_sess)
                        continue
                merged_blocks.append((start_i, end_i, sess))

            for start_i, end_i, sess in merged_blocks:
                x1, x2 = col_x[start_i][0] + 4, col_x[end_i][1] - 4
                cy1, cy2 = y + 5, y + row_h - 5

                subj = subj_map.get(sess.subject_id) if sess.subject_id else None
                fill_color, border_color, title_fg = palette[(subj.id - 1) % len(palette)] if subj else palette[-1]
                _draw_rounded(cv, x1, cy1, x2, cy2, card_radius, fill=fill_color, outline=border_color, width=1.5)

                title = subj.name if subj else (sess.title or "Event")
                fac_name = fac_map[sess.faculty_id].name if (self.design_show_fac_var.get() and sess.faculty_id in fac_map) else ""
                cx, cy = (x1 + x2) / 2, (cy1 + cy2) / 2
                max_tw = max(40, (x2 - x1) - 12)
                cv.create_text(cx, cy - (7 if fac_name else 0), text=title, fill=title_fg, font=("Segoe UI", 9, "bold"), width=max_tw, justify="center")
                if fac_name:
                    cv.create_text(cx, cy + 11, text=fac_name, fill="#E2E8F0" if title_fg == "#FFFFFF" else "#475569", font=("Segoe UI", 8), width=max_tw, justify="center")

            y += row_h + row_gap

        # Bottom "YOUR SUBJECTS" Summary Bar
        y += 4
        foot_h = 48.0
        _draw_rounded(cv, pad_x, y, total_w - pad_x, y + foot_h, card_radius, fill=theme["row_bg"], outline=theme["row_border"], width=1)
        cv.create_text(pad_x + 16, y + 15, text="YOUR SUBJECTS", fill=theme["accent"], font=("Segoe UI", 8, "bold"), anchor="w")
        subj_line = "  \u2022  ".join(s.name for s in self.dataset.subjects) if self.dataset.subjects else "No subjects configured"
        cv.create_text(pad_x + 16, y + 33, text=subj_line, fill="#1E293B", font=("Segoe UI", 9, "bold"), anchor="w", width=total_w - pad_x * 2 - 32)
        y += foot_h

        cv.configure(scrollregion=(0, 0, total_w, y + 12))

    def _export_html(self) -> None:
        if not self.dataset or not self.dataset.terms or not self.current_sessions:
            self._set_banner("error", "Generate a timetable first.")
            return
        path = filedialog.asksaveasfilename(title="Export Timetable as HTML", defaultextension=".html", filetypes=[("HTML files", "*.html")], initialfile="timetable.html")
        if not path:
            return
        term = self.dataset.terms[0]
        days, slots = list(term.working_days), list(self.dataset.time_slots)
        subj_map = {s.id: s for s in self.dataset.subjects}
        fac_map = {f.id: f for f in self.dataset.faculty}

        rows_html = []
        for day in days:
            cells = [f"<th>{escape(day[:3].upper())}</th>"]
            for sl in slots:
                if not sl.is_teachable:
                    cells.append("<td class='brk'>BRK</td>")
                    continue
                match = next((s for s in self.current_sessions if s.day.casefold() == day.casefold() and sl.id in s.slot_ids), None)
                if not match:
                    cells.append("<td>-</td>")
                else:
                    subj = subj_map[match.subject_id].name if match.subject_id in subj_map else "Event"
                    fac = fac_map[match.faculty_id].name if match.faculty_id in fac_map else ""
                    cells.append(f"<td><strong>{escape(subj)}</strong><br><small>{escape(fac)}</small></td>")
            rows_html.append("<tr>" + "".join(cells) + "</tr>")

        head_cells = ["<th>DAY</th>"] + [f"<th>{escape(sl.label)}</th>" for sl in slots]
        html = (
            "<!doctype html><html><head><meta charset='utf-8'><title>Timetable</title>"
            "<style>body{font-family:Segoe UI,Arial,sans-serif;margin:24px}table{border-collapse:collapse;width:100%}"
            "th,td{border:1px solid #cbd5e1;padding:8px;text-align:center}th{background:#eef2ff;color:#3730a3}.brk{background:#fef3c7}</style></head><body>"
            f"<h1>{escape(term.program)} — {escape(term.semester or term.name)}</h1>"
            f"<table><thead><tr>{''.join(head_cells)}</tr></thead><tbody>{''.join(rows_html)}</tbody></table></body></html>"
        )
        Path(path).write_text(html, encoding="utf-8")
        self._set_banner("success", f"Exported timetable to {path}")

    def destroy(self) -> None:
        for job_attr in ("_init_job", "_poll_job"):
            job = getattr(self, job_attr, None)
            if job is not None:
                try:
                    self.after_cancel(job)
                except tk.TclError:
                    pass
                setattr(self, job_attr, None)
        super().destroy()
