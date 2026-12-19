"""College Management System desktop application using standard Tkinter."""

from __future__ import annotations

import ctypes
import logging
from pathlib import Path
import queue
import sys
import threading
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from cms_timetable.models import ScheduledSession
from cms_timetable.service import TimetableService
from cms_timetable.storage import SQLiteTimetableStore
from cms_timetable.ui import TimetableWorkspace
from db import check_connection, get_connection, get_db_path, load_env
from question_paper import QuestionPaperGenerator


logger = logging.getLogger(__name__)

MODULES = (
    {
        "key": "timetable",
        "title": "Time Table Generator",
        "category": "SCHEDULING",
        "description": (
            "Build conflict-free weekly class timetables from your subjects, "
            "teachers, and period timings, then export them as HTML."
        ),
        "highlights": ("Weekly Grids", "Teacher Slots", "HTML Export"),
        "cta": "Open Generator",
        "accent": "#4F46E5",
        "accent_hover": "#4338CA",
        "tint": "#E8ECFA",
        "pill_fg": "#3730A3",
        "pill_border": "#C7D2FE",
        "icon": "calendar",
    },
    {
        "key": "question_paper",
        "title": "Exam Paper Generator",
        "category": "EXAMINATIONS",
        "description": (
            "Generate a 40-mark mid-term question paper at Easy, Medium, or "
            "Hard level from topics or lesson PDFs, with optional local AI."
        ),
        "highlights": ("40 Marks", "From PDFs", "Local AI"),
        "cta": "Open Generator",
        "accent": "#0D9488",
        "accent_hover": "#0F766E",
        "tint": "#E2F3F0",
        "pill_fg": "#115E59",
        "pill_border": "#A7E3DC",
        "icon": "document",
    },
    {
        "key": "co_entry",
        "title": "CO's Entry",
        "category": "ACADEMICS",
        "description": "Set up course outcomes and keep academic outcome details organized.",
        "highlights": ("Course Outcomes", "Academic Setup"),
        "cta": "Open Module",
        "accent": "#7C3AED",
        "accent_hover": "#6D28D9",
        "tint": "#F0EAFE",
        "pill_fg": "#5B21B6",
        "pill_border": "#DDD0FC",
        "icon": "people",
    },
    {
        "key": "admission",
        "title": "Admission",
        "category": "STUDENT SERVICES",
        "description": "Manage admission details and student intake records.",
        "highlights": ("Student Intake", "Records"),
        "cta": "Open Module",
        "accent": "#0284C7",
        "accent_hover": "#0369A1",
        "tint": "#E0F2FE",
        "pill_fg": "#075985",
        "pill_border": "#BAE6FD",
        "icon": "admission",
    },
    {
        "key": "semester_marks",
        "title": "Semester Marks Entry",
        "category": "ASSESSMENTS",
        "description": "Enter and organize student marks for semester assessments.",
        "highlights": ("Semester Results", "Marks"),
        "cta": "Open Module",
        "accent": "#D97706",
        "accent_hover": "#B45309",
        "tint": "#FEF3C7",
        "pill_fg": "#92400E",
        "pill_border": "#FDE68A",
        "icon": "marks",
    },
    {
        "key": "attendance",
        "title": "Attendance",
        "category": "STUDENT SERVICES",
        "description": "Track and review student attendance records.",
        "highlights": ("Class Records", "Attendance"),
        "cta": "Open Module",
        "accent": "#059669",
        "accent_hover": "#047857",
        "tint": "#D1FAE5",
        "pill_fg": "#065F46",
        "pill_border": "#A7F3D0",
        "icon": "attendance",
    },
)

MODULE_BY_KEY = {module["key"]: module for module in MODULES}

COLORS = {
    "background": "#EDF2F8",
    "bar": "#172337",
    "bar_text": "#F8FAFC",
    "bar_muted": "#BAC7D8",
    "statusbar": "#E8EEF6",
    "surface": "#FFFFFF",
    "surface_hover": "#FFFFFF",
    "chip": "#EDF2F8",
    "text": "#1E293B",
    "text_secondary": "#526075",
    "muted": "#64748B",
    "border": "#D2DCE9",
    "divider": "#E0E7F0",
    "shadow": "#D5DFEC",
    "eyebrow_bg": "#DEE6FC",
    "eyebrow_fg": "#3730A3",
    "eyebrow_border": "#C7D2FE",
    "primary": "#4F46E5",
    "success": "#059669",
    "warning": "#D97706",
}


def enable_windows_dpi_awareness() -> None:
    """Keep fonts and borders sharp on high-DPI Windows displays."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass


def draw_rounded_rect(
    canvas: tk.Canvas,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    radius: float,
    **kwargs,
) -> int:
    """Draw a smooth rounded rectangle on a Tk Canvas."""
    r = min(radius, max((x2 - x1) / 2, 0), max((y2 - y1) / 2, 0))
    points = (
        x1 + r, y1, x1 + r, y1,
        x2 - r, y1, x2 - r, y1,
        x2, y1, x2, y1 + r, x2, y1 + r,
        x2, y2 - r, x2, y2 - r,
        x2, y2, x2 - r, y2, x2 - r, y2,
        x1 + r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r, x1, y2 - r,
        x1, y1 + r, x1, y1 + r,
        x1, y1,
    )
    return canvas.create_polygon(points, smooth=True, splinesteps=32, **kwargs)


def draw_module_icon(canvas: tk.Canvas, kind: str, accent: str, tint: str, outer_bg: str = COLORS["surface"]) -> None:
    """Draw a crisp geometric icon inside a rounded tinted badge."""
    canvas.configure(bg=outer_bg, highlightthickness=0, bd=0)
    size = int(canvas["width"])
    draw_rounded_rect(canvas, 0, 0, size - 1, size - 1, 12, fill=tint, outline="")
    cx, cy = size / 2, size / 2
    if kind == "calendar":
        canvas.create_rectangle(cx - 10, cy - 8, cx + 10, cy + 10, outline=accent, width=2)
        canvas.create_line(cx - 10, cy - 2, cx + 10, cy - 2, fill=accent, width=2)
        canvas.create_line(cx - 5, cy - 11, cx - 5, cy - 6, fill=accent, width=2)
        canvas.create_line(cx + 5, cy - 11, cx + 5, cy - 6, fill=accent, width=2)
        canvas.create_line(cx - 3, cy - 2, cx - 3, cy + 10, fill=accent, width=1)
        canvas.create_line(cx + 3, cy - 2, cx + 3, cy + 10, fill=accent, width=1)
        canvas.create_line(cx - 10, cy + 4, cx + 10, cy + 4, fill=accent, width=1)
    elif kind == "people":
        canvas.create_oval(cx - 10, cy - 10, cx - 2, cy - 2, outline=accent, width=2)
        canvas.create_oval(cx + 2, cy - 10, cx + 10, cy - 2, outline=accent, width=2)
        canvas.create_arc(
            cx - 13, cy - 3, cx + 1, cy + 11,
            start=0, extent=180, style="arc", outline=accent, width=2,
        )
        canvas.create_arc(
            cx - 1, cy - 3, cx + 13, cy + 11,
            start=0, extent=180, style="arc", outline=accent, width=2,
        )
    elif kind == "admission":
        canvas.create_rectangle(cx - 9, cy - 11, cx + 9, cy + 11, outline=accent, width=2)
        canvas.create_line(cx - 5, cy - 5, cx + 5, cy - 5, fill=accent, width=2)
        canvas.create_line(cx - 5, cy, cx + 5, cy, fill=accent, width=2)
        canvas.create_line(cx - 5, cy + 5, cx + 1, cy + 5, fill=accent, width=2)
        canvas.create_line(cx + 5, cy + 2, cx + 5, cy + 10, fill=accent, width=2)
        canvas.create_line(cx + 1, cy + 6, cx + 9, cy + 6, fill=accent, width=2)
    elif kind == "marks":
        canvas.create_rectangle(cx - 10, cy - 11, cx + 10, cy + 11, outline=accent, width=2)
        for offset in (-5, 1, 7):
            canvas.create_line(cx - 6, cy + offset, cx - 4, cy + offset + 2, fill=accent, width=2)
            canvas.create_line(cx - 4, cy + offset + 2, cx - 1, cy + offset - 2, fill=accent, width=2)
            canvas.create_line(cx + 1, cy + offset, cx + 6, cy + offset, fill=accent, width=1)
    elif kind == "attendance":
        canvas.create_oval(cx - 11, cy - 11, cx + 11, cy + 11, outline=accent, width=2)
        canvas.create_line(cx - 6, cy, cx - 1, cy + 5, fill=accent, width=2)
        canvas.create_line(cx - 1, cy + 5, cx + 7, cy - 5, fill=accent, width=2)
    else:
        canvas.create_rectangle(cx - 8, cy - 11, cx + 8, cy + 11, outline=accent, width=2)
        canvas.create_line(cx - 4, cy - 5, cx + 4, cy - 5, fill=accent, width=2)
        canvas.create_line(cx - 4, cy, cx + 4, cy, fill=accent, width=2)
        canvas.create_line(cx - 4, cy + 5, cx + 2, cy + 5, fill=accent, width=2)


class RoundedPill(tk.Canvas):
    """DPI-measured rounded pill label or clickable rounded button."""

    def __init__(
        self,
        master: tk.Misc,
        text: str,
        bg: str,
        fg: str,
        outer_bg: str,
        border: str = "",
        hover_bg: str | None = None,
        command=None,
        padx: int = 11,
        pady: int = 4,
        radius: int = 10,
        font_spec: tuple = ("Segoe UI", 8, "bold"),
    ) -> None:
        self._font = tkfont.Font(
            family=font_spec[0],
            size=font_spec[1],
            weight=font_spec[2] if len(font_spec) > 2 else "normal",
        )
        width = self._font.measure(text) + padx * 2 + 2
        height = self._font.metrics("linespace") + pady * 2 + 2

        super().__init__(
            master,
            width=width,
            height=height,
            bg=outer_bg,
            highlightthickness=0,
            bd=0,
            cursor="hand2" if command else "",
        )
        self._bg = bg
        self._hover_bg = hover_bg or bg
        self._border = border
        self._command = command

        self._shape = draw_rounded_rect(
            self,
            1,
            1,
            width - 2,
            height - 2,
            radius,
            fill=bg,
            outline=border,
            width=1 if border else 0,
        )
        self.create_text(width / 2, height / 2, text=text, fill=fg, font=self._font)

        if command:
            self.bind("<Enter>", lambda _e: self.itemconfigure(self._shape, fill=self._hover_bg))
            self.bind("<Leave>", lambda _e: self.itemconfigure(self._shape, fill=self._bg))
            self.bind("<Button-1>", lambda _e: self._command())


def make_flat_button(
    master: tk.Misc,
    text: str,
    command,
    bg: str,
    fg: str,
    hover_bg: str,
    padx: int = 10,
    pady: int = 3,
    font: tuple = ("Segoe UI", 9, "bold"),
) -> tk.Button:
    """Create a flat text button with hover feedback."""
    btn = tk.Button(
        master,
        text=text,
        command=command,
        bg=bg,
        fg=fg,
        activebackground=hover_bg,
        activeforeground=fg,
        disabledforeground="#94A3B8",
        bd=0,
        relief="flat",
        padx=padx,
        pady=pady,
        font=font,
        cursor="hand2",
    )
    btn.bind("<Enter>", lambda _e: btn.configure(bg=hover_bg) if btn["state"] == "normal" else None)
    btn.bind("<Leave>", lambda _e: btn.configure(bg=bg) if btn["state"] == "normal" else None)
    return btn


class RoundedPanel(tk.Canvas):
    """Canvas container drawing a rounded card with soft elevation around an inner Frame."""

    def __init__(
        self,
        master: tk.Misc,
        radius: int = 18,
        pad: int = 24,
        border_color: str = COLORS["border"],
        hover_border: str | None = None,
        cursor: str = "",
    ) -> None:
        super().__init__(
            master,
            bg=COLORS["background"],
            highlightthickness=0,
            bd=0,
            height=220,
            cursor=cursor,
        )
        self.radius = radius
        self.pad = pad
        self.border_color = border_color
        self.hover_border = hover_border
        self._hovered = False
        self._card_bg = COLORS["surface"]
        self._last_w = 0
        self._last_h = 0

        self.inner = tk.Frame(self, bg=COLORS["surface"])
        self.inner.columnconfigure(0, weight=1)
        self._win_id = self.create_window(pad, pad, window=self.inner, anchor="nw")

        self.bind("<Configure>", self._on_canvas_resize)
        self.inner.bind("<Configure>", self._on_inner_resize)

    def _on_inner_resize(self, event) -> None:
        target_h = event.height + self.pad * 2 + 6
        if target_h != self._last_h:
            self._last_h = target_h
            self.configure(height=target_h)
            self._redraw()

    def _on_canvas_resize(self, event) -> None:
        self._last_w = event.width
        inner_w = max(event.width - self.pad * 2 - 4, 160)
        self.itemconfigure(self._win_id, width=inner_w)
        self._sync_inner_width(inner_w)
        # Keep inner frame stretched vertically so bottom-aligned footers align across row cards.
        inner_h = max(event.height - self.pad * 2 - 6, self.inner.winfo_reqheight())
        if inner_h > 20:
            self.itemconfigure(self._win_id, height=inner_h)
        self._redraw(event.width, max(event.height, self._last_h))

    def _sync_inner_width(self, inner_w: int) -> None:
        """Hook for subclasses that wrap text to the card interior width."""

    def _redraw(self, w: int | None = None, h: int | None = None) -> None:
        width = w if w is not None else max(self._last_w, self.winfo_width())
        height = h if h is not None else max(self._last_h, self.winfo_height())
        if width <= 20 or height <= 20:
            return
        self.delete("card_bg")
        draw_rounded_rect(
            self, 3, 5, width - 1, height - 1, self.radius,
            fill=COLORS["shadow"], outline="", tags="card_bg",
        )
        border = self.hover_border if (self._hovered and self.hover_border) else self.border_color
        draw_rounded_rect(
            self, 1, 1, width - 4, height - 5, self.radius,
            fill=self._card_bg,
            outline=border,
            width=2 if (self._hovered and self.hover_border) else 1,
            tags="card_bg",
        )
        self.tag_lower("card_bg")

    def _set_hover(self, hovered: bool) -> None:
        if self._hovered == hovered:
            return
        self._hovered = hovered
        self._card_bg = COLORS["surface_hover"] if (hovered and self.hover_border) else COLORS["surface"]
        self._on_hover_change(self._card_bg)
        self._redraw()

    def _on_hover_change(self, bg: str) -> None:
        """Hook for subclasses to sync child backgrounds on card hover."""


class ModuleCard(RoundedPanel):
    """Standard-Tkinter dashboard card with rounded corners, pills, and aligned footer."""

    def __init__(self, master: tk.Misc, module: dict, on_open) -> None:
        super().__init__(
            master,
            radius=20,
            pad=24,
            border_color=COLORS["border"],
            hover_border=module["accent"],
            cursor="hand2",
        )
        self.module = module
        self.on_open = on_open
        self._surface_widgets: list[tk.Misc] = []
        body = self.inner
        body.rowconfigure(4, weight=1)
        self._surface_widgets.append(body)

        header = tk.Frame(body, bg=COLORS["surface"])
        header.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        header.columnconfigure(1, weight=1)
        self._surface_widgets.append(header)

        icon_box = tk.Canvas(header, width=48, height=48)
        draw_module_icon(icon_box, module["icon"], module["accent"], module["tint"])
        icon_box.grid(row=0, column=0, sticky="w")
        self._surface_widgets.append(icon_box)

        cat_pill = RoundedPill(
            header,
            text=module["category"],
            bg=module["tint"],
            fg=module["pill_fg"],
            outer_bg=COLORS["surface"],
            border=module["pill_border"],
            padx=11,
            pady=4,
            radius=11,
            font_spec=("Segoe UI", 8, "bold"),
        )
        cat_pill.grid(row=0, column=1, sticky="e", padx=(12, 0))
        self._surface_widgets.append(cat_pill)

        title_lbl = tk.Label(
            body,
            text=module["title"],
            bg=COLORS["surface"],
            fg=COLORS["text"],
            font=("Segoe UI", 15, "bold"),
            anchor="w",
        )
        title_lbl.grid(row=1, column=0, sticky="ew")
        self._surface_widgets.append(title_lbl)

        self.description = tk.Label(
            body,
            text=module["description"],
            bg=COLORS["surface"],
            fg=COLORS["text_secondary"],
            font=("Segoe UI", 10),
            wraplength=420,
            justify="left",
            anchor="nw",
        )
        self.description.grid(row=2, column=0, sticky="ew", pady=(8, 14))
        self._surface_widgets.append(self.description)

        chips = tk.Frame(body, bg=COLORS["surface"])
        chips.grid(row=3, column=0, sticky="w")
        self._surface_widgets.append(chips)
        for index, label in enumerate(module["highlights"]):
            chip = RoundedPill(
                chips,
                text=label,
                bg=COLORS["chip"],
                fg="#334155",
                outer_bg=COLORS["surface"],
                border=COLORS["border"],
                padx=9,
                pady=3,
                radius=8,
                font_spec=("Segoe UI", 8, "bold"),
            )
            chip.grid(row=0, column=index, padx=(0, 7))
            self._surface_widgets.append(chip)

        spacer = tk.Frame(body, bg=COLORS["surface"])
        spacer.grid(row=4, column=0, sticky="nsew")
        self._surface_widgets.append(spacer)

        tk.Frame(body, bg=COLORS["divider"], height=1).grid(
            row=5, column=0, sticky="ew", pady=(16, 14)
        )

        footer = tk.Frame(body, bg=COLORS["surface"])
        footer.grid(row=6, column=0, sticky="ew")
        footer.columnconfigure(0, weight=1)
        self._surface_widgets.append(footer)

        status_lbl = tk.Label(
            footer,
            text=(
                "Ready to open"
                if self.module["key"] in {"timetable", "question_paper"}
                else "Planned workspace"
            ),
            bg=COLORS["surface"],
            fg=COLORS["muted"],
            font=("Segoe UI", 9),
            anchor="w",
        )
        status_lbl.grid(row=0, column=0, sticky="w")
        self._surface_widgets.append(status_lbl)

        cta_btn = RoundedPill(
            footer,
            text=f'{module["cta"]}  \u2192',
            bg=module["accent"],
            fg="#FFFFFF",
            outer_bg=COLORS["surface"],
            hover_bg=module["accent_hover"],
            command=lambda: self.on_open(module["key"]),
            padx=16,
            pady=8,
            radius=10,
            font_spec=("Segoe UI", 9, "bold"),
        )
        cta_btn.grid(row=0, column=1, sticky="e")
        self._surface_widgets.append(cta_btn)

        self._bind_card_interactions(self, exclude={cta_btn})
        cta_btn.bind("<Enter>", lambda _e: self._set_hover(True), add="+")
        cta_btn.bind("<Leave>", self._on_pointer_leave, add="+")

    def _on_hover_change(self, bg: str) -> None:
        for widget in self._surface_widgets:
            widget.configure(bg=bg)

    def _sync_inner_width(self, inner_w: int) -> None:
        if abs(int(self.description.cget("wraplength")) - inner_w) > 2:
            self.description.configure(wraplength=inner_w)

    def _on_pointer_leave(self, _event=None) -> None:
        px, py = self.winfo_pointerxy()
        rx, ry = self.winfo_rootx(), self.winfo_rooty()
        inside = rx <= px <= rx + self.winfo_width() and ry <= py <= ry + self.winfo_height()
        if not inside:
            self._set_hover(False)

    def _bind_card_interactions(self, widget: tk.Misc, exclude: set[tk.Misc]) -> None:
        if widget in exclude:
            return
        widget.bind("<Enter>", lambda _e: self._set_hover(True), add="+")
        widget.bind("<Leave>", self._on_pointer_leave, add="+")
        widget.bind("<Button-1>", lambda _e: self.on_open(self.module["key"]), add="+")
        for child in widget.winfo_children():
            self._bind_card_interactions(child, exclude)


class CMSApp(tk.Tk):
    """Main CMS window with a responsive standard-Tkinter dashboard."""

    def __init__(
        self,
        db_checker=check_connection,
        timetable_service: TimetableService | None = None,
    ) -> None:
        super().__init__()
        self.title("College Management System")
        self.minsize(560, 520)
        self.configure(bg=COLORS["background"])
        screen_width = self.winfo_screenwidth()
        screen_height = self.winfo_screenheight()
        self._center_window(
            max(560, min(screen_width - 48, int(screen_width * 0.9))),
            max(520, min(screen_height - 80, int(screen_height * 0.9))),
        )

        self.active_view = "dashboard"
        self.cards: list[ModuleCard] = []
        self._db_checker = db_checker
        self._db_results: queue.Queue[tuple[bool, str]] = queue.Queue()
        self._db_checking = False
        self._db_poll_job = None
        self._resize_job = None
        self._last_wheel_units = 1
        self._grid_columns = 0
        self.timetable_service = timetable_service or TimetableService()
        self._timetable_sessions: list[ScheduledSession] = (
            self.timetable_service.load_current_timetable()
        )
        self.timetable_workspace: TimetableWorkspace | None = None
        self.question_paper_generator: QuestionPaperGenerator | None = None
        self._module_canvas: tk.Canvas | None = None
        self._module_scrollbar: ttk.Scrollbar | None = None

        self._configure_styles()
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.bind_all(sequence, self._on_mousewheel, add="+")
        self._build_shell()
        self._build_dashboard()
        self.show_dashboard()
        self._db_start_job = self.after(50, self.refresh_db_status)

    def _center_window(self, width: int, height: int) -> None:
        x = max((self.winfo_screenwidth() - width) // 2, 0)
        y = max((self.winfo_screenheight() - height) // 2, 0)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _configure_styles(self) -> None:
        """Apply one consistent, modern widget theme across every module."""
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure(
            "TButton",
            background="#EEF2FF",
            foreground=COLORS["text"],
            font=("Segoe UI", 9, "bold"),
            borderwidth=0,
            relief="flat",
            focusthickness=0,
            padding=(14, 9),
        )
        style.map(
            "TButton",
            background=[("pressed", "#DCE4FF"), ("active", "#E0E7FF"), ("disabled", "#F1F5F9")],
            foreground=[("disabled", "#94A3B8")],
            relief=[("pressed", "flat"), ("!pressed", "flat")],
        )
        style.configure(
            "TEntry",
            fieldbackground="#FFFFFF",
            foreground=COLORS["text"],
            bordercolor=COLORS["border"],
            lightcolor=COLORS["border"],
            darkcolor=COLORS["border"],
            padding=(10, 8),
            font=("Segoe UI", 9),
        )
        style.configure(
            "TCombobox",
            fieldbackground="#FFFFFF",
            background="#FFFFFF",
            foreground=COLORS["text"],
            bordercolor=COLORS["border"],
            lightcolor=COLORS["border"],
            darkcolor=COLORS["border"],
            padding=(9, 7),
            arrowsize=14,
            font=("Segoe UI", 9),
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", "#FFFFFF"), ("disabled", "#F1F5F9")],
            background=[("readonly", "#FFFFFF"), ("active", "#F8FAFC")],
            selectbackground=[("readonly", "#FFFFFF")],
            selectforeground=[("readonly", COLORS["text"])],
        )
        style.configure(
            "TSpinbox",
            fieldbackground="#FFFFFF",
            foreground=COLORS["text"],
            bordercolor=COLORS["border"],
            padding=(9, 7),
            font=("Segoe UI", 9),
        )
        style.configure(
            "Treeview",
            background="#FFFFFF",
            fieldbackground="#FFFFFF",
            foreground=COLORS["text"],
            rowheight=34,
            borderwidth=0,
            font=("Segoe UI", 9),
        )
        style.configure(
            "Treeview.Heading",
            background="#F1F5F9",
            foreground=COLORS["text"],
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padding=(11, 10),
        )
        style.map(
            "Treeview",
            background=[("selected", "#E0E7FF")],
            foreground=[("selected", "#1E293B")],
        )
        style.configure(
            "CMS.Vertical.TScrollbar",
            background="#CBD5E1",
            troughcolor=COLORS["background"],
            bordercolor=COLORS["background"],
            arrowcolor="#475569",
            arrowsize=14,
            width=13,
        )
        style.configure(
            "CMS.Horizontal.TScrollbar",
            background="#CBD5E1",
            troughcolor=COLORS["background"],
            bordercolor=COLORS["background"],
            arrowcolor="#475569",
            arrowsize=14,
            width=13,
        )

    def _build_shell(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        self.topbar = tk.Frame(self, bg=COLORS["bar"], padx=36, pady=12)
        self.topbar.grid(row=0, column=0, sticky="ew")
        self.topbar.columnconfigure(1, weight=1)

        brand_badge = tk.Canvas(
            self.topbar, width=38, height=38, bg=COLORS["bar"], highlightthickness=0, bd=0
        )
        draw_rounded_rect(brand_badge, 0, 0, 37, 37, 10, fill=COLORS["primary"], outline="")
        brand_badge.create_text(
            19, 19, text="C", fill="#FFFFFF", font=("Segoe UI", 14, "bold")
        )
        brand_badge.grid(row=0, column=0, padx=(0, 12))

        brand_text = tk.Frame(self.topbar, bg=COLORS["bar"])
        brand_text.grid(row=0, column=1, sticky="w")
        tk.Label(
            brand_text,
            text="College Management System",
            bg=COLORS["bar"],
            fg=COLORS["bar_text"],
            font=("Segoe UI", 12, "bold"),
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            brand_text,
            text="Academic Operations Suite",
            bg=COLORS["bar"],
            fg=COLORS["bar_muted"],
            font=("Segoe UI", 9),
            anchor="w",
        ).pack(anchor="w")

        tk.Frame(self, bg=COLORS["border"], height=1).grid(row=1, column=0, sticky="ew")

        self.content = tk.Frame(self, bg=COLORS["background"])
        self.content.grid(row=2, column=0, sticky="nsew")
        self.content.columnconfigure(0, weight=1)
        self.content.rowconfigure(0, weight=1)

        tk.Frame(self, bg=COLORS["border"], height=1).grid(row=3, column=0, sticky="ew")

        self.statusbar = tk.Frame(self, bg=COLORS["statusbar"], padx=36, pady=8)
        self.statusbar.grid(row=4, column=0, sticky="ew")
        self.statusbar.columnconfigure(1, weight=1)

        self.db_dot = tk.Label(
            self.statusbar,
            text="\u25cf",
            bg=COLORS["statusbar"],
            fg="#94A3B8",
            font=("Segoe UI", 9),
        )
        self.db_dot.grid(row=0, column=0, padx=(0, 8))

        self.db_status_label = tk.Label(
            self.statusbar,
            text="SQLite: Checking...",
            bg=COLORS["statusbar"],
            fg=COLORS["muted"],
            font=("Segoe UI", 9),
            anchor="w",
        )
        self.db_status_label.grid(row=0, column=1, sticky="ew")

        self.db_retry_btn = make_flat_button(
            self.statusbar,
            text="Reconnect",
            command=self.refresh_db_status,
            bg=COLORS["statusbar"],
            fg=COLORS["primary"],
            hover_bg="#D6DFEA",
        )
        self.db_retry_btn.grid(row=0, column=2, padx=(12, 0))

    def _build_dashboard(self) -> None:
        self.dashboard = tk.Frame(self.content, bg=COLORS["background"])
        self.dashboard.columnconfigure(0, weight=1)
        self.dashboard.rowconfigure(0, weight=1)

        canvas = tk.Canvas(
            self.dashboard,
            background=COLORS["background"],
            highlightthickness=0,
            bd=0,
        )
        self.scrollbar = ttk.Scrollbar(
            self.dashboard,
            orient="vertical",
            command=canvas.yview,
            style="CMS.Vertical.TScrollbar",
        )
        canvas.configure(yscrollcommand=self.scrollbar.set)
        canvas.grid(row=0, column=0, sticky="nsew")

        self.dashboard_canvas = canvas
        viewport = tk.Frame(canvas, bg=COLORS["background"], padx=40, pady=26)
        viewport.columnconfigure(0, weight=1)
        self._dashboard_window = canvas.create_window((0, 0), window=viewport, anchor="n")
        self._viewport = viewport

        body = tk.Frame(viewport, bg=COLORS["background"])
        body.grid(row=0, column=0, sticky="ew")
        body.columnconfigure(0, weight=1)
        self._dashboard_body = body

        viewport.bind("<Configure>", lambda _e: self._update_scroll_region())
        canvas.bind("<Configure>", self._on_canvas_configure)
        RoundedPill(
            body,
            text="ACADEMIC DASHBOARD",
            bg=COLORS["eyebrow_bg"],
            fg=COLORS["eyebrow_fg"],
            outer_bg=COLORS["background"],
            border=COLORS["eyebrow_border"],
            padx=11,
            pady=4,
            radius=10,
            font_spec=("Segoe UI", 8, "bold"),
        ).grid(row=0, column=0, sticky="w")

        tk.Label(
            body,
            text="Choose a workspace to begin",
            bg=COLORS["background"],
            fg=COLORS["text"],
            font=("Segoe UI", 21, "bold"),
            anchor="w",
        ).grid(row=1, column=0, sticky="w", pady=(10, 4))

        tk.Label(
            body,
            text="Select a module below to open its workspace.",
            bg=COLORS["background"],
            fg=COLORS["text_secondary"],
            font=("Segoe UI", 10),
            anchor="w",
        ).grid(row=2, column=0, sticky="w", pady=(0, 20))

        tk.Label(
            body,
            text="WORKSPACE MODULES",
            bg=COLORS["background"],
            fg=COLORS["muted"],
            font=("Segoe UI", 8, "bold"),
            anchor="w",
        ).grid(row=3, column=0, sticky="w", pady=(0, 10))

        self.cards_container = tk.Frame(body, bg=COLORS["background"])
        self.cards_container.grid(row=4, column=0, sticky="ew")

        for module in MODULES:
            self.cards.append(ModuleCard(self.cards_container, module, self.open_module))

        self._reflow_cards(1160)
        self.bind("<Configure>", self._on_window_resize)

    def _update_scroll_region(self) -> None:
        bbox = self.dashboard_canvas.bbox("all")
        if not bbox:
            return
        self.dashboard_canvas.configure(scrollregion=bbox)
        needs_scroll = (bbox[3] - bbox[1]) > (self.dashboard_canvas.winfo_height() + 4)
        if needs_scroll and not self.scrollbar.winfo_ismapped():
            self.scrollbar.grid(row=0, column=1, sticky="ns")
        elif not needs_scroll and self.scrollbar.winfo_ismapped():
            self.scrollbar.grid_forget()

    def _on_mousewheel(self, event) -> str | None:
        if getattr(event, "num", None) == 4:
            units = -1
        elif getattr(event, "num", None) == 5:
            units = 1
        else:
            delta = getattr(event, "delta", 0) or 0
            units = -int(delta / 120) if delta else self._last_wheel_units
            if delta and not units:
                units = -1 if delta > 0 else 1
        self._last_wheel_units = units

        if event.widget.winfo_class() == "Text":
            first, last = event.widget.yview()
            if units < 0 and first > 0 or units > 0 and last < 1:
                event.widget.yview_scroll(units, "units")
                return "break"

        if self.active_view == "dashboard":
            canvas = self.dashboard_canvas
        elif self.active_view == "timetable":
            workspace = self.timetable_workspace
            return workspace._on_page_mousewheel(event) if workspace is not None else None
        else:
            canvas = self._module_canvas

        if canvas is None:
            return None
        first, last = canvas.yview()
        if units < 0 and first <= 0 or units > 0 and last >= 1:
            return None
        canvas.yview_scroll(units, "units")
        return "break"

    def _bind_module_mousewheel(self, widget: tk.Misc) -> None:
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            widget.bind(sequence, self._on_mousewheel, add="+")
        for child in widget.winfo_children():
            self._bind_module_mousewheel(child)

    def _update_module_scroll_region(self) -> None:
        if self._module_canvas is None or self._module_scrollbar is None:
            return
        bbox = self._module_canvas.bbox("all")
        if not bbox:
            return
        self._module_canvas.configure(scrollregion=bbox)
        needs_scroll = (bbox[3] - bbox[1]) > (self._module_canvas.winfo_height() + 4)
        if needs_scroll and not self._module_scrollbar.winfo_ismapped():
            self._module_scrollbar.grid(row=0, column=1, sticky="ns")
        elif not needs_scroll and self._module_scrollbar.winfo_ismapped():
            self._module_scrollbar.grid_forget()

    def _on_module_canvas_configure(self, event) -> None:
        if self._module_canvas is None:
            return
        self._module_canvas.coords(self._module_window, event.width // 2, 0)
        self._module_canvas.itemconfigure(self._module_window, width=event.width)
        self._update_module_scroll_region()

    def _on_canvas_configure(self, event) -> None:
        self.dashboard_canvas.coords(self._dashboard_window, event.width // 2, 0)
        self.dashboard_canvas.itemconfigure(self._dashboard_window, width=event.width)
        self._update_scroll_region()

    def _on_window_resize(self, event) -> None:
        if event.widget is not self:
            return
        if self._resize_job is not None:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(60, self._reflow_cards)

    def _reflow_cards(self, width: int | None = None) -> None:
        self._resize_job = None
        if not self.winfo_exists():
            return
        w = width if width is not None else self.winfo_width()
        if w < 760:
            columns = 1
        elif len(self.cards) >= 3 and w >= 1080:
            columns = 3
        else:
            columns = 2

        if columns == self._grid_columns:
            return

        self._grid_columns = columns
        for col in range(3):
            self.cards_container.columnconfigure(col, weight=0, uniform="")

        for index, card in enumerate(self.cards):
            card.grid_forget()
            col = index % columns
            row = index // columns
            left_pad = 0 if col == 0 else 10
            right_pad = 0 if col == columns - 1 else 10
            card.grid(
                row=row,
                column=col,
                sticky="nsew",
                padx=(left_pad, right_pad),
                pady=(0, 16),
            )

        for col in range(columns):
            self.cards_container.columnconfigure(col, weight=1, uniform="module_cards")

    def _clear_content(self) -> None:
        self.timetable_workspace = None
        self.question_paper_generator = None
        self._module_canvas = None
        self._module_scrollbar = None
        for child in self.content.winfo_children():
            if child is self.dashboard:
                child.grid_forget()
            else:
                child.destroy()

    def _save_timetable_sessions(self, sessions: list[ScheduledSession]) -> None:
        self._timetable_sessions = list(sessions)
        self.timetable_service.save_current_timetable(self._timetable_sessions)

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

        if key == "timetable":
            page = tk.Frame(self.content, bg=COLORS["background"], padx=22, pady=14)
            page.grid(row=0, column=0, sticky="nsew")
            page.columnconfigure(0, weight=1)
            page.rowconfigure(1, weight=1)

            RoundedPill(
                page,
                text="\u2190  Back to Dashboard",
                bg=COLORS["surface"],
                fg=COLORS["text"],
                outer_bg=COLORS["background"],
                border="#CBD5E1",
                hover_bg=COLORS["chip"],
                command=self.show_dashboard,
                padx=14,
                pady=7,
                radius=10,
                font_spec=("Segoe UI", 9, "bold"),
            ).grid(row=0, column=0, sticky="w", pady=(0, 10))

            self.timetable_workspace = TimetableWorkspace(
                page,
                service=self.timetable_service,
                colors=COLORS,
                pill_cls=RoundedPill,
                panel_cls=RoundedPanel,
                on_back=self.show_dashboard,
                initial_sessions=self._timetable_sessions,
                on_sessions_change=self._save_timetable_sessions,
            )
            self.timetable_workspace.grid(row=1, column=0, sticky="nsew")
            return

        page = tk.Frame(self.content, bg=COLORS["background"])
        page.grid(row=0, column=0, sticky="nsew")
        page.columnconfigure(0, weight=1)
        page.rowconfigure(0, weight=1)

        canvas = tk.Canvas(
            page,
            background=COLORS["background"],
            highlightthickness=0,
            bd=0,
        )
        scrollbar = ttk.Scrollbar(
            page,
            orient="vertical",
            command=canvas.yview,
            style="CMS.Vertical.TScrollbar",
        )
        canvas.configure(yscrollcommand=scrollbar.set)
        for widget in (page, canvas):
            for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                widget.bind(sequence, self._on_mousewheel, add="+")
        canvas.grid(row=0, column=0, sticky="nsew")
        self._module_canvas = canvas
        self._module_scrollbar = scrollbar

        viewport = tk.Frame(canvas, bg=COLORS["background"], padx=30, pady=24)
        viewport.columnconfigure(0, weight=1)
        self._module_window = canvas.create_window((0, 0), window=viewport, anchor="n")
        viewport.bind("<Configure>", lambda _event: self._update_module_scroll_region())
        canvas.bind("<Configure>", self._on_module_canvas_configure)

        wrapper = tk.Frame(viewport, bg=COLORS["background"])
        wrapper.grid(row=0, column=0, sticky="ew")
        wrapper.columnconfigure(0, weight=1)

        RoundedPill(
            wrapper,
            text="\u2190  Back to Dashboard",
            bg=COLORS["surface"],
            fg=COLORS["text"],
            outer_bg=COLORS["background"],
            border="#CBD5E1",
            hover_bg=COLORS["chip"],
            command=self.show_dashboard,
            padx=14,
            pady=7,
            radius=10,
            font_spec=("Segoe UI", 9, "bold"),
        ).grid(row=1, column=0, sticky="w", pady=(0, 20))

        if key == "question_paper":
            self.question_paper_generator = QuestionPaperGenerator(wrapper)
            self.question_paper_generator.grid(row=2, column=0, sticky="ew")
            self._bind_module_mousewheel(self.question_paper_generator)
            return

        card_panel = RoundedPanel(wrapper, radius=20, pad=34)
        card_panel.grid(row=2, column=0, sticky="ew")
        panel = card_panel.inner

        top = tk.Frame(panel, bg=COLORS["surface"])
        top.grid(row=0, column=0, sticky="w", pady=(0, 18))

        icon_box = tk.Canvas(top, width=46, height=46)
        draw_module_icon(icon_box, module["icon"], module["accent"], module["tint"])
        icon_box.pack(side="left", padx=(0, 12))

        RoundedPill(
            top,
            text=f'{module["category"]}  \u2022  NOT IMPLEMENTED YET',
            bg=module["tint"],
            fg=module["pill_fg"],
            outer_bg=COLORS["surface"],
            border=module["pill_border"],
            padx=12,
            pady=5,
            radius=11,
            font_spec=("Segoe UI", 8, "bold"),
        ).pack(side="left")

        tk.Label(
            panel,
            text=module["title"],
            bg=COLORS["surface"],
            fg=COLORS["text"],
            font=("Segoe UI", 20, "bold"),
            anchor="w",
        ).grid(row=1, column=0, sticky="w")

        tk.Label(
            panel,
            text=module["description"],
            bg=COLORS["surface"],
            fg=COLORS["text_secondary"],
            font=("Segoe UI", 11),
            wraplength=700,
            justify="left",
            anchor="w",
        ).grid(row=2, column=0, sticky="w", pady=(8, 24))

        notice = tk.Frame(panel, bg=module["tint"], padx=16, pady=13)
        notice.grid(row=3, column=0, sticky="ew", pady=(0, 22))
        notice.columnconfigure(1, weight=1)
        status_dot = tk.Canvas(
            notice,
            width=10,
            height=10,
            bg=module["tint"],
            highlightthickness=0,
            bd=0,
        )
        status_dot.grid(row=0, column=0, rowspan=2, padx=(0, 12))
        status_dot.create_oval(1, 1, 9, 9, fill=module["accent"], outline="")
        tk.Label(
            notice,
            text="This workspace is planned",
            bg=module["tint"],
            fg=module["pill_fg"],
            font=("Segoe UI", 10, "bold"),
            anchor="w",
        ).grid(row=0, column=1, sticky="w")
        tk.Label(
            notice,
            text="It will be available when this workflow is implemented.",
            bg=module["tint"],
            fg=COLORS["text_secondary"],
            font=("Segoe UI", 9),
            anchor="w",
        ).grid(row=1, column=1, sticky="w", pady=(2, 0))

        RoundedPill(
            panel,
            text="Return to Dashboard",
            bg=module["accent"],
            fg="#FFFFFF",
            outer_bg=COLORS["surface"],
            hover_bg=module["accent_hover"],
            command=self.show_dashboard,
            padx=18,
            pady=9,
            radius=10,
            font_spec=("Segoe UI", 10, "bold"),
        ).grid(row=4, column=0, sticky="w")

    def refresh_db_status(self) -> None:
        """Check the SQLite database in a worker thread without freezing the window."""
        self._db_start_job = None
        if self._db_checking or not self.winfo_exists():
            return

        self._db_checking = True
        self.db_dot.configure(fg="#94A3B8")
        self.db_status_label.configure(text="SQLite: Checking...")
        self.db_retry_btn.configure(state="disabled")

        checker = self._db_checker
        results_q = self._db_results

        def worker() -> None:
            try:
                result = checker()
            except Exception as exc:
                result = (False, f"Connection check failed: {exc}")
            results_q.put(result)

        threading.Thread(target=worker, daemon=True).start()
        self._db_poll_job = self.after(100, self._poll_db_status)

    def _poll_db_status(self) -> None:
        self._db_poll_job = None
        if not self.winfo_exists():
            return
        try:
            ok, message = self._db_results.get_nowait()
        except queue.Empty:
            self._db_poll_job = self.after(100, self._poll_db_status)
            return

        self._db_checking = False
        self.db_retry_btn.configure(state="normal")
        self.db_dot.configure(fg=COLORS["success"] if ok else COLORS["warning"])
        self.db_status_label.configure(text=f"SQLite: {message}")

    def destroy(self) -> None:
        # Make sure queued timetable saves reach the database before the app exits.
        try:
            self.timetable_service.flush()
        except Exception:
            logger.exception("Could not finish saving timetable data.")
        for job_attr in ("_db_start_job", "_db_poll_job", "_resize_job"):
            job = getattr(self, job_attr, None)
            if job is not None:
                try:
                    self.after_cancel(job)
                except tk.TclError:
                    pass
                setattr(self, job_attr, None)
        super().destroy()

    def on_escape(self, _event=None) -> None:
        if self.active_view != "dashboard":
            self.show_dashboard()


def build_timetable_service() -> TimetableService:
    """Save timetable data in a local SQLite file (cms.db next to the app).

    If the database cannot be opened, fall back to the in-memory service (nothing
    is saved), so the app still starts.
    """
    load_env()
    try:
        store = SQLiteTimetableStore(lambda: get_connection(connect_timeout=3))
        store.ensure_schema()
    except Exception:
        logger.exception("Could not prepare the SQLite database; timetable data will not be saved.")
        return TimetableService()
    logger.info("Timetable data is saved in SQLite (%s).", get_db_path())
    return TimetableService(store=store)


def _configure_logging() -> None:
    """Write warnings and errors to cms.log next to the app (the .exe has no console)."""
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
    else:
        base = Path(__file__).resolve().parent
    try:
        logging.basicConfig(
            filename=base / "cms.log",
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        )
    except OSError:
        pass


def main() -> None:
    _configure_logging()
    enable_windows_dpi_awareness()
    app = CMSApp(timetable_service=build_timetable_service())
    app.bind("<Escape>", app.on_escape)
    app.mainloop()


if __name__ == "__main__":
    main()
