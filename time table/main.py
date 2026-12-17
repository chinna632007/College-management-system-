"""College Timetable Generator desktop application using standard Tkinter."""

from __future__ import annotations

import ctypes
import sys
import tkinter as tk
from tkinter import font as tkfont

from cms_timetable.service import TimetableService
from cms_timetable.ui import TimetableWorkspace


COLORS = {
    "background": "#E8ECF3",
    "bar": "#F4F6FA",
    "surface": "#F7F9FC",
    "surface_hover": "#FCFDFE",
    "chip": "#EDF1F7",
    "text": "#1E293B",
    "text_secondary": "#526075",
    "muted": "#64748B",
    "border": "#D6DFEC",
    "divider": "#E2E8F0",
    "shadow": "#DCE3EE",
    "eyebrow_bg": "#E2E7F7",
    "eyebrow_fg": "#3730A3",
    "eyebrow_border": "#C7D2FE",
    "primary": "#4F46E5",
    "accent_cyan": "#4F46E5",
    "gold": "#D97706",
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
            height=120,
            cursor=cursor,
        )
        self.radius = radius
        self.pad = pad
        self.border_color = border_color
        self.hover_border = hover_border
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
        inner_h = max(event.height - self.pad * 2 - 6, self.inner.winfo_reqheight())
        if inner_h > 20:
            self.itemconfigure(self._win_id, height=inner_h)
        self._redraw(event.width, max(event.height, self._last_h))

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
        draw_rounded_rect(
            self, 1, 1, width - 4, height - 5, self.radius,
            fill=self._card_bg,
            outline=self.border_color,
            width=1,
            tags="card_bg",
        )
        self.tag_lower("card_bg")


class TimetableApp(tk.Tk):
    """Standalone Tkinter window opening directly into the Timetable Generator."""

    def __init__(self, timetable_service: TimetableService | None = None) -> None:
        super().__init__()
        self.title("College Timetable Studio")
        self.geometry("1200x800")
        self.minsize(820, 620)
        self.configure(bg=COLORS["background"])
        self._center_window(1200, 800)

        self._timetable_service = timetable_service or TimetableService()
        self._build_shell()

        self.workspace = TimetableWorkspace(
            self.content,
            service=self._timetable_service,
            colors=COLORS,
            pill_cls=RoundedPill,
            panel_cls=RoundedPanel,
        )
        self.workspace.grid(row=0, column=0, sticky="nsew", padx=22, pady=14)

    def _center_window(self, width: int, height: int) -> None:
        x = max((self.winfo_screenwidth() - width) // 2, 0)
        y = max((self.winfo_screenheight() - height) // 2, 0)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _build_shell(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        self.topbar = tk.Frame(self, bg=COLORS["bar"], padx=28, pady=12)
        self.topbar.grid(row=0, column=0, sticky="ew")
        self.topbar.columnconfigure(1, weight=1)

        brand_badge = tk.Canvas(
            self.topbar, width=38, height=38, bg=COLORS["bar"], highlightthickness=0, bd=0
        )
        draw_rounded_rect(brand_badge, 1, 1, 36, 36, 11, fill=COLORS["primary"], outline="")
        brand_badge.create_text(
            19, 19, text="T", fill="#FFFFFF", font=("Segoe UI", 14, "bold")
        )
        brand_badge.grid(row=0, column=0, padx=(0, 12))

        brand_text = tk.Frame(self.topbar, bg=COLORS["bar"])
        brand_text.grid(row=0, column=1, sticky="w")
        tk.Label(
            brand_text,
            text="College Timetable Generator",
            bg=COLORS["bar"],
            fg=COLORS["text"],
            font=("Segoe UI", 12, "bold"),
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            brand_text,
            text="Automated Conflict-Free Academic Scheduling",
            bg=COLORS["bar"],
            fg=COLORS["muted"],
            font=("Segoe UI", 9),
            anchor="w",
        ).pack(anchor="w")

        tk.Frame(self, bg=COLORS["border"], height=1).grid(row=1, column=0, sticky="ew")

        self.content = tk.Frame(self, bg=COLORS["background"])
        self.content.grid(row=2, column=0, sticky="nsew")
        self.content.columnconfigure(0, weight=1)
        self.content.rowconfigure(0, weight=1)

        tk.Frame(self, bg=COLORS["border"], height=1).grid(row=3, column=0, sticky="ew")

        self.statusbar = tk.Frame(self, bg=COLORS["bar"], padx=28, pady=8)
        self.statusbar.grid(row=4, column=0, sticky="ew")
        tk.Label(
            self.statusbar,
            text="\u25cf",
            bg=COLORS["bar"],
            fg=COLORS["success"],
            font=("Segoe UI", 9),
        ).pack(side="left", padx=(0, 8))
        tk.Label(
            self.statusbar,
            text="Ready  \u2022  In-memory college dataset loaded",
            bg=COLORS["bar"],
            fg=COLORS["text_secondary"],
            font=("Segoe UI", 9),
        ).pack(side="left")


def main() -> None:
    enable_windows_dpi_awareness()
    app = TimetableApp()
    app.mainloop()


if __name__ == "__main__":
    main()
