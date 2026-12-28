"""PySide6 desktop interface for the College Management System."""

from __future__ import annotations

import logging
import html
import re
import sys
import threading
from datetime import time
from pathlib import Path

from PySide6.QtCore import (
    QObject,
    QRunnable,
    QThreadPool,
    QTimer,
    Qt,
    Signal,
    QSize,
    QMarginsF,
)
from PySide6.QtGui import (
    QAction,
    QFont,
    QColor,
    QIcon,
    QPageLayout,
    QPageSize,
    QPdfWriter,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QTextDocument,
)
from PySide6.QtWidgets import (
    QApplication, QAbstractSpinBox, QCheckBox, QComboBox, QFileDialog, QFormLayout, QFrame,
    QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox,
    QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QStackedWidget,
    QTextBrowser,
    QTabWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
    QHeaderView, QSizePolicy, QAbstractItemView, QProgressBar, QStyle,
    QStyleOptionComboBox, QStyleOptionSpinBox,
    QGraphicsDropShadowEffect,
)

from timetable.models import ScheduledSession
from timetable.service import TimetableService
from timetable.storage import SQLiteTimetableStore
from db import check_connection, get_connection, get_db_path, load_env
from question_paper import (
    list_master_subjects,
    list_subject_chapters,
    produce_paper,
)

log = logging.getLogger(__name__)

BG = "#EEF3F8"
SURFACE = "#FFFFFF"
INK = "#1D2B42"
MUTED = "#66768B"
LINE = "#D8E1EC"
NAV = "#142239"
NAV_MUTED = "#A9B7CC"
BLUE = "#4263EB"
BLUE_DARK = "#3152D8"
GREEN = "#0F9B76"
RED = "#C74657"

MODULES = [
    ("dashboard", "Overview", "home"),
    ("timetable", "Timetable", "calendar"),
    ("question_paper", "Exam papers", "document"),
    ("co_entry", "CO Marks Entry", "target"),
    ("admission", "Admissions", "user-plus"),
    ("semester_marks", "Semester marks", "chart"),
    ("attendance", "Attendance", "calendar-check"),
]


def make_icon(name: str, color: str, size: int = 22) -> QIcon:
    """Draw a small, crisp line icon for buttons and navigation."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(QPen(QColor(color), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    painter.setBrush(Qt.NoBrush)

    if name == "home":
        path = QPainterPath()
        path.moveTo(3, 11)
        path.lineTo(12, 4)
        path.lineTo(21, 11)
        path.lineTo(18, 11)
        path.lineTo(18, 20)
        path.lineTo(13.5, 20)
        path.lineTo(13.5, 14)
        path.lineTo(10.5, 14)
        path.lineTo(10.5, 20)
        path.lineTo(6, 20)
        path.lineTo(6, 11)
        path.closeSubpath()
        painter.drawPath(path)
    elif name in {"calendar", "calendar-check"}:
        painter.drawRoundedRect(4, 5, 16, 15, 3, 3)
        painter.drawLine(4, 9, 20, 9)
        painter.drawLine(8, 3, 8, 7)
        painter.drawLine(16, 3, 16, 7)
        if name == "calendar-check":
            painter.drawLine(8, 14, 10.5, 16.5)
            painter.drawLine(10.5, 16.5, 16, 11.5)
        else:
            painter.drawLine(8, 12, 8, 13)
            painter.drawLine(12, 12, 12, 13)
            painter.drawLine(16, 12, 16, 13)
            painter.drawLine(8, 16, 8, 17)
            painter.drawLine(12, 16, 12, 17)
    elif name in {"document", "pdf", "export"}:
        path = QPainterPath()
        path.moveTo(6, 3)
        path.lineTo(14, 3)
        path.lineTo(19, 8)
        path.lineTo(19, 20)
        path.lineTo(6, 20)
        path.closeSubpath()
        painter.drawPath(path)
        painter.drawLine(14, 3, 14, 8)
        painter.drawLine(14, 8, 19, 8)
        if name == "export":
            painter.drawLine(9, 15, 9, 10)
            painter.drawLine(6.5, 12.5, 9, 10)
            painter.drawLine(9, 10, 11.5, 12.5)
        elif name == "pdf":
            painter.drawLine(8, 12, 16, 12)
            painter.drawLine(8, 15, 14, 15)
    elif name == "target":
        painter.drawEllipse(4, 4, 16, 16)
        painter.drawEllipse(8, 8, 8, 8)
        painter.drawEllipse(11, 11, 2, 2)
    elif name == "user-plus":
        painter.drawEllipse(5, 4, 8, 8)
        path = QPainterPath()
        path.moveTo(3, 20)
        path.cubicTo(3, 15, 7, 13, 10, 13)
        path.cubicTo(12, 13, 14, 14, 15, 16)
        painter.drawPath(path)
        painter.drawLine(18, 12, 18, 20)
        painter.drawLine(14, 16, 22, 16)
    elif name == "chart":
        painter.drawLine(4, 20, 20, 20)
        painter.drawLine(5, 18, 5, 13)
        painter.drawLine(10, 18, 10, 8)
        painter.drawLine(15, 18, 15, 11)
        painter.drawLine(20, 18, 20, 4)
    elif name == "plus":
        painter.drawLine(12, 5, 12, 19)
        painter.drawLine(5, 12, 19, 12)
    elif name == "trash":
        painter.drawLine(5, 7, 19, 7)
        painter.drawLine(9, 4, 15, 4)
        painter.drawRoundedRect(7, 8, 10, 12, 2, 2)
        painter.drawLine(10, 11, 10, 17)
        painter.drawLine(14, 11, 14, 17)
    elif name == "check":
        painter.drawLine(4, 12, 10, 18)
        painter.drawLine(10, 18, 20, 6)
    elif name == "arrow-right":
        painter.drawLine(4, 12, 19, 12)
        painter.drawLine(13, 6, 19, 12)
        painter.drawLine(19, 12, 13, 18)
    elif name == "refresh":
        painter.drawArc(4, 4, 16, 16, 35 * 16, 295 * 16)
        painter.drawLine(17, 4, 20, 4)
        painter.drawLine(20, 4, 20, 8)
    elif name == "sparkle":
        painter.drawLine(12, 3, 12, 15)
        painter.drawLine(6, 9, 18, 9)
        painter.drawLine(17, 15, 17, 21)
        painter.drawLine(14, 18, 20, 18)
    elif name == "book":
        painter.drawRoundedRect(3, 4, 18, 16, 2, 2)
        painter.drawLine(12, 5, 12, 19)
        painter.drawLine(6, 8, 10, 8)
        painter.drawLine(14, 8, 18, 8)
        painter.drawLine(6, 12, 10, 12)
        painter.drawLine(14, 12, 18, 12)
    elif name == "clock":
        painter.drawEllipse(4, 4, 16, 16)
        painter.drawLine(12, 7, 12, 12)
        painter.drawLine(12, 12, 16, 14)
    else:
        painter.end()
        raise ValueError(f"Unknown icon name: {name}")

    painter.end()
    return QIcon(pixmap)


def build_timetable_service() -> TimetableService:
    load_env()
    try:
        store = SQLiteTimetableStore(lambda: get_connection(connect_timeout=3))
        store.ensure_schema()
        log.info("Timetable data is saved in SQLite (%s).", get_db_path())
        return TimetableService(store=store)
    except Exception:
        log.exception("Could not prepare SQLite; using in-memory timetable storage.")
        return TimetableService()


def card(parent: QWidget, title: str | None = None) -> tuple[QFrame, QVBoxLayout]:
    panel = QFrame(parent)
    panel.setObjectName("Card")
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(20, 18, 20, 18)
    layout.setSpacing(10)
    if title:
        heading = QLabel(title)
        heading.setObjectName("CardTitle")
        layout.addWidget(heading)
    return panel, layout


def heading(title: str, subtitle: str) -> QWidget:
    w = QWidget()
    box = QVBoxLayout(w)
    box.setContentsMargins(0, 0, 0, 4)
    box.setSpacing(4)
    h = QLabel(title)
    h.setObjectName("PageTitle")
    s = QLabel(subtitle)
    s.setObjectName("PageSubtitle")
    s.setWordWrap(True)
    box.addWidget(h)
    box.addWidget(s)
    return w


def make_button(
    label: str,
    primary: bool = False,
    icon_name: str | None = None,
) -> QPushButton:
    b = QPushButton(label)
    b.setObjectName("ActionButton")
    b.setAccessibleName(label)
    b.setToolTip(label)
    b.setCursor(Qt.PointingHandCursor)
    b.setProperty("primary", primary)
    if icon_name:
        icon_color = "#FFFFFF" if primary else "#3152D8"
        b.setIcon(make_icon(icon_name, icon_color))
        b.setIconSize(QSize(17, 17))
    b.setMinimumHeight(38)
    b.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
    return b


class SymbolSpinBox(QSpinBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        option = QStyleOptionSpinBox()
        self.initStyleOption(option)
        style = self.style()
        up_rect = style.subControlRect(
            QStyle.ComplexControl.CC_SpinBox,
            option,
            QStyle.SubControl.SC_SpinBoxUp,
            self,
        )
        down_rect = style.subControlRect(
            QStyle.ComplexControl.CC_SpinBox,
            option,
            QStyle.SubControl.SC_SpinBoxDown,
            self,
        )
        color = "#3B4D66" if self.isEnabled() else "#9AA7B7"
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor(color), 1.8, Qt.SolidLine, Qt.RoundCap))
        for rect, add_vertical in ((up_rect, True), (down_rect, False)):
            center = rect.center()
            painter.drawLine(center.x() - 3, center.y(), center.x() + 3, center.y())
            if add_vertical:
                painter.drawLine(center.x(), center.y() - 3, center.x(), center.y() + 3)
        painter.end()


class SymbolComboBox(QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        option = QStyleOptionComboBox()
        self.initStyleOption(option)
        arrow_rect = self.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox,
            option,
            QStyle.SubControl.SC_ComboBoxArrow,
            self,
        )
        center = arrow_rect.center()
        color = "#3B4D66" if self.isEnabled() else "#9AA7B7"
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor(color), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawLine(center.x() - 4, center.y() - 2, center.x(), center.y() + 2)
        painter.drawLine(center.x(), center.y() + 2, center.x() + 4, center.y() - 2)
        painter.end()


def _semester_label(semester: int) -> str:
    suffix = "th" if 10 <= semester % 100 <= 20 else {
        1: "st",
        2: "nd",
        3: "rd",
    }.get(semester % 10, "th")
    return f"{semester}{suffix} Semester"


def _question_paper_html(paper: str, print_layout: bool = False) -> str:
    if not paper.strip():
        return """
            <html><body class="empty-state">
                <div class="empty">
                    <div class="empty-title">No paper generated yet</div>
                    <div class="empty-sub">Choose a course, subject and chapters on the left, then click Generate question paper.</div>
                </div>
            </body></html>
        """

    content = []
    meta_rows: list[tuple[str, str]] = []

    def flush_meta():
        if not meta_rows:
            return
        rows_html = "".join(
            f'<tr><td class="meta-key">{html.escape(k)}</td>'
            f'<td class="meta-val">{html.escape(v)}</td></tr>'
            for k, v in meta_rows
        )
        content.append(f'<table class="meta-table" width="100%" cellspacing="0" cellpadding="6">{rows_html}</table>')
        meta_rows.clear()

    for line in paper.splitlines():
        text = line.strip()
        if not text:
            continue
        escaped = html.escape(text)
        if set(text) == {"="}:
            flush_meta()
            content.append('<hr class="rule">')
        elif text == "MID-TERM EXAMINATION":
            flush_meta()
            content.append(f'<div class="paper-title">{escaped}</div>')
        elif text == "END OF QUESTION PAPER":
            flush_meta()
            content.append(f'<div class="paper-end">{escaped}</div>')
        elif text.startswith("SECTION ") and " MARKS)" in text:
            flush_meta()
            content.append(
                f'<table class="section-bar" width="100%" cellspacing="0" cellpadding="0">'
                f'<tr><td class="section-title">{escaped}</td></tr></table>'
            )
        elif text == "INSTRUCTIONS":
            flush_meta()
            content.append(f'<div class="instructions-title">{escaped}</div>')
        elif text.startswith("Subject: "):
            meta_rows.append(("Subject", text.partition(": ")[2]))
        elif text.startswith("Course / Class: "):
            meta_rows.append(("Course / Class", text.partition(": ")[2]))
        elif text.startswith("Duration: "):
            duration, _, marks = text.partition("Maximum Marks: ")
            meta_rows.append(("Duration", duration.partition(": ")[2].strip()))
            meta_rows.append(("Maximum Marks", marks.strip() or "40"))
        elif text.startswith("Difficulty Level: "):
            meta_rows.append(("Difficulty", text.partition(": ")[2]))
        elif text.startswith("Topics: "):
            flush_meta()
            content.append(
                f'<div class="topics"><span class="topics-label">TOPICS</span>'
                f'&nbsp;&nbsp;{html.escape(text.partition(": ")[2])}</div>'
            )
        elif text.startswith("Student Name:"):
            flush_meta()
            content.append(f'<div class="student-fields">{escaped}</div>')
        elif re.match(r"^\d+\([a-z]\)\s|^\d+\.\s", text):
            flush_meta()
            content.append(f'<div class="question">{escaped}</div>')
        elif text == "OR":
            flush_meta()
            content.append('<div class="or-label">OR</div>')
        elif re.match(r"^[A-D]\)\s", text):
            flush_meta()
            content.append(f'<div class="option">{escaped}</div>')
        elif text.startswith(tuple(f"{n}. " for n in range(1, 10))):
            flush_meta()
            content.append(f'<div class="instruction">{escaped}</div>')
        else:
            flush_meta()
            content.append(f'<p class="paper-copy">{escaped}</p>')
    flush_meta()

    styles = """
        body { background:#EEF3F8; color:#182436;
            font:13px "Segoe UI",Arial,sans-serif; margin:6px; }
        .paper { background:#FFFFFF; border:1px solid #D8E1EC;
            padding:20px 24px; }
        .paper-title { color:#142239; font-size:19px; font-weight:bold; text-align:center;
            margin:4px 0 14px; padding-bottom:10px;
            border-bottom:2px solid #3152D8; letter-spacing:1px; }
        .meta-table { width:100%; border-collapse:collapse; margin:6px 0 10px;
            border:1px solid #E1E8F0; background:#F8FAFC; }
        .meta-table td { padding:6px 10px; border-bottom:1px solid #E8EEF5;
            vertical-align:top; }
        .meta-key { width:130px; color:#5B6B82; font-size:11px; font-weight:bold;
            text-transform:uppercase; }
        .meta-val { color:#182436; font-weight:600; }
        .topics { background:#EEF2FF; border:1px solid #D7E0FB; padding:8px 11px;
            margin:8px 0 12px; line-height:1.5; color:#1E293B; }
        .topics-label { color:#3152D8; font-size:11px; font-weight:bold; }
        .student-fields { background:#FAFBFD; border:1px dashed #C9D5E2;
            padding:10px 12px; margin:10px 0 14px; color:#334155; }
        .instructions-title { color:#3152D8; font-size:13px; font-weight:bold;
            margin:14px 0 6px; }
        .instruction,.paper-copy { margin:4px 0; line-height:1.5; color:#334155; }
        .section-bar { margin:14px 0 8px; border-collapse:collapse; }
        .section-title { color:#FFFFFF; background:#3152d8;
            padding:8px 12px; font-size:13px; font-weight:bold; }
        .question { background:#F8FAFC; border:1px solid #E1E8F0;
            border-left:3px solid #3152D8; padding:8px 11px;
            margin:6px 0; line-height:1.5; }
        .option { color:#475569; margin:3px 0 3px 22px; line-height:1.45; }
        .or-label { color:#5B6B82; font-size:11px; font-weight:bold;
            text-align:center; margin:4px; }
        .rule { border:0; border-top:1px solid #D8E1EC; margin:10px 0; }
        .paper-end { color:#5B6B82; font-size:11px; text-align:center;
            letter-spacing:1px; margin:14px 0 4px; }
        .empty-state { color:#5B6B82; background:#FFFFFF; }
        .empty { margin:70px 28px; text-align:center; }
        .empty-title { color:#182436; font-size:15px; font-weight:bold; margin-bottom:6px; }
        .empty-sub { color:#5B6B82; font-size:12px; line-height:1.5; }
    """
    if print_layout:
        styles += """
        body { background:#FFFFFF; font:10pt Arial,sans-serif; margin:0; }
        .paper { border:0; padding:0; }
        .paper-title { font-size:17pt; color:#142239;
            border-bottom:1.5pt solid #142239; }
        .meta-table { background:#FFFFFF; border:0.5pt solid #B8C2CF; }
        .meta-table td { border-bottom:0.5pt solid #D5DDE6; padding:4pt 8pt; }
        .meta-key { color:#334155; }
        .topics { background:#FFFFFF; border:0.5pt solid #B8C2CF; }
        .topics-label { color:#142239; }
        .student-fields { background:#FFFFFF; border:0.5pt solid #B8C2CF; }
        .section-title { color:#142239; background:#EAF0F6;
            border-bottom:1pt solid #142239; }
        .question { background:#FFFFFF; border:0; border-left:1.5pt solid #142239;
            padding:5pt 8pt; margin:4pt 0; }
        .paper-end { color:#142239; }
        """
    return (
        "<html><head><meta charset=\"utf-8\"><style>"
        + styles
        + "</style></head><body><div class=\"paper\">"
        + "".join(content)
        + "</div></body></html>"
    )


def make_spinbox() -> QSpinBox:
    spinbox = SymbolSpinBox()
    spinbox.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.PlusMinus)
    spinbox.setMinimumHeight(38)
    return spinbox


class WorkerSignals(QObject):
    finished = Signal(object)
    failed = Signal(str)


class FunctionWorker(QRunnable):
    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.signals = WorkerSignals()

    def run(self):
        try:
            self.signals.finished.emit(self.fn())
        except Exception as exc:
            self.signals.failed.emit(str(exc))


class DashboardPage(QWidget):
    navigate = Signal(str)

    def __init__(self, service: TimetableService | None = None, parent=None):
        super().__init__(parent)
        self.service = service
        self._subject_catalog_count = len(list_master_subjects())
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 26, 32, 28)
        root.setSpacing(20)

        root.addWidget(
            heading(
                "Academic workspace",
                "Manage admissions, plan class schedules and generate C-23 mid-term papers.",
            )
        )

        primary_row = QHBoxLayout()
        primary_row.setSpacing(16)

        tt_card, tt_box = card(self)
        tt_top = QHBoxLayout()
        tt_title = QLabel("Timetable studio")
        tt_title.setObjectName("ModuleTitle")
        tt_badge = QLabel("READY")
        tt_badge.setObjectName("StatusPill")
        tt_top.addWidget(tt_title)
        tt_top.addStretch()
        tt_top.addWidget(tt_badge)
        tt_box.addLayout(tt_top)
        tt_desc = QLabel(
            "Maintain subjects, faculty load, and class timings. Run conflict-aware scheduling and export clean HTML timetables."
        )
        tt_desc.setObjectName("Muted")
        tt_desc.setWordWrap(True)
        tt_box.addWidget(tt_desc)
        self.tt_metrics = QLabel("")
        self.tt_metrics.setObjectName("MetricLine")
        tt_box.addWidget(self.tt_metrics)
        tt_box.addStretch()
        tt_btn = make_button("Open Timetable", True, "arrow-right")
        tt_btn.clicked.connect(lambda: self.navigate.emit("timetable"))
        tt_actions = QHBoxLayout()
        tt_actions.addWidget(tt_btn)
        tt_actions.addStretch()
        tt_box.addLayout(tt_actions)
        primary_row.addWidget(tt_card, 1)

        qp_card, qp_box = card(self)
        qp_top = QHBoxLayout()
        qp_title = QLabel("Exam paper generator")
        qp_title.setObjectName("ModuleTitle")
        qp_badge = QLabel("READY")
        qp_badge.setObjectName("StatusPill")
        qp_top.addWidget(qp_title)
        qp_top.addStretch()
        qp_top.addWidget(qp_badge)
        qp_box.addLayout(qp_top)
        qp_desc = QLabel(
            "Build 40-mark mid-term papers mapped to syllabus chapters and course outcomes, or generate from lesson PDFs."
        )
        qp_desc.setObjectName("Muted")
        qp_desc.setWordWrap(True)
        qp_box.addWidget(qp_desc)
        qp_metrics = QLabel(
            f"{self._subject_catalog_count} DCME subjects indexed  ·  Text & A4 PDF export"
        )
        qp_metrics.setObjectName("MetricLine")
        qp_box.addWidget(qp_metrics)
        qp_box.addStretch()
        qp_btn = make_button("Open Exam Papers", True, "arrow-right")
        qp_btn.clicked.connect(lambda: self.navigate.emit("question_paper"))
        qp_actions = QHBoxLayout()
        qp_actions.addWidget(qp_btn)
        qp_actions.addStretch()
        qp_box.addLayout(qp_actions)
        primary_row.addWidget(qp_card, 1)

        root.addLayout(primary_row)

        admissions, admission_box = card(self)
        admission_row = QHBoxLayout()
        admission_row.addWidget(heading("Admissions", "Counselling lists, spot admissions, sliding, transfers and detention"), 1)
        open_admissions = make_button("Open Admissions", True, "arrow-right")
        open_admissions.clicked.connect(lambda: self.navigate.emit("admission"))
        admission_row.addWidget(open_admissions)
        admission_box.addLayout(admission_row)
        root.addWidget(admissions)

        planned_card, planned_box = card(self, "Planned modules")
        planned_grid = QGridLayout()
        planned_grid.setHorizontalSpacing(16)
        planned_grid.setVerticalSpacing(12)
        planned_modules = [
            ("CO Marks Entry", "Record student scores against syllabus course outcomes.", "co_entry"),
            ("Semester marks", "Enter and verify end-semester assessment grades.", "semester_marks"),
            ("Attendance", "Log daily period attendance and review student totals.", "attendance"),
        ]
        for i, (name, desc, _key) in enumerate(planned_modules):
            item = QFrame()
            item.setObjectName("PlannedItem")
            item_box = QHBoxLayout(item)
            item_box.setContentsMargins(14, 12, 14, 12)
            item_box.setSpacing(12)
            text_col = QVBoxLayout()
            text_col.setSpacing(2)
            name_lbl = QLabel(name)
            name_lbl.setObjectName("PlannedTitle")
            desc_lbl = QLabel(desc)
            desc_lbl.setObjectName("Muted")
            desc_lbl.setWordWrap(True)
            text_col.addWidget(name_lbl)
            text_col.addWidget(desc_lbl)
            item_box.addLayout(text_col, 1)
            pill = QLabel("PLANNED")
            pill.setObjectName("PlannedPill")
            item_box.addWidget(pill, 0, Qt.AlignTop)
            planned_grid.addWidget(item, i // 2, i % 2)
        planned_box.addLayout(planned_grid)
        root.addWidget(planned_card)
        root.addStretch()
        self.refresh_summary()

    def refresh_summary(self):
        if not self.service:
            self.tt_metrics.setText("SQLite-backed scheduling  ·  HTML export")
            return
        try:
            ds = self.service.load_workspace()
            sessions = self.service.load_current_timetable()
            self.tt_metrics.setText(
                f"{len(ds.subjects)} subjects  ·  {len(ds.faculty)} faculty  ·  {len(sessions)} scheduled sessions"
            )
        except Exception:
            self.tt_metrics.setText("SQLite-backed scheduling  ·  HTML export")


class TimetablePage(QWidget):
    status = Signal(str)

    def __init__(self, service: TimetableService, parent=None):
        super().__init__(parent)
        self.service = service
        self.current_sessions = service.load_current_timetable()
        self.pool = QThreadPool.globalInstance()
        self._active_worker = None
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 24, 32, 24)
        root.setSpacing(14)
        root.addWidget(heading("Timetable studio", "Set up your class, subjects and faculty, then generate a weekly schedule."))
        self.banner = QLabel("Changes are saved automatically to the local SQLite database.")
        self.banner.setObjectName("InfoBanner")
        root.addWidget(self.banner)

        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self.subject_tab = QWidget()
        self.staff_tab = QWidget()
        self.setup_tab = QWidget()
        self.schedule_tab = QWidget()
        self.tabs.addTab(self.subject_tab, make_icon("book", "#66768B"), "Subjects")
        self.tabs.addTab(self.staff_tab, make_icon("user-plus", "#66768B"), "Faculty")
        self.tabs.addTab(self.setup_tab, make_icon("clock", "#66768B"), "Class && timings")
        self.tabs.addTab(
            self.schedule_tab,
            make_icon("calendar-check", "#66768B"),
            "Schedule",
        )
        self.tabs.currentChanged.connect(self._update_tab_icons)
        self._build_subjects()
        self._build_staff()
        self._build_setup()
        self._build_schedule()
        self._update_tab_icons(self.tabs.currentIndex())
        self.refresh()

    def _update_tab_icons(self, active_index: int) -> None:
        icons = ("book", "user-plus", "clock", "calendar-check")
        for index, name in enumerate(icons):
            color = "#3152D8" if index == active_index else "#66768B"
            self.tabs.setTabIcon(index, make_icon(name, color))

    def _table(self, headers):
        t = QTableWidget(0, len(headers))
        t.setHorizontalHeaderLabels(headers)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        t.verticalHeader().hide()
        t.verticalHeader().setDefaultSectionSize(38)
        t.setShowGrid(False)
        t.setAlternatingRowColors(True)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setMinimumHeight(240)
        return t

    def _build_subjects(self):
        root = QVBoxLayout(self.subject_tab)
        root.setContentsMargins(0, 14, 0, 0)
        root.setSpacing(14)
        form_card, form = card(self, "Add or update a subject")
        row = QGridLayout()
        row.setHorizontalSpacing(12)
        self.subject_code = QLineEdit()
        self.subject_code.setPlaceholderText("e.g. CM-404")
        self.subject_name = QLineEdit()
        self.subject_name.setPlaceholderText("e.g. OOP through Java")
        self.subject_periods = make_spinbox()
        self.subject_periods.setRange(1, 40)
        self.subject_length = make_spinbox()
        self.subject_length.setRange(1, 6)
        self.subject_room = SymbolComboBox()
        self.subject_room.addItems(["lecture", "lab"])
        for i, (label, widget) in enumerate((
            ("Code", self.subject_code), ("Subject name", self.subject_name),
            ("Periods / week", self.subject_periods), ("Block length", self.subject_length),
            ("Room type", self.subject_room),
        )):
            cell = QVBoxLayout()
            cell.setSpacing(5)
            lbl = QLabel(label)
            lbl.setObjectName("FieldLabel")
            cell.addWidget(lbl)
            cell.addWidget(widget)
            row.addLayout(cell, 0, i)
        row.setColumnStretch(0, 1)
        row.setColumnStretch(1, 2)
        form.addLayout(row)
        actions = QHBoxLayout()
        actions.setSpacing(10)
        add = make_button("Add subject", True, "plus")
        add.clicked.connect(self.add_subject)
        delete = make_button("Delete selected", icon_name="trash")
        delete.clicked.connect(self.delete_subject)
        actions.addWidget(add)
        actions.addWidget(delete)
        actions.addStretch()
        form.addLayout(actions)
        root.addWidget(form_card)
        self.subject_table = self._table(["Code", "Subject", "Weekly periods", "Block", "Room"])
        header = self.subject_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        root.addWidget(self.subject_table, 1)

    def _build_staff(self):
        root = QVBoxLayout(self.staff_tab)
        root.setContentsMargins(0, 14, 0, 0)
        root.setSpacing(14)
        p, form = card(self, "Add or update faculty")
        row = QGridLayout()
        row.setHorizontalSpacing(12)
        self.staff_id = QLineEdit()
        self.staff_id.setPlaceholderText("e.g. FAC-01")
        self.staff_name = QLineEdit()
        self.staff_name.setPlaceholderText("e.g. Dr. A. Sharma")
        self.staff_email = QLineEdit()
        self.staff_email.setPlaceholderText("e.g. sharma@college.edu")
        self.staff_max = make_spinbox()
        self.staff_max.setRange(1, 12)
        self.staff_max.setValue(6)
        for i, (label, widget) in enumerate((
            ("Staff ID", self.staff_id), ("Full name", self.staff_name),
            ("Email", self.staff_email), ("Max periods / day", self.staff_max),
        )):
            cell = QVBoxLayout()
            cell.setSpacing(5)
            lbl = QLabel(label)
            lbl.setObjectName("FieldLabel")
            cell.addWidget(lbl)
            cell.addWidget(widget)
            row.addLayout(cell, 0, i)
        row.setColumnStretch(1, 2)
        row.setColumnStretch(2, 2)
        form.addLayout(row)
        actions = QHBoxLayout()
        actions.setSpacing(10)
        save = make_button("Add faculty", True, "plus")
        save.clicked.connect(self.add_staff)
        remove = make_button("Delete selected", icon_name="trash")
        remove.clicked.connect(self.delete_staff)
        actions.addWidget(save)
        actions.addWidget(remove)
        actions.addStretch()
        form.addLayout(actions)
        root.addWidget(p)
        self.staff_table = self._table(["Staff ID", "Name", "Email", "Max periods/day", "Subjects"])
        header = self.staff_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.Stretch)
        root.addWidget(self.staff_table, 1)

    def _build_setup(self):
        root = QVBoxLayout(self.setup_tab)
        root.setContentsMargins(0, 14, 0, 0)
        root.setSpacing(14)
        p, form = card(self, "Class details")
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(12)
        self.program = QLineEdit("DIPLOMA • CME")
        self.semester = QLineEdit("5th Semester")
        self.class_name = QLineEdit("CME - 5th Sem")
        self.academic_year = QLineEdit("")
        self.academic_year.setPlaceholderText("e.g. 2026–27")
        self.days = QLineEdit("Monday, Tuesday, Wednesday, Thursday, Friday")
        self.periods = make_spinbox()
        self.periods.setRange(1, 12)
        self.periods.setValue(7)
        self.break_after = make_spinbox()
        self.break_after.setRange(0, 11)
        self.break_after.setValue(4)
        fields = [
            ("Program", self.program), ("Semester", self.semester),
            ("Class / cohort", self.class_name), ("Academic year", self.academic_year),
            ("Working days (comma separated)", self.days), ("Periods per day", self.periods),
            ("Break after period (0 = none)", self.break_after),
        ]
        for i, (label, widget) in enumerate(fields):
            cell = QVBoxLayout()
            cell.setSpacing(5)
            lbl = QLabel(label)
            lbl.setObjectName("FieldLabel")
            cell.addWidget(lbl)
            cell.addWidget(widget)
            grid.addLayout(cell, i // 2, i % 2)
        form.addLayout(grid)
        actions = QHBoxLayout()
        actions.setSpacing(10)
        save = make_button("Apply class setup", True, "check")
        save.clicked.connect(self.apply_setup)
        sample = make_button("Restore sample data", icon_name="refresh")
        sample.clicked.connect(self.restore_sample)
        clear = make_button("Clear setup", icon_name="trash")
        clear.clicked.connect(self.clear_setup)
        actions.addWidget(save)
        actions.addWidget(sample)
        actions.addWidget(clear)
        actions.addStretch()
        form.addLayout(actions)
        root.addWidget(p)
        root.addStretch()

    def _build_schedule(self):
        root = QVBoxLayout(self.schedule_tab)
        root.setContentsMargins(0, 14, 0, 0)
        root.setSpacing(14)
        p, box = card(self, "Generate timetable")
        row = QHBoxLayout()
        row.setSpacing(12)
        intro = QLabel("The scheduler checks subject requirements, faculty availability and timetable constraints.")
        intro.setObjectName("Muted")
        intro.setWordWrap(True)
        row.addWidget(intro, 1)
        self.generate_btn = make_button("Generate schedule", True, "sparkle")
        self.generate_btn.clicked.connect(self.generate)
        self.export_btn = make_button("Export HTML", icon_name="export")
        self.export_btn.clicked.connect(self.export_html)
        row.addWidget(self.generate_btn)
        row.addWidget(self.export_btn)
        box.addLayout(row)
        root.addWidget(p)
        self.schedule_summary = QLabel("No generated timetable yet.")
        self.schedule_summary.setObjectName("SectionTitle")
        root.addWidget(self.schedule_summary)
        self.schedule_table = self._table(["Day", "Period", "Time", "Subject", "Faculty", "Class"])
        header = self.schedule_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.Stretch)
        header.setSectionResizeMode(4, QHeaderView.Stretch)
        header.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        root.addWidget(self.schedule_table, 1)

    def refresh(self):
        ds = self.service.load_workspace()
        self.subject_table.setRowCount(0)
        for s in ds.subjects:
            row = self.subject_table.rowCount()
            self.subject_table.insertRow(row)
            for col, value in enumerate((s.code, s.name, s.weekly_periods, s.session_length, s.required_room_type)):
                self.subject_table.setItem(row, col, QTableWidgetItem(str(value)))
        self.staff_table.setRowCount(0)
        for f in ds.faculty:
            row = self.staff_table.rowCount()
            self.staff_table.insertRow(row)
            subj = ", ".join(next((s.code for s in ds.subjects if s.id == sid), str(sid)) for sid in f.subject_ids)
            for col, value in enumerate((f.employee_id, f.name, f.email, f.max_periods_per_day, subj)):
                self.staff_table.setItem(row, col, QTableWidgetItem(str(value)))
        self.current_sessions = self.service.load_current_timetable()
        self.render_schedule()

    def add_subject(self):
        try:
            self.service.upsert_subject(
                self.subject_code.text(), self.subject_name.text(),
                self.subject_periods.value(), self.subject_length.value(),
                self.subject_room.currentText(),
            )
            self.subject_code.clear()
            self.subject_name.clear()
            self.refresh()
            self.banner.setText("Subject saved.")
        except Exception as exc:
            QMessageBox.warning(self, "Subject", str(exc))

    def delete_subject(self):
        row = self.subject_table.currentRow()
        if row < 0:
            return
        code = self.subject_table.item(row, 0).text()
        item = next((s for s in self.service.load_workspace().subjects if s.code == code), None)
        if item:
            self.service.delete_subject(item.id)
            self.refresh()

    def add_staff(self):
        try:
            ds = self.service.load_workspace()
            self.service.upsert_faculty(
                self.staff_id.text(), self.staff_name.text(), self.staff_max.value(),
                None, tuple(s.id for s in ds.subjects), self.staff_email.text(),
            )
            self.staff_id.clear()
            self.staff_name.clear()
            self.staff_email.clear()
            self.refresh()
            self.banner.setText("Faculty member saved.")
        except Exception as exc:
            QMessageBox.warning(self, "Faculty", str(exc))

    def delete_staff(self):
        row = self.staff_table.currentRow()
        if row < 0:
            return
        staff_id = self.staff_table.item(row, 0).text()
        item = next((f for f in self.service.load_workspace().faculty if f.employee_id == staff_id), None)
        if item:
            self.service.delete_faculty(item.id)
            self.refresh()

    def apply_setup(self):
        try:
            days = tuple(x.strip() for x in self.days.text().split(",") if x.strip())
            if not days:
                raise ValueError("Enter at least one working day.")
            self.service.configure_simple_setup(
                self.program.text(), self.semester.text(), self.class_name.text(),
                days, self.periods.value(), self.break_after.value(),
                self.academic_year.text() or None,
            )
            self.refresh()
            self.banner.setText("Class setup applied and saved.")
        except Exception as exc:
            QMessageBox.warning(self, "Class setup", str(exc))

    def restore_sample(self):
        self.service.reset_sample_data()
        self.refresh()
        self.banner.setText("Sample timetable data restored.")

    def clear_setup(self):
        answer = QMessageBox.question(self, "Clear setup", "Clear all timetable setup data?")
        if answer == QMessageBox.Yes:
            self.service.clear_all_inputs()
            self.current_sessions = []
            self.service.save_current_timetable([])
            self.refresh()
            self.banner.setText("Timetable setup cleared.")

    def generate(self):
        ds = self.service.load_workspace()
        if not ds.subjects or not ds.faculty or not ds.cohorts or not ds.time_slots:
            QMessageBox.information(self, "Timetable", "Add subjects and faculty, then apply a class setup before generating.")
            return
        self.generate_btn.setEnabled(False)
        self.banner.setText("Generating timetable in the background…")
        worker = FunctionWorker(lambda: self.service.generate_draft(ds))
        self._active_worker = worker
        worker.signals.finished.connect(self._generation_done)
        worker.signals.failed.connect(self._generation_failed)
        self.pool.start(worker)

    def _generation_done(self, result):
        self._active_worker = None
        self.generate_btn.setEnabled(True)
        if result.status != "success":
            details = "\n".join(issue.message for issue in result.issues) or "\n".join(result.suggestions)
            QMessageBox.warning(self, "Could not generate timetable", details or result.status)
            self.banner.setText("Generation needs attention.")
            return
        self.current_sessions = list(result.sessions)
        self.service.save_current_timetable(self.current_sessions)
        self.render_schedule()
        self.banner.setText(f"Timetable generated · {len(self.current_sessions)} scheduled sessions")
        self.tabs.setCurrentWidget(self.schedule_tab)

    def _generation_failed(self, message):
        self._active_worker = None
        self.generate_btn.setEnabled(True)
        QMessageBox.critical(self, "Generation failed", message)
        self.banner.setText("Generation failed.")

    def render_schedule(self):
        ds = self.service.load_workspace()
        subjects = {s.id: s.name for s in ds.subjects}
        faculty = {f.id: f.name for f in ds.faculty}
        cohorts = {c.id: c.name for c in ds.cohorts}
        slots = {s.id: s for s in ds.time_slots}
        self.schedule_table.setRowCount(0)
        rows = []
        for session in self.current_sessions:
            for slot_id in session.slot_ids:
                slot = slots.get(slot_id)
                rows.append((session.day, slot.slot_order if slot else 0, slot.label if slot else "", f"{slot.start_time:%H:%M}–{slot.end_time:%H:%M}" if slot else "", subjects.get(session.subject_id, session.title or "Event"), faculty.get(session.faculty_id, "—"), cohorts.get(session.cohort_id, "—")))
        rows.sort(key=lambda x: (x[0], x[1]))
        for day, order, label, timing, subject, teacher, cohort in rows:
            row = self.schedule_table.rowCount()
            self.schedule_table.insertRow(row)
            for col, value in enumerate((day, label, timing, subject, teacher, cohort)):
                self.schedule_table.setItem(row, col, QTableWidgetItem(value))
        self.schedule_summary.setText(f"{len(self.current_sessions)} sessions · {len(rows)} occupied periods")

    def export_html(self):
        if not self.current_sessions:
            QMessageBox.information(self, "Export", "Generate a timetable first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export timetable", "timetable.html", "HTML files (*.html)")
        if not path:
            return
        ds = self.service.load_workspace()
        term = ds.terms[0] if ds.terms else None
        subjects = {s.id: s.name for s in ds.subjects}
        faculty = {f.id: f.name for f in ds.faculty}
        rows = []
        for session in self.current_sessions:
            subj = subjects.get(session.subject_id, session.title or "Event")
            teacher = faculty.get(session.faculty_id, "")
            periods = ", ".join(str(sid) for sid in session.slot_ids)
            rows.append(f"<tr><td>{session.day}</td><td>{periods}</td><td>{subj}</td><td>{teacher}</td></tr>")
        title = (term.program + " · " + term.name) if term else "College timetable"
        html = "<!doctype html><html><head><meta charset='utf-8'><title>Timetable</title><style>body{font:15px Segoe UI,Arial;margin:40px;color:#17243a}table{border-collapse:collapse;width:100%}th,td{padding:12px;border-bottom:1px solid #e5eaf2;text-align:left}th{background:#eef2ff}</style></head><body><h1>" + title + "</h1><table><tr><th>Day</th><th>Periods</th><th>Subject</th><th>Faculty</th></tr>" + "".join(rows) + "</table></body></html>"
        Path(path).write_text(html, encoding="utf-8")
        QMessageBox.information(self, "Export", f"Saved timetable to:\n{path}")


class QuestionPaperPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.pdf_paths: tuple[str, ...] = ()
        self.subject_catalog = list_master_subjects()
        self._added_topic_pairs: list[tuple[tuple[int, ...], str, str]] = []
        self.pool = QThreadPool.globalInstance()
        self._active_worker = None
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 24, 32, 24)
        root.setSpacing(14)
        root.addWidget(heading("Exam paper generator", "Build a structured 40-mark mid-term paper from topics or lesson PDFs."))
        body = QHBoxLayout()
        body.setSpacing(16)
        root.addLayout(body, 1)

        form_card, form = card(self, "Paper settings")
        form_card.setMinimumWidth(410)
        form_card.setMaximumWidth(500)
        form.setSpacing(8)
        self.course = SymbolComboBox()
        for course_name in sorted({subject.course for subject in self.subject_catalog}):
            self.course.addItem(course_name, course_name)
        self.semester = SymbolComboBox()
        self.subject = SymbolComboBox()
        self.subject.addItem("Select a subject…", None)
        self.course.currentIndexChanged.connect(self._course_changed)
        self.semester.currentIndexChanged.connect(self._semester_changed)
        self.subject.currentIndexChanged.connect(self._subject_changed)
        self.duration = QLineEdit("2 Hours")
        self.difficulty = SymbolComboBox()
        self.difficulty.addItems(["Easy", "Medium", "Hard"])
        self.topic_choice = SymbolComboBox()
        self.add_topic_button = make_button("Add", icon_name="plus")
        self.add_topic_button.clicked.connect(self.add_selected_topic)
        self.added_topics = QTableWidget(0, 2)
        self.added_topics.setObjectName("AddedTopics")
        self.added_topics.setHorizontalHeaderLabels(["Topic", "CO"])
        self.added_topics.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.Stretch
        )
        self.added_topics.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeToContents
        )
        self.added_topics.verticalHeader().hide()
        self.added_topics.setShowGrid(False)
        self.added_topics.setSelectionMode(QAbstractItemView.SingleSelection)
        self.added_topics.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.added_topics.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.added_topics.setWordWrap(True)
        self.added_topics.setMinimumHeight(96)
        self.added_topics.setMaximumHeight(148)
        self.added_topics.hide()
        self.topics_empty = QLabel("No chapters added yet — choose a subject and add chapters above.")
        self.topics_empty.setObjectName("EmptyHint")
        self.topics_empty.setWordWrap(True)
        self.topics_empty.setAlignment(Qt.AlignCenter)
        self.topics_empty.setMinimumHeight(60)
        self.remove_topic_button = make_button(
            "Remove selected", icon_name="trash"
        )
        self.remove_topic_button.setEnabled(False)
        self.remove_topic_button.clicked.connect(self.remove_selected_topic)
        self.pdf_label = QLabel("No lesson PDFs selected")
        self.pdf_label.setObjectName("Muted")
        self.pdf_label.setWordWrap(True)
        pick = make_button("Lesson PDFs", icon_name="pdf")
        pick.clicked.connect(self.choose_pdfs)
        self.programming = QCheckBox("Include programming questions")
        self.language = SymbolComboBox()
        self.language.setEditable(True)
        self.language.addItems(
            [
                "C",
                "C / Embedded C",
                "HTML, CSS, JavaScript",
                "Java",
                "Python",
                "SQL / PL/SQL",
            ]
        )
        self.language.setCurrentIndex(-1)

        course_lbl = QLabel("Course")
        course_lbl.setObjectName("FieldLabel")
        form.addWidget(course_lbl)
        form.addWidget(self.course)

        subj_lbl = QLabel("Subject")
        subj_lbl.setObjectName("FieldLabel")
        form.addWidget(subj_lbl)
        form.addWidget(self.subject)

        meta_grid = QGridLayout()
        meta_grid.setHorizontalSpacing(10)
        meta_grid.setVerticalSpacing(6)
        for col, (label, widget) in enumerate((
            ("Semester", self.semester),
            ("Duration", self.duration),
            ("Difficulty", self.difficulty),
        )):
            lbl = QLabel(label)
            lbl.setObjectName("FieldLabel")
            meta_grid.addWidget(lbl, 0, col)
            meta_grid.addWidget(widget, 1, col)
        meta_grid.setColumnStretch(0, 3)
        meta_grid.setColumnStretch(1, 2)
        meta_grid.setColumnStretch(2, 2)
        form.addLayout(meta_grid)

        topic_label = QLabel("Choose a chapter")
        topic_label.setObjectName("FieldLabel")
        form.addWidget(topic_label)
        topic_row = QHBoxLayout()
        topic_row.setSpacing(8)
        topic_row.addWidget(self.topic_choice, 1)
        topic_row.addWidget(self.add_topic_button)
        form.addLayout(topic_row)

        added_row = QHBoxLayout()
        added_topic_label = QLabel("Selected chapters")
        added_topic_label.setObjectName("FieldLabel")
        added_row.addWidget(added_topic_label)
        added_row.addStretch()
        added_row.addWidget(self.remove_topic_button)
        form.addLayout(added_row)
        form.addWidget(self.topics_empty)
        form.addWidget(self.added_topics)

        pdf_row = QHBoxLayout()
        pdf_row.setSpacing(10)
        pdf_row.addWidget(pick)
        pdf_row.addWidget(self.pdf_label, 1)
        form.addLayout(pdf_row)

        form.addWidget(self.programming)
        lang_row = QHBoxLayout()
        lang_row.setSpacing(10)
        language_label = QLabel("Language")
        language_label.setObjectName("FieldLabel")
        lang_row.addWidget(language_label)
        lang_row.addWidget(self.language, 1)
        form.addLayout(lang_row)

        self._course_changed()
        form.addStretch()
        self.generate_btn = make_button("Generate question paper", True, "sparkle")
        self.generate_btn.clicked.connect(self.generate)
        form.addWidget(self.generate_btn)
        body.addWidget(form_card)

        preview_card, preview = card(self, "Paper preview")
        self.preview = QTextBrowser()
        self.preview.setObjectName("PaperPreview")
        self.preview.setOpenLinks(False)
        self._paper_text = ""
        self.preview.setHtml(_question_paper_html(""))
        preview.addWidget(self.preview, 1)
        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.export_btn = make_button("Export as text", icon_name="export")
        self.export_btn.clicked.connect(self.export)
        self.export_pdf_btn = make_button("Export PDF", True, "pdf")
        self.export_pdf_btn.clicked.connect(self.export_pdf)
        actions.addStretch()
        actions.addWidget(self.export_btn)
        actions.addWidget(self.export_pdf_btn)
        preview.addLayout(actions)
        body.addWidget(preview_card, 1)

    def _course_changed(self, *_args):
        course_name = self.course.currentData()
        semesters = sorted(
            {
                subject.semester
                for subject in self.subject_catalog
                if subject.course == course_name
            }
        )
        self.semester.blockSignals(True)
        self.semester.clear()
        self.semester.addItem("Select a semester…", None)
        for semester in semesters:
            self.semester.addItem(_semester_label(semester), semester)
        self.semester.setCurrentIndex(1 if semesters else 0)
        self.semester.blockSignals(False)
        self._semester_changed()

    def _semester_changed(self, *_args):
        course_name = self.course.currentData()
        semester = self.semester.currentData()
        subjects = [
            item
            for item in self.subject_catalog
            if item.course == course_name and item.semester == semester
        ]
        self.subject.blockSignals(True)
        self.subject.clear()
        self.subject.addItem("Select a subject…", None)
        for subject in subjects:
            self.subject.addItem(
                f"{subject.code} — {subject.name}",
                subject.code,
            )
        self.subject.setCurrentIndex(0)
        self.subject.blockSignals(False)
        self._subject_changed()

    def _subject_changed(self, *_args):
        subject_code = self.subject.currentData()
        self._added_topic_pairs.clear()
        self.added_topics.setRowCount(0)
        self.topics_empty.show()
        self.added_topics.hide()
        self.remove_topic_button.setEnabled(False)
        self.topic_choice.clear()
        self.language.setCurrentText("")
        if not subject_code:
            return
        subject = next(
            item for item in self.subject_catalog if item.code == subject_code
        )
        if subject.programming_language:
            self.language.setCurrentText(subject.programming_language)
        self.topic_choice.addItem("Select a syllabus topic…", None)
        for chapter in list_subject_chapters(subject_code):
            self.topic_choice.addItem(
                f"{chapter.number}. {chapter.title}",
                (chapter.topic_ids, chapter.title, chapter.course_outcome),
            )

    def add_selected_topic(self):
        selected = self.topic_choice.currentData()
        if not selected:
            return
        topic_ids, title, course_outcome = selected
        self._append_topic(topic_ids, title, course_outcome)

    def _append_topic(
        self,
        topic_ids: tuple[int, ...],
        title: str,
        course_outcome: str,
    ) -> bool:
        if any(
            existing_title.casefold() == title.casefold()
            for _, existing_title, _ in self._added_topic_pairs
        ):
            return False
        self._added_topic_pairs.append((topic_ids, title, course_outcome))
        row = self.added_topics.rowCount()
        self.added_topics.insertRow(row)
        topic_item = QTableWidgetItem(title)
        topic_item.setData(Qt.UserRole, (topic_ids, title, course_outcome))
        topic_item.setToolTip(title)
        co_item = QTableWidgetItem(course_outcome)
        co_item.setTextAlignment(Qt.AlignCenter)
        self.added_topics.setItem(row, 0, topic_item)
        self.added_topics.setItem(row, 1, co_item)
        self.added_topics.resizeRowsToContents()
        self.added_topics.setCurrentCell(row, 0)
        self.topics_empty.hide()
        self.added_topics.show()
        self.remove_topic_button.setEnabled(True)
        return True

    def remove_selected_topic(self):
        row = self.added_topics.currentRow()
        if row < 0:
            return
        self.added_topics.removeRow(row)
        del self._added_topic_pairs[row]
        self.topics_empty.setVisible(not self._added_topic_pairs)
        self.added_topics.setVisible(bool(self._added_topic_pairs))
        self.remove_topic_button.setEnabled(bool(self._added_topic_pairs))

    def choose_pdfs(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Choose lesson PDFs", "", "PDF files (*.pdf)")
        if paths:
            self.pdf_paths = tuple(paths)
            self.pdf_label.setText(f"{len(paths)} PDF file(s) selected")

    def generate(self):
        selected_pairs = tuple(self._added_topic_pairs)
        values = {
            "subject": self.subject.currentText(),
            "subject_code": str(self.subject.currentData() or ""),
            "course": f"{self.course.currentText()} — {self.semester.currentText()}",
            "duration": self.duration.text(),
            "difficulty": self.difficulty.currentText(),
            "programming_language": self.language.currentText(),
        }
        raw_topics = "\n".join(title for _, title, _ in selected_pairs)
        selected_topic_ids = tuple(
            topic_id
            for topic_ids, _, _ in selected_pairs
            for topic_id in topic_ids
        )
        selected_topic_titles = tuple(title for _, title, _ in selected_pairs)
        include_programming = self.programming.isChecked()
        self.generate_btn.setEnabled(False)
        self.generate_btn.setText("Generating…")
        worker = FunctionWorker(
            lambda: produce_paper(
                values,
                raw_topics,
                self.pdf_paths,
                include_programming,
                (),
                selected_topic_titles,
                selected_topic_ids,
            )
        )
        self._active_worker = worker
        worker.signals.finished.connect(self._generated)
        worker.signals.failed.connect(self._failed)
        self.pool.start(worker)

    def _generated(self, paper):
        self._active_worker = None
        self.generate_btn.setEnabled(True)
        self.generate_btn.setText("Generate question paper")
        self._paper_text = paper
        self.preview.setHtml(_question_paper_html(paper))

    def _failed(self, message):
        self._active_worker = None
        self.generate_btn.setEnabled(True)
        self.generate_btn.setText("Generate question paper")
        QMessageBox.warning(self, "Could not generate paper", message)

    def export(self):
        text = getattr(self, "_paper_text", "")
        if not text.strip():
            QMessageBox.information(self, "Export", "Generate a paper first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export question paper", "question-paper.txt", "Text files (*.txt)")
        if path:
            Path(path).write_text(text, encoding="utf-8")
            QMessageBox.information(self, "Export", f"Saved question paper to:\n{path}")

    def export_pdf(self):
        if not self._paper_text.strip():
            QMessageBox.information(self, "Export PDF", "Generate a paper first.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export question paper as PDF",
            "question-paper.pdf",
            "PDF files (*.pdf)",
        )
        if not path:
            return
        pdf_path = Path(path)
        if pdf_path.suffix.casefold() != ".pdf":
            pdf_path = pdf_path.with_suffix(".pdf")
        try:
            writer = QPdfWriter(str(pdf_path))
            writer.setResolution(300)
            writer.setPageLayout(
                QPageLayout(
                    QPageSize(QPageSize.PageSizeId.A4),
                    QPageLayout.Orientation.Portrait,
                    QMarginsF(15, 15, 15, 15),
                )
            )
            document = QTextDocument()
            document.setHtml(_question_paper_html(self._paper_text, print_layout=True))
            document.setPageSize(
                writer.pageLayout().paintRect(QPageLayout.Unit.Point).size()
            )
            document.print_(writer)
            if not pdf_path.is_file() or pdf_path.stat().st_size == 0:
                raise OSError("The PDF output file was not created.")
        except (OSError, RuntimeError) as exc:
            QMessageBox.warning(self, "Could not export PDF", str(exc))
            return
        QMessageBox.information(
            self,
            "Export PDF",
            f"Saved question paper to:\n{pdf_path}",
        )


class PlaceholderPage(QWidget):
    _DESCRIPTIONS = {
        "co_entry": (
            "CO Marks Entry",
            "Course outcome mapping and internal assessment mark entry.",
            "This module will connect directly to the indexed C-23 syllabus topics and CO labels stored in cms.db.",
        ),
        "semester_marks": (
            "Semester marks",
            "End-semester theory and lab assessment marks.",
            "This module will record semester marks per subject and compute student totals.",
        ),
        "attendance": (
            "Attendance",
            "Daily class attendance tracking across scheduled periods.",
            "This module will link with Timetable Studio periods to log attendance per session.",
        ),
    }

    def __init__(self, key: str, parent=None):
        super().__init__(parent)
        title, subtitle, detail = self._DESCRIPTIONS.get(
            key,
            (
                key.replace("_", " ").title(),
                "This workspace is planned and has not been implemented yet.",
                "This module will become available once its workflow is implemented.",
            ),
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 24, 32, 24)
        root.setSpacing(16)
        root.addWidget(heading(title, subtitle))
        p, box = card(self, "Planned workflow")
        note = QLabel(detail)
        note.setObjectName("Muted")
        note.setWordWrap(True)
        box.addWidget(note)
        root.addWidget(p)
        root.addStretch()


class CMSWindow(QMainWindow):
    def __init__(self, timetable_service: TimetableService | None = None):
        super().__init__()
        self.setWindowTitle("College Management System")
        self.resize(1440, 920)
        self.setMinimumSize(1000, 680)
        self.service = timetable_service or build_timetable_service()
        self.pool = QThreadPool.globalInstance()
        self._workers = []
        self._build_shell()
        self._build_pages()
        self.navigate("dashboard")
        QTimer.singleShot(150, self.refresh_database_status)

    def _build_shell(self):
        central = QWidget()
        central.setObjectName("AppShell")
        shell = QHBoxLayout(central)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        self.setCentralWidget(central)

        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(252)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(16, 20, 16, 18)
        side.setSpacing(7)

        brand = QHBoxLayout()
        brand.setContentsMargins(4, 2, 4, 20)
        brand.setSpacing(12)
        mark = QLabel("C")
        mark.setObjectName("BrandMark")
        mark.setAlignment(Qt.AlignCenter)
        brand.addWidget(mark)
        brand_text = QVBoxLayout()
        brand_text.setSpacing(2)
        name = QLabel("CAMPUS")
        name.setObjectName("BrandName")
        caption = QLabel("COLLEGE MANAGEMENT")
        caption.setObjectName("BrandCaption")
        brand_text.addWidget(name)
        brand_text.addWidget(caption)
        brand.addLayout(brand_text)
        brand.addStretch()
        side.addLayout(brand)

        self.nav_buttons = {}
        self.nav_icon_names = {}
        lookup = {key: (label, icon_name) for key, label, icon_name in MODULES}
        groups = [
            ("GENERAL", ["dashboard"]),
            ("ACADEMIC TOOLS", ["timetable", "question_paper"]),
            ("STUDENT RECORDS", ["co_entry", "admission", "semester_marks", "attendance"]),
        ]
        for group_title, keys in groups:
            group_label = QLabel(group_title)
            group_label.setObjectName("NavGroupLabel")
            side.addWidget(group_label)
            for key in keys:
                label, icon_name = lookup[key]
                button = QPushButton(label)
                button.setObjectName("NavButton")
                button.setAccessibleName(label)
                button.setToolTip(label)
                button.setIcon(make_icon(icon_name, NAV_MUTED, 20))
                button.setIconSize(QSize(19, 19))
                button.setMinimumHeight(43)
                button.setCheckable(True)
                button.setCursor(Qt.PointingHandCursor)
                button.clicked.connect(lambda checked=False, route=key: self.navigate(route))
                side.addWidget(button)
                self.nav_buttons[key] = button
                self.nav_icon_names[key] = icon_name

        side.addStretch(1)
        side_rule = QFrame()
        side_rule.setObjectName("SidebarRule")
        side_rule.setFixedHeight(1)
        side.addWidget(side_rule)
        self.db_status = QLabel("Checking local database…")
        self.db_status.setObjectName("DbStatus")
        self.db_status.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.db_status.setWordWrap(True)
        self.db_status.setMinimumHeight(54)
        side.addWidget(self.db_status)
        shell.addWidget(sidebar)

        right = QWidget()
        right.setObjectName("MainArea")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        topbar = QFrame()
        topbar.setObjectName("Topbar")
        top_layout = QHBoxLayout(topbar)
        top_layout.setContentsMargins(30, 15, 30, 15)
        top_layout.setSpacing(14)

        page_identity = QVBoxLayout()
        page_identity.setSpacing(2)
        self.breadcrumb = QLabel("OVERVIEW")
        self.breadcrumb.setObjectName("Breadcrumb")
        self.page_context = QLabel("Your college workspace")
        self.page_context.setObjectName("TopbarContext")
        page_identity.addWidget(self.breadcrumb)
        page_identity.addWidget(self.page_context)
        top_layout.addLayout(page_identity)
        top_layout.addStretch(1)

        self.clock_label = QLabel("C-23  /  CAMPUS")
        self.clock_label.setObjectName("TopbarHint")
        top_layout.addWidget(self.clock_label)
        right_layout.addWidget(topbar)

        self.stack = QStackedWidget()
        self.stack.setObjectName("WorkspaceStack")
        right_layout.addWidget(self.stack, 1)
        shell.addWidget(right, 1)

    def _build_pages(self):
        self.pages = {}
        self.dashboard = DashboardPage(self.service)
        self.dashboard.navigate.connect(self.navigate)
        self.pages["dashboard"] = self.dashboard
        self.pages["timetable"] = TimetablePage(self.service)
        self.pages["question_paper"] = QuestionPaperPage()
        from admissions.page import AdmissionsPage
        for key, _, _ in MODULES[3:]:
            self.pages[key] = AdmissionsPage() if key == "admission" else PlaceholderPage(key)
        for page in self.pages.values():
            page.setObjectName("PageSurface")
            page.setAutoFillBackground(True)
            page.setAttribute(Qt.WA_StyledBackground, True)
            scroll = QScrollArea()
            scroll.setObjectName("PageScrollArea")
            scroll.setWidgetResizable(True)
            scroll.viewport().setAutoFillBackground(True)
            scroll.setFrameShape(QFrame.NoFrame)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            scroll.setWidget(page)
            self.stack.addWidget(scroll)

    def navigate(self, key: str):
        if key not in self.pages:
            return
        index = list(self.pages).index(key)
        self.stack.setCurrentIndex(index)
        if key == "dashboard":
            self.dashboard.refresh_summary()
        elif key == "admission":
            self.pages[key].refresh()
        for item, btn in self.nav_buttons.items():
            selected = item == key
            btn.setChecked(selected)
            btn.setIcon(
                make_icon(
                    self.nav_icon_names[item],
                    "#3B6EA8" if selected else NAV_MUTED,
                )
            )
        self.clock_label.setText("DCME  /  C-23")
        labels = {route: label for route, label, _ in MODULES}
        self.breadcrumb.setText(labels.get(key, "Workspace").upper())
        self.page_context.setText("Campus workspace  ·  " + labels.get(key, "Workspace"))
        self.statusBar().showMessage("Ready", 2500)

    def refresh_database_status(self):
        def check():
            return check_connection()
        worker = FunctionWorker(check)
        worker.signals.finished.connect(self._db_checked)
        worker.signals.failed.connect(lambda msg: self.db_status.setText("SQLite · " + msg))
        self._workers.append(worker)
        self.pool.start(worker)

    def _db_checked(self, result):
        ok, message = result
        db_name = Path(get_db_path()).name
        status_line = "●  SQLite connected" if ok else "●  SQLite unavailable"
        detail_line = db_name if ok else message
        self.db_status.setText(f"{status_line}\n{detail_line}")
        self.db_status.setToolTip(message)
        self.db_status.setProperty("connected", ok)
        self.db_status.style().unpolish(self.db_status)
        self.db_status.style().polish(self.db_status)

    def closeEvent(self, event):
        try:
            self.service.flush()
        except Exception:
            log.exception("Could not flush timetable storage.")
        event.accept()


def apply_theme(app: QApplication):
    if hasattr(app.styleHints(), "setColorScheme"):
        app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet("""
        * { font-family: "Segoe UI"; }
        QWidget { color: #18263D; font-size: 10pt; }
        QMainWindow, #AppShell, #MainArea, #PageScrollArea {
            background: #f3f4f5;
        }
        QScrollArea > QWidget > QWidget, #PageSurface {
            background: #F4F6F9;
        }
        QScrollArea { border: 0; background: #f3f4f5; }
        QScrollArea::viewport { background: #f3f4f5; border: 0; }

        #Sidebar { background: #272d37; border-right: 1px solid #383f4a; }
        #BrandMark {
            color: #FFFFFF; background: #566882; border-radius: 12px;
            font-size: 16pt; font-weight: 900;
            min-width: 42px; max-width: 42px; min-height: 42px; max-height: 42px;
        }
        #BrandName { color: #FFFFFF; font-size: 12pt; font-weight: 900; letter-spacing: 1.5px; }
        #BrandCaption { color: #b7bbc2; font-size: 6.5pt; font-weight: 800; letter-spacing: 1px; }
        #NavGroupLabel {
            color: #949aa3; font-size: 7pt; font-weight: 850;
            letter-spacing: 1.2px; padding: 15px 10px 6px;
        }
        QPushButton#NavButton {
            color: #d5d8dd; background: transparent;
            border: 1px solid transparent; border-left: 3px solid transparent;
            border-radius: 10px; text-align: left; padding: 10px 12px;
            font-size: 9.5pt; font-weight: 650;
        }
        QPushButton#NavButton:hover {
            color: #FFFFFF; background: #2e343d; border-color: #2B3C58;
        }
        QPushButton#NavButton:checked {
            color: #FFFFFF; background: #374354;
            border-color: #526074; border-left: 3px solid #a9b6c9;
        }
        QPushButton#NavButton:focus { border-color: #a9b6c9; }
        #SidebarRule { background: #293A54; }

        #Topbar { background: #FFFFFF; border-bottom: 1px solid #e2e4e8; }
        #Breadcrumb { color: #18263D; font-size: 10pt; font-weight: 850; letter-spacing: .9px; }
        #TopbarContext { color: #718097; font-size: 8.5pt; }
        #TopbarHint {
            color: #354660; background: #ebeef2; border: 1px solid #d4d9e0;
            border-radius: 999px; padding: 7px 13px; font-size: 8pt; font-weight: 800;
        }
        #DbStatus {
            color: #d4d7dc; background: #2f3640; border: 1px solid #64748B;
            border-radius: 10px; padding: 10px 12px; font-size: 8pt; font-weight: 700;
        }
        #DbStatus[connected="true"] {
            color: #bfcde1; background: #273345; border-color: #485b77;
        }

        #PageTitle { color: #292e36; font-size: 21pt; font-weight: 850; }
        #PageSubtitle, #Muted { color: #6f7378; font-size: 9pt; }
        #SectionTitle { color: #2e343d; font-size: 12pt; font-weight: 850; }
        QFrame#DashboardHero {
            background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                stop:0 #272d37, stop:.58 #374355, stop:1 #47566d);
            border: 1px solid #4e5868; border-radius: 19px;
        }
        #DashboardEyebrow { color: #bdc7d7; font-size: 7.5pt; font-weight: 850; letter-spacing: 1.2px; }
        #DashboardTitle { color: #FFFFFF; font-size: 23pt; font-weight: 900; letter-spacing: -.6px; }
        #DashboardSubtitle { color: #dadee3; font-size: 9.5pt; }
        QFrame#Card, QFrame#ModuleCard {
            background: #FFFFFF; border: 1px solid #dde0e4; border-radius: 15px;
        }
        QFrame#Card:hover, QFrame#ModuleCard:hover { border-color: #b3bac5; }
        #CardTitle, #ModuleTitle { color: #2e343d; font-size: 11.5pt; font-weight: 850; }
        #IconBadge {
            background: #eef0f3; border: 1px solid #dadfe7; border-radius: 12px;
            min-width: 40px; max-width: 40px; min-height: 40px; max-height: 40px;
        }
        #MetricLine {
            color: #4f545c; background: #f1f2f4; border: 1px solid #e2e4e8;
            border-radius: 8px; padding: 8px 10px; font-size: 8pt; font-weight: 700;
        }
        #StatusPill {
            color: #334869; background: #eceff3; border: 1px solid #cfd6e1;
            border-radius: 999px; padding: 4px 9px; font-size: 7pt; font-weight: 850;
        }
        #PlannedPill {
            color: #8C601B; background: #FFF5E2; border: 1px solid #F0D9AA;
            border-radius: 999px; padding: 4px 9px; font-size: 7pt; font-weight: 850;
        }

        #DialogPanel { background: #F8FAFD; border: 1px solid #DCE4EF; border-radius: 11px; }
        #DialogSection { color: #263B59; background: #EDF2F8; border: 1px solid #dde0e4; border-radius: 7px; padding: 6px 10px; font-weight: 750; }
        #CoPillWarn { color: #925B12; background: #FFF4D9; border: 1px solid #F1D18D; border-radius: 6px; padding: 3px 8px; font-size: 7.5pt; font-weight: 800; }
        #WarnBanner { color: #8C5410; background: #FFF7E8; border: 1px solid #F2D39B; border-radius: 9px; padding: 10px 13px; font-size: 9pt; font-weight: 650; }
        #InfoBanner { color: #2C5686; background: #ebeef2; border: 1px solid #d8dee6; border-radius: 9px; padding: 10px 13px; font-size: 9pt; font-weight: 650; }
        #EmptyHint { color: #687991; background: #F8FAFD; border: 1px dashed #C7D3E2; border-radius: 9px; padding: 11px 13px; font-size: 9pt; }
        #FieldLabel { color: #475569; font-size: 8.5pt; font-weight: 750; }

        QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit, QPlainTextEdit {
            color: #18263D; background: #FFFFFF; border: 1px solid #cbcfd6;
            border-radius: 8px; padding: 8px 10px; min-height: 21px;
            selection-background-color: #d8dee6; selection-color: #273344;
        }
        QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover, QDateEdit:hover, QPlainTextEdit:hover { border-color: #95a3b7; }
        QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QDateEdit:focus, QPlainTextEdit:focus { border: 1.5px solid #475d7f; }
        QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QDateEdit:disabled, QPlainTextEdit:disabled { color: #8794A7; background: #f0f1f3; border-color: #DCE3EC; }
        QComboBox::drop-down { width: 30px; background: #eef0f3; border-left: 1px solid #dde0e5; border-top-right-radius: 7px; border-bottom-right-radius: 7px; }
        QComboBox::down-arrow { image: none; width: 0; height: 0; }
        QComboBox QAbstractItemView { color: #18263D; background: #FFFFFF; border: 1px solid #cbcfd6; selection-background-color: #e9ecf0; selection-color: #2C5686; padding: 5px; }
        QSpinBox, QDoubleSpinBox { padding-right: 34px; }
        QSpinBox::up-button, QDoubleSpinBox::up-button { width: 28px; background: #eef0f3; border-left: 1px solid #dde0e5; border-bottom: 1px solid #dde0e5; border-top-right-radius: 7px; }
        QSpinBox::down-button, QDoubleSpinBox::down-button { width: 28px; background: #eef0f3; border-left: 1px solid #dde0e5; border-top: 1px solid #dde0e5; border-bottom-right-radius: 7px; }
        QSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover { background: #e4e8ed; }

        QPushButton, QPushButton#ActionButton {
            color: #263A56; background: #FFFFFF; border: 1px solid #C9D5E4;
            border-radius: 9px; padding: 9px 14px; font-weight: 750; min-height: 21px;
        }
        QPushButton:hover, QPushButton#ActionButton:hover { color: #2C5686; background: #eef0f3; border-color: #acb6c4; }
        QPushButton:pressed, QPushButton#ActionButton:pressed { background: #dfe3ea; border-color: #95a1b2; }
        QPushButton:focus, QPushButton#ActionButton:focus { border: 1.5px solid #475d7f; }
        QPushButton[primary="true"], QPushButton#ActionButton[primary="true"] { color: #FFFFFF; background: #334969; border: 1px solid #334969; font-weight: 800; }
        QPushButton[primary="true"]:hover, QPushButton#ActionButton[primary="true"]:hover { color: #FFFFFF; background: #283a54; border-color: #283a54; }
        QPushButton[primary="true"]:pressed, QPushButton#ActionButton[primary="true"]:pressed { color: #FFFFFF; background: #1f2d41; border-color: #1f2d41; }
        QPushButton[primary="true"]:disabled, QPushButton#ActionButton[primary="true"]:disabled { color: #E7EFFC; background: #8AADE0; border-color: #8AADE0; }
        QPushButton:disabled, QPushButton#ActionButton:disabled { color: #8794A7; background: #EEF2F6; border-color: #DCE3EC; }
        QToolButton { color: #2C405D; background: #FFFFFF; border: 1px solid #C8D4E3; border-radius: 8px; padding: 7px; }
        QToolButton:hover { color: #2C5686; background: #eef0f3; border-color: #acb6c4; }

        QTabWidget::pane { background: transparent; border: 0; margin-top: 10px; }
        QTabBar { background: #e8eaed; border: 1px solid #d6d9de; border-radius: 12px; padding: 5px; }
        QTabBar::tab {
            color: #475569; background: #f5f6f7; padding: 12px 18px;
            margin: 0 4px; border: 1px solid #d5d8dd; border-radius: 9px;
            font-size: 9.5pt; font-weight: 800; min-width: 125px;
        }
        QTabBar::tab:hover { color: #273344; background: #FFFFFF; border-color: #acb6c4; }
        QTabBar::tab:selected {
            color: #FFFFFF; background: #334969; border: 1px solid #273953;
        }
        QTableWidget, QTableWidget#AddedTopics, QTableWidget#MarksTable {
            color: #18263D; background: #FFFFFF; alternate-background-color: #f5f6f7;
            border: 1px solid #dde0e4; border-radius: 9px; gridline-color: #e2e4e8;
            selection-background-color: #dfe3ea; selection-color: #292e36; outline: 0;
        }
        QTableWidget::item { min-height: 34px; padding: 7px 10px; border-bottom: 1px solid #eceef1; }
        QTableWidget::item:hover { background: #ebeef2; }
        QHeaderView { background: #edeff2; border: 0; }
        QHeaderView::section { color: #475569; background: #edeff2; border: 0; border-right: 1px solid #dde0e4; border-bottom: 1px solid #d7dadf; padding: 10px 7px; font-size: 9pt; font-weight: 750; }
        QTableCornerButton::section { background: #edeff2; border: 0; border-right: 1px solid #dde0e4; border-bottom: 1px solid #d7dadf; }
        QTextBrowser#PaperPreview { color: #18263D; background: #f0f1f3; border: 1px solid #d9dce0; border-radius: 9px; padding: 5px; }

        QScrollBar:vertical { background: #eceef1; width: 10px; margin: 2px; border-radius: 5px; }
        QScrollBar::handle:vertical { background: #babec5; min-height: 28px; border-radius: 5px; }
        QScrollBar::handle:vertical:hover { background: #949aa3; }
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
        QScrollBar:horizontal { background: #eceef1; height: 10px; margin: 2px; border-radius: 5px; }
        QScrollBar::handle:horizontal { background: #babec5; min-width: 28px; border-radius: 5px; }
        QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
        QCheckBox { color: #475569; spacing: 8px; font-weight: 650; }
        QCheckBox::indicator { width: 17px; height: 17px; }
        QCheckBox::indicator:unchecked { background: #FFFFFF; border: 1px solid #91A0B3; border-radius: 4px; }
        QCheckBox::indicator:checked { background: #334969; border: 1px solid #334969; border-radius: 4px; }
        QProgressBar { color: #475569; background: #E5EBF3; border: 0; border-radius: 6px; text-align: center; min-height: 11px; }
        QProgressBar::chunk { background: #475d7f; border-radius: 6px; }
        QStatusBar { color: #66758C; background: #FFFFFF; border-top: 1px solid #E1E7F0; }
        QToolTip { color: #F8FAFF; background: #272d37; border: 1px solid #565e69; padding: 6px 9px; border-radius: 6px; }
        QDialog, QMessageBox { color: #18263D; background: #FFFFFF; }
        QDialog QLabel, QMessageBox QLabel { color: #18263D; }
    """)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app = QApplication(sys.argv)
    app.setApplicationName("College Management System")
    apply_theme(app)
    window = CMSWindow(build_timetable_service())
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
