"""PySide6 desktop interface for the College Management System."""

from __future__ import annotations

import csv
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
    QApplication, QAbstractSpinBox, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QFrame,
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
from co_marks import (
    ASSIGNMENT_MAX_MARKS,
    CO_OPTIONS,
    COMarksStore,
    EC_MAX_MARKS,
    MID_EXAMS,
    MID_PAPER_QUESTIONS,
    RecordedExamSummary,
    SHIFTS,
    StudentCOMarks,
    assignment_count_for_exam,
    co_options_for_exam,
    compute_student_totals,
    default_question_cos,
    exams_for_subject,
    format_mark,
    normalize_question_cos,
    parse_mark,
)
from db import check_connection, get_connection, get_db_path, load_env
from question_paper import (
    list_curriculums,
    list_exam_semesters,
    list_exam_syllabus,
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


def _icon_badge(icon_name: str, color: str = "#3152D8") -> QLabel:
    badge = QLabel()
    badge.setObjectName("IconBadge")
    badge.setAlignment(Qt.AlignCenter)
    badge.setPixmap(make_icon(icon_name, color, 20).pixmap(18, 18))
    return badge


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
                "Manage class schedules, generate C-23 mid-term question papers, and record CO marks from one desktop workspace.",
            )
        )

        primary_row = QHBoxLayout()
        primary_row.setSpacing(16)

        tt_card, tt_box = card(self)
        tt_top = QHBoxLayout()
        tt_top.setSpacing(10)
        tt_top.addWidget(_icon_badge("calendar"))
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
        tt_box.addStretch()
        tt_box.addWidget(self.tt_metrics)
        tt_btn = make_button("Open Timetable", True, "arrow-right")
        tt_btn.clicked.connect(lambda: self.navigate.emit("timetable"))
        tt_actions = QHBoxLayout()
        tt_actions.addWidget(tt_btn)
        tt_actions.addStretch()
        tt_box.addLayout(tt_actions)
        primary_row.addWidget(tt_card, 1)

        qp_card, qp_box = card(self)
        qp_top = QHBoxLayout()
        qp_top.setSpacing(10)
        qp_top.addWidget(_icon_badge("document"))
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
        qp_box.addStretch()
        qp_box.addWidget(qp_metrics)
        qp_btn = make_button("Open Exam Papers", True, "arrow-right")
        qp_btn.clicked.connect(lambda: self.navigate.emit("question_paper"))
        qp_actions = QHBoxLayout()
        qp_actions.addWidget(qp_btn)
        qp_actions.addStretch()
        qp_box.addLayout(qp_actions)
        primary_row.addWidget(qp_card, 1)

        co_card, co_box = card(self)
        co_top = QHBoxLayout()
        co_top.setSpacing(10)
        co_top.addWidget(_icon_badge("target"))
        co_title = QLabel("CO Marks Entry")
        co_title.setObjectName("ModuleTitle")
        co_badge = QLabel("READY")
        co_badge.setObjectName("StatusPill")
        co_top.addWidget(co_title)
        co_top.addStretch()
        co_top.addWidget(co_badge)
        co_box.addLayout(co_top)
        co_desc = QLabel(
            "Map each mid-term question to a Course Outcome and enter student marks, assignments, and EC1/EC2 by PIN."
        )
        co_desc.setObjectName("Muted")
        co_desc.setWordWrap(True)
        co_box.addWidget(co_desc)
        co_metrics = QLabel("40-mark mid format  ·  Mid 1–3  ·  CSV export")
        co_metrics.setObjectName("MetricLine")
        co_box.addStretch()
        co_box.addWidget(co_metrics)
        co_btn = make_button("Open CO Marks", True, "arrow-right")
        co_btn.clicked.connect(lambda: self.navigate.emit("co_entry"))
        co_actions = QHBoxLayout()
        co_actions.addWidget(co_btn)
        co_actions.addStretch()
        co_box.addLayout(co_actions)
        primary_row.addWidget(co_card, 1)

        root.addLayout(primary_row)

        planned_card, planned_box = card(self, "Planned modules")
        planned_grid = QGridLayout()
        planned_grid.setHorizontalSpacing(14)
        planned_grid.setVerticalSpacing(12)
        planned_modules = [
            ("Admissions", "Track student intake, cohorts, and enrollment records.", "admission"),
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
            planned_grid.addWidget(item, 0, i)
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
                item = QTableWidgetItem(str(value))
                if col in (0, 2, 3, 4):
                    item.setTextAlignment(Qt.AlignCenter)
                self.subject_table.setItem(row, col, item)
        self.staff_table.setRowCount(0)
        for f in ds.faculty:
            row = self.staff_table.rowCount()
            self.staff_table.insertRow(row)
            subj = ", ".join(next((s.code for s in ds.subjects if s.id == sid), str(sid)) for sid in f.subject_ids)
            for col, value in enumerate((f.employee_id, f.name, f.email, f.max_periods_per_day, subj)):
                item = QTableWidgetItem(str(value))
                if col in (0, 3):
                    item.setTextAlignment(Qt.AlignCenter)
                self.staff_table.setItem(row, col, item)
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
    """3-stage Exam Paper Generator: inputs -> selected syllabus summary -> question paper."""

    FIXED_DURATION = "1h 45 min"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.subject_catalog = list_master_subjects()
        self._selected_topic_ids: tuple[int, ...] = ()
        self._selected_topic_titles: tuple[str, ...] = ()
        self._selected_language: str = ""
        self.pool = QThreadPool.globalInstance()
        self._active_worker = None

        root = QVBoxLayout(self)
        root.setContentsMargins(32, 24, 32, 24)
        root.setSpacing(14)
        root.addWidget(
            heading(
                "Exam paper generator",
                "Select curriculum, semester, subject, and exam to automatically load its syllabus and generate a 40-mark paper (1h 45 min).",
            )
        )

        # Stage 1: Input fields
        inputs_card, inputs_box = card(self, "1. Exam inputs")
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(6)

        self.curriculum = SymbolComboBox()
        for code, start_year in list_curriculums():
            self.curriculum.addItem(f"{code} ({start_year})", code)
        default_curr = self.curriculum.findData("C23")
        if default_curr >= 0:
            self.curriculum.setCurrentIndex(default_curr)

        self.semester = SymbolComboBox()
        self.subject = SymbolComboBox()
        self.exam = SymbolComboBox()
        self.difficulty = SymbolComboBox()
        self.difficulty.addItems(["Easy", "Medium", "Hard"])

        for col, (label, widget) in enumerate((
            ("Curriculum", self.curriculum),
            ("Semester", self.semester),
            ("Subject", self.subject),
            ("Exam", self.exam),
            ("Difficulty", self.difficulty),
        )):
            lbl = QLabel(label)
            lbl.setObjectName("FieldLabel")
            grid.addWidget(lbl, 0, col)
            grid.addWidget(widget, 1, col)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 3)
        grid.setColumnStretch(3, 1)
        grid.setColumnStretch(4, 1)
        inputs_box.addLayout(grid)

        controls_row = QHBoxLayout()
        controls_row.setSpacing(12)
        self.programming = QCheckBox("Include programming questions")
        controls_row.addWidget(self.programming)
        controls_row.addStretch()
        self.generate_btn = make_button("Generate question paper", True, "sparkle")
        self.generate_btn.clicked.connect(self.generate)
        controls_row.addWidget(self.generate_btn)
        inputs_box.addLayout(controls_row)
        root.addWidget(inputs_card)

        # Stage 2: Selected summary
        summary_card, summary_box = card(self, "2. Selected exam & syllabus")
        meta_row = QHBoxLayout()
        meta_row.setSpacing(10)
        self.selected_meta = QLabel("Select a subject and exam above.")
        self.selected_meta.setObjectName("MetricLine")
        self.selected_meta.setWordWrap(True)
        self.duration_badge = QLabel(f"DURATION: {self.FIXED_DURATION.upper()}")
        self.duration_badge.setObjectName("TopbarHint")
        self.language_badge = QLabel("LANGUAGE: —")
        self.language_badge.setObjectName("TopbarHint")
        meta_row.addWidget(self.selected_meta, 1)
        meta_row.addWidget(self.language_badge)
        meta_row.addWidget(self.duration_badge)
        summary_box.addLayout(meta_row)

        self.selected_syllabus = QLabel("")
        self.selected_syllabus.setObjectName("Muted")
        self.selected_syllabus.setWordWrap(True)
        summary_box.addWidget(self.selected_syllabus)
        root.addWidget(summary_card)

        # Stage 3: Generated question paper
        preview_card, preview = card(self)
        preview_hdr = QHBoxLayout()
        preview_title = QLabel("3. Question paper preview")
        preview_title.setObjectName("CardTitle")
        self.preview_badge = QLabel("40 MARKS")
        self.preview_badge.setObjectName("StatusPill")
        self.export_btn = make_button("Export as text", icon_name="export")
        self.export_btn.clicked.connect(self.export)
        self.export_pdf_btn = make_button("Export PDF", True, "pdf")
        self.export_pdf_btn.clicked.connect(self.export_pdf)
        preview_hdr.addWidget(preview_title)
        preview_hdr.addSpacing(8)
        preview_hdr.addWidget(self.preview_badge)
        preview_hdr.addStretch()
        preview_hdr.addWidget(self.export_btn)
        preview_hdr.addWidget(self.export_pdf_btn)
        preview.addLayout(preview_hdr)

        self.preview = QTextBrowser()
        self.preview.setObjectName("PaperPreview")
        self.preview.setOpenLinks(False)
        self.preview.setMinimumHeight(320)
        self._paper_text = ""
        self.preview.setHtml(_question_paper_html(""))
        preview.addWidget(self.preview, 1)
        root.addWidget(preview_card, 1)

        self.curriculum.currentIndexChanged.connect(self._curriculum_changed)
        self.semester.currentIndexChanged.connect(self._semester_changed)
        self.subject.currentIndexChanged.connect(self._subject_changed)
        self.exam.currentIndexChanged.connect(self._refresh_selection_summary)
        self.difficulty.currentIndexChanged.connect(self._refresh_selection_summary)
        self.programming.stateChanged.connect(self._refresh_selection_summary)

        self._curriculum_changed()

    def _curriculum_changed(self, *_args):
        curriculum_code = str(self.curriculum.currentData() or "")
        semesters = list_exam_semesters(curriculum_code) if curriculum_code else ()
        self.semester.blockSignals(True)
        self.semester.clear()
        if semesters:
            self.semester.addItem("Select a semester…", None)
            for semester in semesters:
                self.semester.addItem(_semester_label(semester), semester)
            self.semester.setCurrentIndex(1)
        else:
            self.semester.addItem("No semesters", None)
        self.semester.blockSignals(False)
        self._semester_changed()

    def _semester_changed(self, *_args):
        curriculum_code = str(self.curriculum.currentData() or "")
        semester = self.semester.currentData()
        subjects = [
            item
            for item in self.subject_catalog
            if item.curriculum == curriculum_code and item.semester == semester
        ]
        self.subject.blockSignals(True)
        self.subject.clear()
        if subjects:
            self.subject.addItem("Select a subject…", None)
            for subject in subjects:
                self.subject.addItem(
                    f"{subject.code} — {subject.name}",
                    subject.code,
                )
        else:
            self.subject.addItem("No subjects available", None)
        self.subject.setCurrentIndex(0)
        self.subject.blockSignals(False)
        self._subject_changed()

    def _subject_changed(self, *_args):
        subject_code = str(self.subject.currentData() or "")
        semester = self.semester.currentData()
        self._selected_language = ""
        self.exam.blockSignals(True)
        self.exam.clear()
        if subject_code:
            subject = next(
                (item for item in self.subject_catalog if item.code == subject_code),
                None,
            )
            if subject and subject.programming_language:
                self._selected_language = subject.programming_language
            exams = exams_for_subject(subject_code, semester)
            self.exam.addItems(list(exams))
            self.exam.setCurrentIndex(0)
        else:
            self.exam.addItem("—")
        self.exam.blockSignals(False)
        self._refresh_selection_summary()

    def _refresh_selection_summary(self, *_args):
        curriculum_code = str(self.curriculum.currentData() or "")
        subject_code = str(self.subject.currentData() or "")
        exam_name = self.exam.currentText().strip()
        lang_text = self._selected_language or "None"
        self.language_badge.setText(f"LANGUAGE: {lang_text.upper()}")
        self._selected_topic_ids = ()
        self._selected_topic_titles = ()

        if not subject_code:
            self.selected_meta.setText(
                f"{curriculum_code or '—'}  ·  {self.semester.currentText()}  ·  Choose a subject to load exam syllabus."
            )
            self.selected_syllabus.setText("")
            return

        chapters = list_subject_chapters(subject_code)
        syllabus_rows = list_exam_syllabus(subject_code, exam_name)
        if syllabus_rows:
            entry = syllabus_rows[0]
            chapter_set = {
                token.strip()
                for token in entry.chapter_numbers.split(",")
                if token.strip()
            }
            matched = [
                ch for ch in chapters if str(ch.number) in chapter_set
            ] or list(chapters)
            self._selected_topic_ids = tuple(
                tid for ch in matched for tid in ch.topic_ids
            )
            self._selected_topic_titles = tuple(ch.title for ch in matched)
            ch_label = f"Chapters {entry.chapter_numbers}" if entry.chapter_numbers else "All syllabus topics"
            self.selected_syllabus.setText(
                f"Syllabus ({entry.exam_name}): {entry.syllabus_scope}  ·  {ch_label}"
                + (f"\nTopics: {entry.topics_summary}" if entry.topics_summary else "")
            )
        else:
            self._selected_topic_ids = tuple(
                tid for ch in chapters for tid in ch.topic_ids
            )
            self._selected_topic_titles = tuple(ch.title for ch in chapters)
            self.selected_syllabus.setText(
                "No unit-test syllabus range recorded for this exam — using all subject chapters."
            )

        prog_text = "With programming" if self.programming.isChecked() else "No programming"
        self.selected_meta.setText(
            f"{curriculum_code}  ·  {self.semester.currentText()}  ·  {self.subject.currentText()}  ·  {exam_name}  ·  {self.difficulty.currentText()}  ·  {prog_text}"
        )

    def generate(self):
        subject_code = str(self.subject.currentData() or "")
        if not subject_code:
            QMessageBox.information(self, "Exam paper", "Select a subject first.")
            return
        exam_name = self.exam.currentText().strip()
        values = {
            "subject": self.subject.currentText(),
            "subject_code": subject_code,
            "course": f"DCME ({self.curriculum.currentData()}) — {self.semester.currentText()} — {exam_name}",
            "duration": self.FIXED_DURATION,
            "difficulty": self.difficulty.currentText(),
            "programming_language": self._selected_language,
        }
        raw_topics = "\n".join(self._selected_topic_titles)
        selected_topic_ids = self._selected_topic_ids
        selected_topic_titles = self._selected_topic_titles
        include_programming = self.programming.isChecked()
        self.generate_btn.setEnabled(False)
        self.generate_btn.setText("Generating…")
        worker = FunctionWorker(
            lambda: produce_paper(
                values,
                raw_topics,
                (),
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


class _StudentMarksDialog(QDialog):
    """Prompt for CO marks, assignment marks, and common EC1/EC2 before adding a student PIN."""

    def __init__(
        self,
        pin: str,
        subtitle: str,
        question_cos: dict[str, str],
        parent: QWidget | None = None,
        assignment_count: int = 3,
        existing_ec: tuple[float | None, float | None] = (None, None),
        existing_marks: dict[str, float | None] | None = None,
        existing_assignments: dict[str, float | None] | None = None,
        submit_label: str = "Add student",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Enter marks · {pin}")
        self.setModal(True)
        self.setMinimumWidth(640)
        self.assignment_count = assignment_count
        self.inputs: dict[str, QLineEdit] = {}
        self.assignment_inputs: dict[str, QLineEdit] = {}
        self.parsed_marks: dict[str, float | None] = {}
        self.parsed_assignments: dict[str, float | None] = {}
        self.parsed_ec1: float | None = None
        self.parsed_ec2: float | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(14)

        title = QLabel(f"Enter marks for PIN {pin}")
        title.setObjectName("ModuleTitle")
        sub = QLabel(subtitle)
        sub.setObjectName("Muted")
        root.addWidget(title)
        root.addWidget(sub)

        columns = QHBoxLayout()
        columns.setSpacing(14)

        sec_a_box = QFrame(self)
        sec_a_box.setObjectName("DialogPanel")
        sec_a = QFormLayout(sec_a_box)
        sec_a.setContentsMargins(14, 12, 14, 12)
        sec_a.setSpacing(8)
        sec_a_title = QLabel("Section A (16 marks)")
        sec_a_title.setObjectName("DialogSection")
        sec_a.addRow(sec_a_title)

        sec_b_box = QFrame(self)
        sec_b_box.setObjectName("DialogPanel")
        sec_b = QFormLayout(sec_b_box)
        sec_b.setContentsMargins(14, 12, 14, 12)
        sec_b.setSpacing(8)
        sec_b_title = QLabel("Section B (24 marks · OR pairs)")
        sec_b_title.setObjectName("DialogSection")
        sec_b.addRow(sec_b_title)

        for q in MID_PAPER_QUESTIONS:
            initial = format_mark((existing_marks or {}).get(q.key))
            field = QLineEdit(initial)
            field.setPlaceholderText(f"0–{format_mark(q.max_marks)}")
            field.setMaximumWidth(110)
            self.inputs[q.key] = field
            lbl = QLabel(f"Q{q.label}  ({format_mark(q.max_marks)}m · {question_cos[q.key]})")
            lbl.setObjectName("FieldLabel")
            if q.section == "A":
                sec_a.addRow(lbl, field)
            else:
                sec_b.addRow(lbl, field)

        columns.addWidget(sec_a_box, 1)
        columns.addWidget(sec_b_box, 1)
        root.addLayout(columns)

        extra_columns = QHBoxLayout()
        extra_columns.setSpacing(14)

        assign_box = QFrame(self)
        assign_box.setObjectName("DialogPanel")
        assign_form = QFormLayout(assign_box)
        assign_form.setContentsMargins(14, 12, 14, 12)
        assign_form.setSpacing(8)
        assign_title = QLabel(f"Assignments ({format_mark(ASSIGNMENT_MAX_MARKS)}m each)")
        assign_title.setObjectName("DialogSection")
        assign_form.addRow(assign_title)
        for idx in range(1, assignment_count + 1):
            a_key = f"A{idx}"
            initial_a = format_mark((existing_assignments or {}).get(a_key))
            field = QLineEdit(initial_a)
            field.setPlaceholderText(f"0–{format_mark(ASSIGNMENT_MAX_MARKS)}")
            field.setMaximumWidth(110)
            self.assignment_inputs[a_key] = field
            lbl = QLabel(f"Assignment {idx}  ({format_mark(ASSIGNMENT_MAX_MARKS)}m)")
            lbl.setObjectName("FieldLabel")
            assign_form.addRow(lbl, field)

        ec_box = QFrame(self)
        ec_box.setObjectName("DialogPanel")
        ec_form = QFormLayout(ec_box)
        ec_form.setContentsMargins(14, 12, 14, 12)
        ec_form.setSpacing(8)
        ec_title = QLabel("Extra curricular (common)")
        ec_title.setObjectName("DialogSection")
        ec_form.addRow(ec_title)
        self.ec1_input = QLineEdit(format_mark(existing_ec[0]))
        self.ec1_input.setPlaceholderText(f"0–{format_mark(EC_MAX_MARKS)}")
        self.ec1_input.setMaximumWidth(110)
        self.ec2_input = QLineEdit(format_mark(existing_ec[1]))
        self.ec2_input.setPlaceholderText(f"0–{format_mark(EC_MAX_MARKS)}")
        self.ec2_input.setMaximumWidth(110)
        ec1_lbl = QLabel(f"EC1  ({format_mark(EC_MAX_MARKS)}m)")
        ec1_lbl.setObjectName("FieldLabel")
        ec2_lbl = QLabel(f"EC2  ({format_mark(EC_MAX_MARKS)}m)")
        ec2_lbl.setObjectName("FieldLabel")
        ec_form.addRow(ec1_lbl, self.ec1_input)
        ec_form.addRow(ec2_lbl, self.ec2_input)

        extra_columns.addWidget(assign_box, 1)
        extra_columns.addWidget(ec_box, 1)
        root.addLayout(extra_columns)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        cancel_btn = make_button("Cancel")
        cancel_btn.setAutoDefault(False)
        cancel_btn.setDefault(False)
        cancel_btn.clicked.connect(self.reject)
        save_btn = make_button(submit_label, True, "check")
        save_btn.setDefault(True)
        save_btn.setAutoDefault(True)
        save_btn.clicked.connect(self._submit)
        actions.addStretch()
        actions.addWidget(cancel_btn)
        actions.addWidget(save_btn)
        root.addLayout(actions)

    def _submit(self) -> None:
        collected: dict[str, float | None] = {}
        for q in MID_PAPER_QUESTIONS:
            try:
                collected[q.key] = parse_mark(self.inputs[q.key].text(), q.max_marks)
            except ValueError as exc:
                QMessageBox.warning(
                    self,
                    "Invalid marks",
                    f"Question {q.label}: {exc}",
                )
                self.inputs[q.key].setFocus()
                return

        collected_assignments: dict[str, float | None] = {}
        for idx in range(1, self.assignment_count + 1):
            a_key = f"A{idx}"
            try:
                collected_assignments[a_key] = parse_mark(
                    self.assignment_inputs[a_key].text(),
                    ASSIGNMENT_MAX_MARKS,
                )
            except ValueError as exc:
                QMessageBox.warning(
                    self,
                    "Invalid marks",
                    f"Assignment {idx}: {exc}",
                )
                self.assignment_inputs[a_key].setFocus()
                return

        try:
            ec1 = parse_mark(self.ec1_input.text(), EC_MAX_MARKS)
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid marks", f"EC1: {exc}")
            self.ec1_input.setFocus()
            return
        try:
            ec2 = parse_mark(self.ec2_input.text(), EC_MAX_MARKS)
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid marks", f"EC2: {exc}")
            self.ec2_input.setFocus()
            return

        self.parsed_marks = collected
        self.parsed_assignments = collected_assignments
        self.parsed_ec1 = ec1
        self.parsed_ec2 = ec2
        self.accept()


class _COFormatDialog(QDialog):
    """Prompt to assign a Course Outcome (CO1–CO6) to every mid-paper question."""

    def __init__(
        self,
        subtitle: str,
        question_cos: dict[str, str],
        parent: QWidget | None = None,
        allowed_cos: tuple[str, ...] = CO_OPTIONS,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Set question CO format")
        self.setModal(True)
        self.setMinimumWidth(620)
        self.selectors: dict[str, SymbolComboBox] = {}
        options = list(allowed_cos) or list(CO_OPTIONS)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(14)

        title = QLabel("Question CO format (40-mark mid paper)")
        title.setObjectName("ModuleTitle")
        sub = QLabel(subtitle)
        sub.setObjectName("Muted")
        root.addWidget(title)
        root.addWidget(sub)

        columns = QHBoxLayout()
        columns.setSpacing(14)

        sec_a_box = QFrame(self)
        sec_a_box.setObjectName("DialogPanel")
        sec_a = QFormLayout(sec_a_box)
        sec_a.setContentsMargins(14, 12, 14, 12)
        sec_a.setSpacing(8)
        sec_a_title = QLabel("Section A (16 marks)")
        sec_a_title.setObjectName("DialogSection")
        sec_a.addRow(sec_a_title)

        sec_b_box = QFrame(self)
        sec_b_box.setObjectName("DialogPanel")
        sec_b = QFormLayout(sec_b_box)
        sec_b.setContentsMargins(14, 12, 14, 12)
        sec_b.setSpacing(8)
        sec_b_title = QLabel("Section B (24 marks · OR pairs)")
        sec_b_title.setObjectName("DialogSection")
        sec_b.addRow(sec_b_title)

        for q in MID_PAPER_QUESTIONS:
            combo = SymbolComboBox()
            combo.addItems(options)
            current = question_cos.get(q.key, options[0])
            combo.setCurrentText(current if current in options else options[0])
            combo.setMinimumWidth(110)
            self.selectors[q.key] = combo
            lbl = QLabel(f"Q{q.label}  ({format_mark(q.max_marks)}m)")
            lbl.setObjectName("FieldLabel")
            if q.section == "A":
                sec_a.addRow(lbl, combo)
            else:
                sec_b.addRow(lbl, combo)

        columns.addWidget(sec_a_box, 1)
        columns.addWidget(sec_b_box, 1)
        root.addLayout(columns)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        cancel_btn = make_button("Cancel")
        cancel_btn.setAutoDefault(False)
        cancel_btn.setDefault(False)
        cancel_btn.clicked.connect(self.reject)
        save_btn = make_button("Save CO format", True, "check")
        save_btn.setDefault(True)
        save_btn.setAutoDefault(True)
        save_btn.clicked.connect(self.accept)
        actions.addStretch()
        actions.addWidget(cancel_btn)
        actions.addWidget(save_btn)
        root.addLayout(actions)

    def question_cos(self) -> dict[str, str]:
        return {
            q.key: self.selectors[q.key].currentText()
            for q in MID_PAPER_QUESTIONS
        }


class COMarksEntryPage(QWidget):
    """Recorded mid papers overview + CO mapping, assignments, and common EC1/EC2 entry."""

    _FIXED_COLS = 1
    _Q_COUNT = len(MID_PAPER_QUESTIONS)
    _TOTAL_COL = _FIXED_COLS + _Q_COUNT

    def __init__(self, store: COMarksStore | None = None, parent=None):
        super().__init__(parent)
        self.store = store or COMarksStore()
        self.subject_catalog = list_master_subjects()
        self._recorded_exams: list[RecordedExamSummary] = []
        self._students: list[StudentCOMarks] = []
        self._question_cos: dict[str, str] = default_question_cos()
        self._co_format_set: bool = False
        self._active_cos: tuple[str, ...] = ("CO1",)
        self._assignment_count: int = 3
        self._loading = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.view_stack = QStackedWidget()
        outer.addWidget(self.view_stack)

        self.list_view = self._build_list_view()
        self.entry_view = self._build_entry_view()
        self.view_stack.addWidget(self.list_view)
        self.view_stack.addWidget(self.entry_view)

        self._semester_changed()
        self.show_recorded_list()

    def _build_list_view(self) -> QWidget:
        view = QWidget()
        root = QVBoxLayout(view)
        root.setContentsMargins(32, 24, 32, 24)
        root.setSpacing(14)

        header_row = QHBoxLayout()
        header_row.addWidget(
            heading(
                "CO Marks Entry",
                "Recorded mid papers are listed below. Add a new CO entry or open an existing paper to add more student marks.",
            ),
            1,
        )
        self.add_co_entry_btn = make_button("Add CO Entry", True, "plus")
        self.add_co_entry_btn.clicked.connect(self.open_add_co_entry)
        header_row.addWidget(self.add_co_entry_btn, 0, Qt.AlignTop)
        root.addLayout(header_row)

        stats_row = QHBoxLayout()
        stats_row.setSpacing(12)
        self.stat_papers = QLabel("0 papers")
        self.stat_students = QLabel("0 students")
        self.stat_subjects = QLabel("0 subjects")
        for caption, value_lbl, icon_name in (
            ("RECORDED PAPERS", self.stat_papers, "document"),
            ("STUDENT ENTRIES", self.stat_students, "chart"),
            ("SUBJECTS COVERED", self.stat_subjects, "book"),
        ):
            stat_card, stat_box = card(view)
            stat_box.setContentsMargins(16, 12, 16, 12)
            row = QHBoxLayout()
            row.setSpacing(12)
            row.addWidget(_icon_badge(icon_name))
            text_col = QVBoxLayout()
            text_col.setSpacing(2)
            cap = QLabel(caption)
            cap.setObjectName("Breadcrumb")
            value_lbl.setObjectName("ModuleTitle")
            text_col.addWidget(cap)
            text_col.addWidget(value_lbl)
            row.addLayout(text_col, 1)
            stat_box.addLayout(row)
            stats_row.addWidget(stat_card, 1)
        root.addLayout(stats_row)

        rec_card, rec_box = card(view, "Recorded mid papers")
        bar = QHBoxLayout()
        bar.setSpacing(10)
        self.open_exam_btn = make_button("Open selected", icon_name="arrow-right")
        self.open_exam_btn.clicked.connect(self._open_selected_recorded_exam)
        self.delete_exam_btn = make_button("Delete selected", icon_name="trash")
        self.delete_exam_btn.clicked.connect(self.delete_selected_exam)
        self.recorded_count_label = QLabel("0 recorded paper(s)")
        self.recorded_count_label.setObjectName("TopbarHint")
        bar.addWidget(self.open_exam_btn)
        bar.addWidget(self.delete_exam_btn)
        bar.addStretch()
        bar.addWidget(self.recorded_count_label)
        rec_box.addLayout(bar)

        self.empty_recorded_hint = QLabel(
            "No mid papers recorded yet. Click 'Add CO Entry' above to configure a CO format and start entering marks."
        )
        self.empty_recorded_hint.setObjectName("EmptyHint")
        self.empty_recorded_hint.setWordWrap(True)
        rec_box.addWidget(self.empty_recorded_hint)

        self.recorded_table = QTableWidget(0, 6)
        self.recorded_table.setHorizontalHeaderLabels(
            ["Academic year", "Semester", "Shift", "Subject", "Mid exam", "Students"]
        )
        self.recorded_table.verticalHeader().hide()
        self.recorded_table.verticalHeader().setDefaultSectionSize(42)
        self.recorded_table.setShowGrid(True)
        self.recorded_table.setAlternatingRowColors(True)
        self.recorded_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.recorded_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.recorded_table.setMinimumHeight(260)
        r_header = self.recorded_table.horizontalHeader()
        r_header.setMinimumHeight(38)
        r_header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        r_header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        r_header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        r_header.setSectionResizeMode(3, QHeaderView.Stretch)
        r_header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        r_header.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        self.recorded_table.cellDoubleClicked.connect(
            lambda row, _col: self.open_recorded_exam(row)
        )
        rec_box.addWidget(self.recorded_table, 1)
        root.addWidget(rec_card, 1)
        return view

    def _build_entry_view(self) -> QWidget:
        view = QWidget()
        root = QVBoxLayout(view)
        root.setContentsMargins(32, 24, 32, 24)
        root.setSpacing(14)

        header_row = QHBoxLayout()
        header_row.addWidget(
            heading(
                "CO Marks Entry",
                "Select exam details, configure the question CO format, and record marks, assignments, and common EC1/EC2 per PIN.",
            ),
            1,
        )
        self.back_btn = make_button("Back to recorded papers")
        self.back_btn.clicked.connect(self.show_recorded_list)
        header_row.addWidget(self.back_btn, 0, Qt.AlignTop)
        root.addLayout(header_row)

        ctx_card, ctx_box = card(view, "1. Exam selection")
        ctx_grid = QGridLayout()
        ctx_grid.setHorizontalSpacing(12)
        ctx_grid.setVerticalSpacing(6)

        self.year = SymbolComboBox()
        self.year.setEditable(True)
        self.year.addItems(["2024-25", "2025-26", "2026-27", "2027-28"])
        self.year.setCurrentText("2026-27")

        self.semester = SymbolComboBox()
        for sem in sorted({s.semester for s in self.subject_catalog}):
            self.semester.addItem(_semester_label(sem), sem)

        self.shift = SymbolComboBox()
        self.shift.addItems(list(SHIFTS))

        self.subject = SymbolComboBox()

        self.mid_exam = SymbolComboBox()

        for col, (label, widget) in enumerate((
            ("Academic year", self.year),
            ("Semester", self.semester),
            ("Shift", self.shift),
            ("Subject", self.subject),
            ("Mid exam", self.mid_exam),
        )):
            lbl = QLabel(label)
            lbl.setObjectName("FieldLabel")
            ctx_grid.addWidget(lbl, 0, col)
            ctx_grid.addWidget(widget, 1, col)
        ctx_grid.setColumnStretch(0, 1)
        ctx_grid.setColumnStretch(1, 1)
        ctx_grid.setColumnStretch(2, 1)
        ctx_grid.setColumnStretch(3, 2)
        ctx_grid.setColumnStretch(4, 1)
        ctx_box.addLayout(ctx_grid)

        hint_row = QHBoxLayout()
        hint_row.setSpacing(10)
        self.syllabus_hint = QLabel("")
        self.syllabus_hint.setObjectName("MetricLine")
        self.syllabus_hint.setWordWrap(True)
        self.assign_badge = QLabel("3 ASSIGNMENTS · 5M EACH")
        self.assign_badge.setObjectName("TopbarHint")
        hint_row.addWidget(self.syllabus_hint, 1)
        hint_row.addWidget(self.assign_badge)
        ctx_box.addLayout(hint_row)
        root.addWidget(ctx_card)

        co_card, co_box = card(view)
        co_hdr = QHBoxLayout()
        co_title = QLabel("2. Question CO format (40-mark mid paper)")
        co_title.setObjectName("CardTitle")
        self.co_status_pill = QLabel("REQUIRED")
        self.co_status_pill.setObjectName("CoPillWarn")
        self.edit_co_btn = make_button("Set CO format", True, "target")
        self.edit_co_btn.clicked.connect(self.edit_co_format)
        co_hdr.addWidget(co_title)
        co_hdr.addSpacing(8)
        co_hdr.addWidget(self.co_status_pill)
        co_hdr.addStretch()
        co_hdr.addWidget(self.edit_co_btn)
        co_box.addLayout(co_hdr)

        self.co_summary = QLabel("")
        self.co_summary.setObjectName("WarnBanner")
        self.co_summary.setWordWrap(True)
        co_box.addWidget(self.co_summary)
        root.addWidget(co_card)

        marks_card, marks_box = card(view)
        marks_hdr = QHBoxLayout()
        marks_title = QLabel("3. Student marks by PIN")
        marks_title.setObjectName("CardTitle")
        self.exam_status = QLabel("Ready")
        self.exam_status.setObjectName("TopbarHint")
        legend_total = QLabel("Total / 40")
        legend_total.setStyleSheet("color:#1E3A8A;background:#EFF6FF;border:1px solid #BFDBFE;border-radius:5px;padding:2px 7px;font-size:7.5pt;font-weight:700;")
        legend_assign = QLabel("Assignments / 5")
        legend_assign.setStyleSheet("color:#166534;background:#F0FDF4;border:1px solid #BBF7D0;border-radius:5px;padding:2px 7px;font-size:7.5pt;font-weight:700;")
        legend_ec = QLabel("EC1–EC2 (common)")
        legend_ec.setStyleSheet("color:#854D0E;background:#FEFCE8;border:1px solid #FDE68A;border-radius:5px;padding:2px 7px;font-size:7.5pt;font-weight:700;")
        marks_hdr.addWidget(marks_title)
        marks_hdr.addSpacing(8)
        marks_hdr.addWidget(self.exam_status)
        marks_hdr.addStretch()
        marks_hdr.addWidget(legend_total)
        marks_hdr.addWidget(legend_assign)
        marks_hdr.addWidget(legend_ec)
        marks_box.addLayout(marks_hdr)

        bar = QHBoxLayout()
        bar.setSpacing(10)
        self.pin_input = QLineEdit()
        self.pin_input.setPlaceholderText("PIN (e.g. 23001-CM-001)")
        self.pin_input.setMaximumWidth(210)
        self.pin_input.returnPressed.connect(self.add_student)
        self.add_student_btn = make_button("Add student", False, "plus")
        self.add_student_btn.clicked.connect(self.add_student)
        self.edit_student_btn = make_button("Edit selected", icon_name="document")
        self.edit_student_btn.clicked.connect(self.edit_selected_student)
        self.delete_student_btn = make_button("Delete selected", icon_name="trash")
        self.delete_student_btn.clicked.connect(self.delete_selected_student)
        self.export_csv_btn = make_button("Export CSV", icon_name="export")
        self.export_csv_btn.clicked.connect(self.export_csv)
        bar.addWidget(self.pin_input)
        bar.addWidget(self.add_student_btn)
        bar.addWidget(self.edit_student_btn)
        bar.addWidget(self.delete_student_btn)
        bar.addStretch()
        bar.addWidget(self.export_csv_btn)
        marks_box.addLayout(bar)

        self.marks_table = QTableWidget(0, self._TOTAL_COL + 1)
        self.marks_table.setObjectName("MarksTable")
        self.marks_table.verticalHeader().hide()
        self.marks_table.verticalHeader().setDefaultSectionSize(42)
        self.marks_table.setShowGrid(True)
        self.marks_table.setAlternatingRowColors(True)
        self.marks_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.marks_table.setMinimumHeight(230)
        self.marks_table.cellChanged.connect(self._on_cell_changed)
        marks_box.addWidget(self.marks_table, 1)
        root.addWidget(marks_card, 1)

        self.semester.currentIndexChanged.connect(self._semester_changed)
        self.year.currentTextChanged.connect(self._load_exam_data)
        self.shift.currentIndexChanged.connect(self._load_exam_data)
        self.subject.currentIndexChanged.connect(self._subject_changed)
        self.mid_exam.currentIndexChanged.connect(self._load_exam_data)
        return view

    def refresh_recorded_list(self) -> None:
        self._recorded_exams = self.store.list_recorded_exams()
        subject_names = {s.code: s.name for s in self.subject_catalog}
        self.recorded_table.setRowCount(0)
        for rec in self._recorded_exams:
            row = self.recorded_table.rowCount()
            self.recorded_table.insertRow(row)
            subj_label = (
                f"{rec.subject_code} — {subject_names[rec.subject_code]}"
                if rec.subject_code in subject_names
                else rec.subject_code
            )
            values = (
                rec.academic_year,
                _semester_label(rec.semester),
                rec.shift,
                subj_label,
                rec.mid_exam,
                str(rec.student_count),
            )
            for col, text in enumerate(values):
                item = QTableWidgetItem(text)
                if col in (0, 1, 2, 4, 5):
                    item.setTextAlignment(Qt.AlignCenter)
                if col in (3, 5):
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                self.recorded_table.setItem(row, col, item)
        total_students = sum(rec.student_count for rec in self._recorded_exams)
        unique_subjects = len({rec.subject_code for rec in self._recorded_exams})
        self.stat_papers.setText(f"{len(self._recorded_exams)}")
        self.stat_students.setText(f"{total_students}")
        self.stat_subjects.setText(f"{unique_subjects}")
        self.empty_recorded_hint.setVisible(not self._recorded_exams)
        self.recorded_count_label.setText(f"{len(self._recorded_exams)} recorded paper(s)")

    def show_recorded_list(self) -> None:
        self.refresh_recorded_list()
        self.view_stack.setCurrentWidget(self.list_view)

    def open_add_co_entry(self) -> None:
        self._load_exam_data()
        self.view_stack.setCurrentWidget(self.entry_view)

    def _open_selected_recorded_exam(self) -> None:
        row = self.recorded_table.currentRow()
        if row < 0:
            QMessageBox.information(self, "CO Marks Entry", "Select a recorded paper to open.")
            return
        self.open_recorded_exam(row)

    def open_recorded_exam(self, row: int) -> None:
        if row < 0 or row >= len(self._recorded_exams):
            return
        rec = self._recorded_exams[row]
        self.year.blockSignals(True)
        self.year.setCurrentText(rec.academic_year)
        self.year.blockSignals(False)
        self.shift.blockSignals(True)
        self.shift.setCurrentText(rec.shift)
        self.shift.blockSignals(False)
        self.semester.blockSignals(True)
        sem_idx = self.semester.findData(rec.semester)
        if sem_idx >= 0:
            self.semester.setCurrentIndex(sem_idx)
        self.semester.blockSignals(False)

        subjects = [s for s in self.subject_catalog if s.semester == rec.semester]
        self.subject.blockSignals(True)
        self.subject.clear()
        for subj in subjects:
            self.subject.addItem(f"{subj.code} — {subj.name}", subj.code)
        subj_idx = self.subject.findData(rec.subject_code)
        if subj_idx >= 0:
            self.subject.setCurrentIndex(subj_idx)
        self.subject.blockSignals(False)

        exams = exams_for_subject(rec.subject_code, rec.semester)
        self.mid_exam.blockSignals(True)
        self.mid_exam.clear()
        self.mid_exam.addItems(list(exams))
        if rec.mid_exam in exams:
            self.mid_exam.setCurrentText(rec.mid_exam)
        self.mid_exam.blockSignals(False)

        self._load_exam_data()
        self.view_stack.setCurrentWidget(self.entry_view)

    def delete_selected_exam(self) -> None:
        row = self.recorded_table.currentRow()
        if row < 0 or row >= len(self._recorded_exams):
            return
        rec = self._recorded_exams[row]
        answer = QMessageBox.question(
            self,
            "Delete recorded paper",
            f"Delete recorded marks for {rec.subject_code} · {rec.mid_exam} ({rec.academic_year})?",
        )
        if answer != QMessageBox.Yes:
            return
        self.store.delete_exam(
            rec.academic_year,
            rec.semester,
            rec.shift,
            rec.subject_code,
            rec.mid_exam,
        )
        self.refresh_recorded_list()

    def _exam_key(self) -> tuple[str, int, str, str, str] | None:
        year = self.year.currentText().strip()
        sem = self.semester.currentData()
        shift = self.shift.currentText().strip()
        subj = self.subject.currentData()
        mid = self.mid_exam.currentText().strip()
        if not (year and sem and shift and subj and mid):
            return None
        return (year, int(sem), shift, str(subj), mid)

    def _semester_changed(self, *_args):
        sem = self.semester.currentData()
        subjects = [s for s in self.subject_catalog if s.semester == sem]
        self.subject.blockSignals(True)
        self.subject.clear()
        for subj in subjects:
            self.subject.addItem(f"{subj.code} — {subj.name}", subj.code)
        self.subject.setCurrentIndex(0)
        self.subject.blockSignals(False)
        self._subject_changed()

    def _subject_changed(self, *_args):
        sem = self.semester.currentData()
        subj = str(self.subject.currentData() or "")
        exams = exams_for_subject(subj, sem)
        previous_mid = self.mid_exam.currentText()
        self.mid_exam.blockSignals(True)
        self.mid_exam.clear()
        self.mid_exam.addItems(list(exams))
        if previous_mid in exams:
            self.mid_exam.setCurrentText(previous_mid)
        else:
            self.mid_exam.setCurrentIndex(0)
        self.mid_exam.blockSignals(False)
        self._load_exam_data()

    def current_question_cos(self) -> dict[str, str]:
        return dict(self._question_cos)

    def _set_button_primary(self, button: QPushButton, primary: bool, icon_name: str) -> None:
        button.setProperty("primary", primary)
        button.setIcon(make_icon(icon_name, "#FFFFFF" if primary else "#3152D8"))
        button.style().unpolish(button)
        button.style().polish(button)

    def _refresh_co_summary(self) -> None:
        if not self._co_format_set:
            self.co_status_pill.setText("REQUIRED")
            self.co_status_pill.setObjectName("CoPillWarn")
            self.co_status_pill.style().unpolish(self.co_status_pill)
            self.co_status_pill.style().polish(self.co_status_pill)
            self.co_summary.setObjectName("WarnBanner")
            self.co_summary.style().unpolish(self.co_summary)
            self.co_summary.style().polish(self.co_summary)
            self.co_summary.setText(
                "CO format not set yet — click 'Set CO format' before adding student marks."
            )
            self.edit_co_btn.setText("Set CO format")
            self._set_button_primary(self.edit_co_btn, True, "target")
            self._set_button_primary(self.add_student_btn, False, "plus")
            return

        self.co_status_pill.setText("FORMAT SET")
        self.co_status_pill.setObjectName("StatusPill")
        self.co_status_pill.style().unpolish(self.co_status_pill)
        self.co_status_pill.style().polish(self.co_status_pill)
        self.co_summary.setObjectName("MetricLine")
        self.co_summary.style().unpolish(self.co_summary)
        self.co_summary.style().polish(self.co_summary)
        sec_a = "  ·  ".join(
            f"{q.label}: {self._question_cos[q.key]}"
            for q in MID_PAPER_QUESTIONS
            if q.section == "A"
        )
        sec_b = "  ·  ".join(
            f"{q.label}: {self._question_cos[q.key]}"
            for q in MID_PAPER_QUESTIONS
            if q.section == "B"
        )
        self.co_summary.setText(f"Section A — {sec_a}\nSection B — {sec_b}")
        self.edit_co_btn.setText("Edit CO format")
        self._set_button_primary(self.edit_co_btn, False, "target")
        self._set_button_primary(self.add_student_btn, True, "plus")

    def _load_exam_data(self, *_args):
        key = self._exam_key()
        if not key:
            return
        self._loading = True
        try:
            self._assignment_count = assignment_count_for_exam(key[3], key[4])
            self._co_format_set = self.store.has_co_format(*key)
            question_cos, students = self.store.load_exam(*key)
            self._question_cos = question_cos
            self._refresh_co_summary()
            self._students = students
            self._rebuild_table()
            if not self._co_format_set:
                self.exam_status.setText("Set CO format first")
            elif self._students:
                self.exam_status.setText(
                    f"Existing record loaded · {len(self._students)} student(s) (you can add more)"
                )
            else:
                self.exam_status.setText("No students recorded yet")
            syllabus_rows = list_exam_syllabus(key[3], key[4])
            self.assign_badge.setText(f"{self._assignment_count} ASSIGNMENTS · 5M EACH")
            if syllabus_rows:
                entry = syllabus_rows[0]
                has_chapters_text = "chapter" in entry.syllabus_scope.casefold()
                ch = (
                    f"  ·  Chapters {entry.chapter_numbers}"
                    if entry.chapter_numbers and not has_chapters_text
                    else ""
                )
                self.syllabus_hint.setText(
                    f"Syllabus ({entry.exam_name}): {entry.syllabus_scope}{ch}"
                )
            else:
                self.syllabus_hint.setText(
                    "No unit-test syllabus range recorded for this exam."
                )
        finally:
            self._loading = False

    def _assign_start_col(self) -> int:
        return self._TOTAL_COL + 1

    def _ec_start_col(self) -> int:
        return self._assign_start_col() + self._assignment_count

    def apply_question_cos(self, question_cos: dict[str, str]) -> None:
        key = self._exam_key()
        if not key:
            return
        self._question_cos = normalize_question_cos(question_cos)
        self.store.save_question_cos(*key, self._question_cos)
        self._co_format_set = True
        self._refresh_co_summary()
        self._loading = True
        try:
            self._rebuild_table()
        finally:
            self._loading = False
        self.exam_status.setText(f"CO format saved · {len(self._students)} student(s)")

    def edit_co_format(self) -> None:
        key = self._exam_key()
        if not key:
            QMessageBox.information(self, "CO Marks Entry", "Select year, semester, shift, subject, and mid exam first.")
            return
        year, sem, _shift, subj, mid = key
        subtitle = f"{subj}  ·  {_semester_label(sem)}  ·  {mid}  ·  {year}  (shared across shifts)"
        allowed_cos = co_options_for_exam(subj, mid)
        dialog = _COFormatDialog(
            subtitle,
            self._question_cos,
            self,
            allowed_cos=allowed_cos,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.apply_question_cos(dialog.question_cos())

    def _rebuild_table(self):
        q_cos = self.current_question_cos()
        headers = ["PIN"]
        headers.extend(f"{q.label}\n{q_cos[q.key]}" for q in MID_PAPER_QUESTIONS)
        headers.append("Total\n/ 40")
        headers.extend(f"A{i}\n/5" for i in range(1, self._assignment_count + 1))
        headers.extend(["EC1", "EC2"])

        self.marks_table.setRowCount(0)
        self.marks_table.setColumnCount(len(headers))
        self.marks_table.setHorizontalHeaderLabels(headers)

        header = self.marks_table.horizontalHeader()
        header.setMinimumHeight(46)
        header.setMinimumSectionSize(44)
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        for col in range(1, len(headers)):
            header.setSectionResizeMode(col, QHeaderView.Stretch)

        for student in self._students:
            row = self.marks_table.rowCount()
            self.marks_table.insertRow(row)
            self._populate_row(row, student, q_cos)

    def _populate_row(
        self,
        row: int,
        student: StudentCOMarks,
        q_cos: dict[str, str],
    ) -> None:
        pin_item = QTableWidgetItem(student.pin)
        pin_item.setFlags(pin_item.flags() & ~Qt.ItemIsEditable)
        pin_item.setTextAlignment(Qt.AlignCenter)
        pin_font = pin_item.font()
        pin_font.setBold(True)
        pin_item.setFont(pin_font)
        self.marks_table.setItem(row, 0, pin_item)

        for idx, q in enumerate(MID_PAPER_QUESTIONS):
            val = student.marks.get(q.key)
            item = QTableWidgetItem(format_mark(val))
            item.setTextAlignment(Qt.AlignCenter)
            self.marks_table.setItem(row, self._FIXED_COLS + idx, item)

        self._update_row_totals(row, student, q_cos)

        assign_col = self._assign_start_col()
        assign_bg = QColor("#F0FDF4")
        assign_fg = QColor("#166534")
        for idx in range(self._assignment_count):
            a_key = f"A{idx + 1}"
            item = QTableWidgetItem(format_mark(student.assignments.get(a_key)))
            item.setTextAlignment(Qt.AlignCenter)
            item.setBackground(assign_bg)
            item.setForeground(assign_fg)
            self.marks_table.setItem(row, assign_col + idx, item)

        ec_col = self._ec_start_col()
        ec_bg = QColor("#FEFCE8")
        ec_fg = QColor("#854D0E")
        for idx, ec_val in enumerate((student.ec1, student.ec2)):
            item = QTableWidgetItem(format_mark(ec_val))
            item.setTextAlignment(Qt.AlignCenter)
            item.setBackground(ec_bg)
            item.setForeground(ec_fg)
            self.marks_table.setItem(row, ec_col + idx, item)

    def _update_row_totals(
        self,
        row: int,
        student: StudentCOMarks,
        q_cos: dict[str, str],
    ) -> None:
        total, _co_totals = compute_student_totals(q_cos, student.marks)
        total_item = QTableWidgetItem(format_mark(total))
        total_item.setTextAlignment(Qt.AlignCenter)
        total_item.setFlags(total_item.flags() & ~Qt.ItemIsEditable)
        total_item.setBackground(QColor("#EFF6FF"))
        total_item.setForeground(QColor("#1E3A8A"))
        font = total_item.font()
        font.setBold(True)
        total_item.setFont(font)
        self.marks_table.setItem(row, self._TOTAL_COL, total_item)

    def _on_cell_changed(self, row: int, col: int):
        if self._loading or row < 0 or row >= len(self._students):
            return
        key = self._exam_key()
        if not key:
            return
        student = self._students[row]
        item = self.marks_table.item(row, col)
        if item is None:
            return

        assign_col = self._assign_start_col()
        ec_col = self._ec_start_col()

        # Question marks
        if self._FIXED_COLS <= col < self._TOTAL_COL:
            q = MID_PAPER_QUESTIONS[col - self._FIXED_COLS]
            try:
                parsed = parse_mark(item.text(), q.max_marks)
            except ValueError as exc:
                QMessageBox.warning(self, "Invalid marks", f"Question {q.label}: {exc}")
                self._loading = True
                try:
                    item.setText(format_mark(student.marks.get(q.key)))
                finally:
                    self._loading = False
                return
            new_marks = dict(student.marks)
            new_marks[q.key] = parsed
            updated = StudentCOMarks(
                pin=student.pin,
                marks=new_marks,
                assignments=dict(student.assignments),
                ec1=student.ec1,
                ec2=student.ec2,
            )
            self._students[row] = updated
            self._loading = True
            try:
                item.setText(format_mark(parsed))
                self._update_row_totals(row, updated, self.current_question_cos())
            finally:
                self._loading = False
            self.store.upsert_student_marks(
                *key, updated.pin, updated.marks, updated.assignments
            )
            self.exam_status.setText(f"Saved {updated.pin}")
            return

        # Assignment marks
        if assign_col <= col < ec_col:
            idx = col - assign_col + 1
            a_key = f"A{idx}"
            try:
                parsed = parse_mark(item.text(), ASSIGNMENT_MAX_MARKS)
            except ValueError as exc:
                QMessageBox.warning(self, "Invalid marks", f"Assignment {idx}: {exc}")
                self._loading = True
                try:
                    item.setText(format_mark(student.assignments.get(a_key)))
                finally:
                    self._loading = False
                return
            new_assignments = dict(student.assignments)
            new_assignments[a_key] = parsed
            updated = StudentCOMarks(
                pin=student.pin,
                marks=dict(student.marks),
                assignments=new_assignments,
                ec1=student.ec1,
                ec2=student.ec2,
            )
            self._students[row] = updated
            self._loading = True
            try:
                item.setText(format_mark(parsed))
            finally:
                self._loading = False
            self.store.upsert_student_marks(
                *key, updated.pin, updated.marks, updated.assignments
            )
            self.exam_status.setText(f"Saved {updated.pin} ({a_key})")
            return

        # Common EC1 / EC2 marks
        if ec_col <= col < ec_col + 2:
            ec_label = "EC1" if col == ec_col else "EC2"
            prev = student.ec1 if col == ec_col else student.ec2
            try:
                parsed = parse_mark(item.text(), EC_MAX_MARKS)
            except ValueError as exc:
                QMessageBox.warning(self, "Invalid marks", f"{ec_label}: {exc}")
                self._loading = True
                try:
                    item.setText(format_mark(prev))
                finally:
                    self._loading = False
                return
            new_ec1 = parsed if col == ec_col else student.ec1
            new_ec2 = parsed if col == ec_col + 1 else student.ec2
            updated = StudentCOMarks(
                pin=student.pin,
                marks=dict(student.marks),
                assignments=dict(student.assignments),
                ec1=new_ec1,
                ec2=new_ec2,
            )
            self._students[row] = updated
            self._loading = True
            try:
                item.setText(format_mark(parsed))
            finally:
                self._loading = False
            self.store.upsert_student_ec(updated.pin, new_ec1, new_ec2)
            self.exam_status.setText(f"Saved common {ec_label} for {updated.pin}")

    def _prompt_student_marks(
        self,
        pin: str,
        key: tuple[str, int, str, str, str],
        q_cos: dict[str, str],
        existing_student: StudentCOMarks | None = None,
    ) -> tuple[dict[str, float | None], dict[str, float | None], float | None, float | None] | None:
        year, sem, shift, subj, mid = key
        subtitle = f"{subj}  ·  {_semester_label(sem)}  ·  {shift}  ·  {mid}  ·  {year}"
        existing_ec = (
            (existing_student.ec1, existing_student.ec2)
            if existing_student is not None
            else self.store.get_student_ec(pin)
        )
        dialog = _StudentMarksDialog(
            pin,
            subtitle,
            q_cos,
            self,
            assignment_count=self._assignment_count,
            existing_ec=existing_ec,
            existing_marks=existing_student.marks if existing_student else None,
            existing_assignments=existing_student.assignments if existing_student else None,
            submit_label="Save marks" if existing_student else "Add student",
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return (
            dialog.parsed_marks,
            dialog.parsed_assignments,
            dialog.parsed_ec1,
            dialog.parsed_ec2,
        )

    def add_student(self):
        key = self._exam_key()
        if not key:
            QMessageBox.information(self, "CO Marks Entry", "Select year, semester, shift, subject, and mid exam first.")
            return
        if not self._co_format_set:
            QMessageBox.warning(
                self,
                "CO format required",
                "Please set and save the CO format for this mid paper before adding student marks.",
            )
            return
        pin = self.pin_input.text().strip()
        if not pin:
            QMessageBox.warning(self, "Student PIN", "Enter a student PIN number.")
            return
        existing = next(
            (s for s in self._students if s.pin.casefold() == pin.casefold()),
            None,
        )
        q_cos = self.current_question_cos()
        result = self._prompt_student_marks(pin, key, q_cos, existing_student=existing)
        if result is None:
            return
        entered_marks, entered_assignments, ec1, ec2 = result
        target_pin = existing.pin if existing else pin
        self.store.save_question_cos(*key, q_cos)
        self.store.upsert_student_marks(
            *key,
            target_pin,
            entered_marks,
            entered_assignments,
            ec1=ec1,
            ec2=ec2,
            update_ec=True,
        )
        self.pin_input.clear()
        self._load_exam_data()
        for row, s in enumerate(self._students):
            if s.pin.casefold() == target_pin.casefold():
                self.marks_table.setCurrentCell(row, 0)
                break
        verb = "Updated" if existing else "Added"
        self.exam_status.setText(f"{verb} {target_pin} · {len(self._students)} student(s)")

    def edit_selected_student(self):
        row = self.marks_table.currentRow()
        if row < 0 or row >= len(self._students):
            QMessageBox.information(self, "CO Marks Entry", "Select a student row to edit.")
            return
        if not self._co_format_set:
            QMessageBox.warning(
                self,
                "CO format required",
                "Please set and save the CO format for this mid paper before editing student marks.",
            )
            return
        key = self._exam_key()
        if not key:
            return
        existing = self._students[row]
        q_cos = self.current_question_cos()
        result = self._prompt_student_marks(existing.pin, key, q_cos, existing_student=existing)
        if result is None:
            return
        entered_marks, entered_assignments, ec1, ec2 = result
        self.store.upsert_student_marks(
            *key,
            existing.pin,
            entered_marks,
            entered_assignments,
            ec1=ec1,
            ec2=ec2,
            update_ec=True,
        )
        self._load_exam_data()
        for r, s in enumerate(self._students):
            if s.pin.casefold() == existing.pin.casefold():
                self.marks_table.setCurrentCell(r, 0)
                break
        self.exam_status.setText(f"Updated {existing.pin} · {len(self._students)} student(s)")

    def delete_selected_student(self):
        row = self.marks_table.currentRow()
        if row < 0 or row >= len(self._students):
            return
        key = self._exam_key()
        if not key:
            return
        pin = self._students[row].pin
        self.store.delete_student_marks(*key, pin)
        self._load_exam_data()
        self.exam_status.setText(f"Removed {pin}")

    def export_csv(self):
        key = self._exam_key()
        if not key or not self._students:
            QMessageBox.information(self, "Export CSV", "Add at least one student before exporting.")
            return
        year, sem, shift, subj, mid = key
        default_name = f"{subj}_{mid.replace(' ', '_')}_{year}.csv"
        path, _ = QFileDialog.getSaveFileName(
            self, "Export CO marks as CSV", default_name, "CSV files (*.csv)"
        )
        if not path:
            return
        q_cos = self.current_question_cos()
        used_cos = tuple(co for co in CO_OPTIONS if co in q_cos.values()) or ("CO1",)
        assign_keys = [f"A{i}" for i in range(1, self._assignment_count + 1)]
        header = (
            ["Year", "Semester", "Shift", "Subject", "Mid", "PIN"]
            + [f"Q{q.label} ({q_cos[q.key]})" for q in MID_PAPER_QUESTIONS]
            + ["Total / 40"]
            + list(used_cos)
            + [f"Assignment {i} / 5" for i in range(1, self._assignment_count + 1)]
            + ["EC1", "EC2"]
        )
        with open(path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(header)
            for student in self._students:
                total, co_totals = compute_student_totals(q_cos, student.marks)
                writer.writerow(
                    [year, sem, shift, subj, mid, student.pin]
                    + [format_mark(student.marks.get(q.key)) for q in MID_PAPER_QUESTIONS]
                    + [format_mark(total)]
                    + [format_mark(co_totals.get(co, 0.0)) for co in used_cos]
                    + [format_mark(student.assignments.get(k)) for k in assign_keys]
                    + [format_mark(student.ec1), format_mark(student.ec2)]
                )
        QMessageBox.information(self, "Export CSV", f"Saved CO marks to:\n{path}")


class PlaceholderPage(QWidget):
    _DESCRIPTIONS = {
        "admission": (
            "Admissions",
            "Student intake, cohort assignment, and admission records.",
            "This module will manage student enrollment rosters linked to timetable cohorts.",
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
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.setCentralWidget(central)

        self.sidebar = QFrame()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setFixedWidth(236)
        side = QVBoxLayout(self.sidebar)
        side.setContentsMargins(16, 22, 16, 18)
        side.setSpacing(6)

        brand = QHBoxLayout()
        brand.setSpacing(10)
        mark = QLabel("C")
        mark.setObjectName("BrandMark")
        mark.setAlignment(Qt.AlignCenter)
        brand.addWidget(mark)
        brand_text = QVBoxLayout()
        brand_text.setSpacing(1)
        name = QLabel("CAMPUS")
        name.setObjectName("BrandName")
        caption = QLabel("CMS DESKTOP")
        caption.setObjectName("BrandCaption")
        brand_text.addWidget(name)
        brand_text.addWidget(caption)
        brand.addLayout(brand_text)
        brand.addStretch()
        side.addLayout(brand)
        side.addSpacing(24)

        section = QLabel("MODULES")
        section.setObjectName("NavSection")
        side.addWidget(section)
        self.nav_buttons = {}
        self.nav_icon_names = {}
        for key, label, icon_name in MODULES:
            btn = QPushButton(label)
            btn.setObjectName("NavButton")
            btn.setAccessibleName(label)
            btn.setToolTip(label)
            btn.setIcon(make_icon(icon_name, NAV_MUTED))
            btn.setIconSize(QSize(18, 18))
            btn.setMinimumHeight(40)
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, k=key: self.navigate(k))
            side.addWidget(btn)
            self.nav_buttons[key] = btn
            self.nav_icon_names[key] = icon_name

        side.addStretch()
        db_caption = QLabel("DATABASE")
        db_caption.setObjectName("NavSection")
        side.addWidget(db_caption)
        self.db_status = QLabel("SQLite · Checking…")
        self.db_status.setObjectName("DbStatus")
        self.db_status.setWordWrap(True)
        side.addWidget(self.db_status)
        layout.addWidget(self.sidebar)

        right = QWidget()
        right.setObjectName("MainArea")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)
        topbar = QFrame()
        topbar.setObjectName("Topbar")
        top_layout = QHBoxLayout(topbar)
        top_layout.setContentsMargins(32, 13, 32, 13)
        self.breadcrumb = QLabel("CAMPUS  /  OVERVIEW")
        self.breadcrumb.setObjectName("Breadcrumb")
        top_layout.addWidget(self.breadcrumb)
        top_layout.addStretch()
        self.clock_label = QLabel("DCME · C-23")
        self.clock_label.setObjectName("TopbarHint")
        top_layout.addWidget(self.clock_label)
        right_layout.addWidget(topbar)
        self.stack = QStackedWidget()
        right_layout.addWidget(self.stack, 1)
        layout.addWidget(right, 1)

    def _build_pages(self):
        self.pages = {}
        self.dashboard = DashboardPage(self.service)
        self.dashboard.navigate.connect(self.navigate)
        self.pages["dashboard"] = self.dashboard
        self.pages["timetable"] = TimetablePage(self.service)
        self.pages["question_paper"] = QuestionPaperPage()
        self.pages["co_entry"] = COMarksEntryPage()
        for key, _, _ in MODULES[4:]:
            self.pages[key] = PlaceholderPage(key)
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
        elif key == "co_entry":
            self.pages["co_entry"].refresh_recorded_list()
        for item, btn in self.nav_buttons.items():
            selected = item == key
            btn.setChecked(selected)
            btn.setIcon(
                make_icon(
                    self.nav_icon_names[item],
                    "#FFFFFF" if selected else NAV_MUTED,
                )
            )
        self.clock_label.setText("DCME · C-23")
        self.breadcrumb.setText("CAMPUS  /  " + dict((k, label.upper()) for k, label, _ in MODULES).get(key, "WORKSPACE"))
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
        QWidget { color: #182436; font-size: 10pt; }
        QMainWindow, #MainArea, QWidget#PageSurface, QScrollArea#PageScrollArea,
        QScrollArea#PageScrollArea > QWidget > QWidget { background: #EEF3F8; }
        QScrollArea { border: 0; background: #EEF3F8; }
        QScrollArea::viewport { background: #EEF3F8; border: 0; }
        #Sidebar { background: #142239; border-right: 1px solid #22344D; }
        #BrandMark { background: #3152D8; color: #FFFFFF; border-radius: 10px; font-size: 16pt; font-weight: 800; min-width: 38px; max-width: 38px; min-height: 38px; max-height: 38px; }
        #BrandName { color: #F8FAFC; font-size: 11pt; font-weight: 800; letter-spacing: 1px; }
        #BrandCaption { color: #94A3B8; font-size: 7pt; font-weight: 700; letter-spacing: 1px; }
        #NavSection { color: #7E91AA; font-size: 7.5pt; font-weight: 800; letter-spacing: 1.2px; padding: 6px 10px 4px; }
        QPushButton#NavButton { color: #C2CDDA; background: transparent; border: 1px solid transparent; text-align: left; border-radius: 8px; padding: 9px 12px; font-size: 9.5pt; font-weight: 600; }
        QPushButton#NavButton:hover { color: #FFFFFF; background: #1E314D; }
        QPushButton#NavButton:checked { color: #FFFFFF; background: #263E63; border: 1px solid #35527E; border-left: 3px solid #6085FF; padding-left: 10px; font-weight: 700; }
        #DbStatus { color: #CBD5E1; background: #1B2C44; border: 1px solid #2B3F5C; border-radius: 8px; padding: 10px 12px; font-size: 8pt; }
        #DbStatus[connected="true"] { color: #6EE7B7; }
        #Topbar { background: #FFFFFF; border-bottom: 1.5px solid #BFCEDA; }
        #Breadcrumb { color: #5B6B82; font-size: 8pt; font-weight: 800; letter-spacing: 1.1px; }
        #TopbarHint { color: #334155; background: #F1F5F9; border: 1px solid #BFCEDA; border-radius: 6px; padding: 3px 9px; font-size: 7.5pt; font-weight: 700; letter-spacing: 0.6px; }
        #PageTitle { color: #182436; font-size: 21pt; font-weight: 800; letter-spacing: -0.4px; }
        #PageSubtitle, #Muted { color: #5B6B82; font-size: 9.5pt; }
        #SectionTitle { color: #182436; font-size: 11.5pt; font-weight: 750; }
        QFrame#Card { background: #FFFFFF; border: 1.5px solid #B8C7D9; border-bottom: 2px solid #A4B6CC; border-radius: 12px; }
        #CardTitle { color: #1E293B; font-size: 11pt; font-weight: 750; }
        #DialogPanel { background: #F8FAFC; border: 1.5px solid #C3D0E0; border-radius: 10px; }
        #DialogSection { color: #1E293B; background: #E6EDF5; border: 1px solid #C3D0E0; border-radius: 6px; padding: 5px 10px; font-size: 9pt; font-weight: 750; }
        #CoPillWarn { color: #9A3412; background: #FFEDD5; border: 1px solid #F59E0B; border-radius: 6px; padding: 3px 8px; font-size: 7.5pt; font-weight: 800; letter-spacing: 0.6px; }
        #WarnBanner { color: #9A3412; background: #FFF7ED; border: 1.5px solid #FDBA74; border-radius: 8px; padding: 9px 13px; font-size: 9pt; font-weight: 600; }
        #IconBadge { background: #EEF2FF; border: 1px solid #C7D4F8; border-radius: 9px; min-width: 34px; max-width: 34px; min-height: 34px; max-height: 34px; }
        #ModuleTitle { color: #182436; font-size: 13pt; font-weight: 800; }
        #MetricLine { color: #334155; background: #F8FAFC; border: 1px solid #C3D0E0; border-radius: 8px; padding: 8px 12px; font-size: 9pt; font-weight: 600; }
        #StatusPill { color: #0E7C6B; background: #E3F5F1; border: 1px solid #8FD1C4; border-radius: 6px; padding: 3px 8px; font-size: 7.5pt; font-weight: 800; letter-spacing: 0.6px; }
        #PlannedItem { background: #F8FAFC; border: 1px solid #C3D0E0; border-radius: 9px; }
        #PlannedTitle { color: #1E293B; font-size: 10pt; font-weight: 700; }
        #PlannedPill { color: #9A6700; background: #FEF5E7; border: 1px solid #EBCB8B; border-radius: 6px; padding: 2px 7px; font-size: 7pt; font-weight: 800; letter-spacing: 0.5px; }
        #InfoBanner { color: #0E6255; background: #E6F6F2; border: 1.5px solid #9AD6CA; border-radius: 8px; padding: 9px 13px; font-size: 9pt; font-weight: 600; }
        #EmptyHint { color: #5B6B82; background: #F8FAFC; border: 1.5px dashed #B0C1D4; border-radius: 8px; padding: 10px 12px; font-size: 9pt; }
        #FieldLabel { color: #334155; font-size: 8.5pt; font-weight: 700; }
        QLineEdit, QComboBox, QSpinBox, QPlainTextEdit { background: #FFFFFF; color: #182436; border: 1.5px solid #B6C5D7; border-radius: 8px; padding: 7px 10px; selection-background-color: #DBE4FF; selection-color: #1E3A8A; min-height: 20px; }
        QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QPlainTextEdit:hover { border-color: #8EA5BC; }
        QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus { border: 1px solid #3152D8; background: #FFFFFF; }
        QTableWidget#AddedTopics { background: #FFFFFF; color: #182436; border: 1.5px solid #AEBFD3; border-radius: 8px; outline: 0; }
        QTableWidget#AddedTopics::item { background: #FFFFFF; padding: 6px 8px; border-bottom: 1px solid #CFD9E6; }
        QTableWidget#AddedTopics::item:selected { background: #D7E5FF; color: #142239; }
        QTextBrowser#PaperPreview { background: #EEF3F8; color: #182436; border: 1.5px solid #B8C7D9; border-radius: 8px; padding: 4px; selection-background-color: #DBE4FF; selection-color: #1E3A8A; }
        QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: top right; width: 32px; background: #F4F7FA; border-left: 1px solid #D8E1EC; border-top-right-radius: 7px; border-bottom-right-radius: 7px; }
        QComboBox::down-arrow { image: none; width: 0; height: 0; }
        QSpinBox, QDoubleSpinBox { padding-right: 34px; }
        QSpinBox::up-button, QDoubleSpinBox::up-button { subcontrol-origin: border; subcontrol-position: top right; width: 28px; background: #F4F7FA; border-left: 1px solid #D8E1EC; border-bottom: 1px solid #D8E1EC; border-top-right-radius: 7px; }
        QSpinBox::down-button, QDoubleSpinBox::down-button { subcontrol-origin: border; subcontrol-position: bottom right; width: 28px; background: #F4F7FA; border-left: 1px solid #D8E1EC; border-top: 1px solid #D8E1EC; border-bottom-right-radius: 7px; }
        QSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover { background: #E6ECF4; }
        QSpinBox::up-button:pressed, QSpinBox::down-button:pressed, QDoubleSpinBox::up-button:pressed, QDoubleSpinBox::down-button:pressed { background: #D8E2EE; }
        QComboBox QAbstractItemView { background: #FFFFFF; color: #182436; border: 1px solid #C9D5E2; selection-background-color: #EEF2FF; selection-color: #1E3A8A; padding: 4px; }
        QPushButton, QPushButton#ActionButton { color: #334155; background-color: #F4F7FA; border: 1.5px solid #B8C7D9; border-radius: 8px; padding: 8px 14px; font-weight: 700; min-height: 20px; }
        QPushButton:hover, QPushButton#ActionButton:hover { color: #182436; background-color: #E8EEF5; border-color: #B4C3D4; }
        QPushButton:pressed, QPushButton#ActionButton:pressed { color: #182436; background-color: #DCE5F0; }
        QPushButton[primary="true"], QPushButton#ActionButton[primary="true"] { color: #FFFFFF; background-color: #3152D8; border: 1px solid #3152D8; font-weight: 750; }
        QPushButton[primary="true"]:hover, QPushButton#ActionButton[primary="true"]:hover { color: #FFFFFF; background-color: #2544BF; border-color: #2544BF; }
        QPushButton[primary="true"]:pressed, QPushButton#ActionButton[primary="true"]:pressed { color: #FFFFFF; background-color: #1D37A3; border-color: #1D37A3; }
        QPushButton[primary="true"]:disabled, QPushButton#ActionButton[primary="true"]:disabled { color: #E4EAF6; background-color: #93A6DF; border-color: #93A6DF; }
        QPushButton:disabled, QPushButton#ActionButton:disabled { color: #94A3B8; background-color: #F1F5F9; border-color: #E2E8F0; }
        QToolButton { color: #334155; background: #F4F7FA; border: 1px solid #CFD9E5; border-radius: 8px; padding: 6px; }
        QToolButton:hover { background: #E8EEF5; border-color: #B4C3D4; }
        QToolButton:pressed { background: #DCE5F0; }
        QTabWidget::pane { background: transparent; border: 0; margin-top: 6px; }
        QTabBar { border: 0; }
        QTabBar::tab { color: #5B6B82; background: transparent; padding: 8px 15px; margin-right: 6px; border: 1px solid transparent; border-radius: 8px; font-weight: 700; }
        QTabBar::tab:hover { color: #182436; background: #E4ECF4; }
        QTabBar::tab:selected { color: #3152D8; background: #FFFFFF; border: 1px solid #C9D5E2; }
        QTableWidget#MarksTable { border: 1.5px solid #AEBFD3; }
        QTableWidget#MarksTable::item { padding: 4px 5px; border-bottom: 1px solid #CFD9E6; border-right: 1px solid #DCE4EE; }
        QTableWidget { background: #FFFFFF; alternate-background-color: #F4F7FB; color: #182436; border: 1.5px solid #AEBFD3; border-radius: 8px; gridline-color: #CBD6E4; selection-background-color: #D7E5FF; selection-color: #142239; outline: 0; }
        QTableWidget::item { min-height: 34px; padding: 6px 10px; border-bottom: 1px solid #CFD9E6; }
        QTableWidget::item:hover { background: #E9F0FF; }
        QTableWidget::item:selected { background: #D7E5FF; color: #142239; }
        QTableCornerButton::section { background: #E7EEF6; border: 0; border-right: 1px solid #C6D3E2; border-bottom: 2px solid #8FA4BE; }
        QHeaderView { background: #E7EEF6; border: 0; }
        QHeaderView::section { color: #142239; background: #E7EEF6; border: 0; border-right: 1px solid #C6D3E2; border-bottom: 2px solid #8FA4BE; padding: 8px 6px; font-size: 9pt; font-weight: 750; }
        QHeaderView::section:last { border-right: 0; }
        QScrollBar:vertical { background: #EEF3F8; width: 10px; margin: 2px; border-radius: 5px; }
        QScrollBar::handle:vertical { background: #BDCAD8; min-height: 28px; border-radius: 5px; }
        QScrollBar::handle:vertical:hover { background: #94A6BA; }
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
        QScrollBar:horizontal { background: #EEF3F8; height: 10px; margin: 2px; border-radius: 5px; }
        QScrollBar::handle:horizontal { background: #BDCAD8; min-width: 28px; border-radius: 5px; }
        QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
        QCheckBox { color: #334155; spacing: 8px; font-weight: 600; }
        QCheckBox::indicator { width: 16px; height: 16px; }
        QCheckBox::indicator:unchecked { background: #FFFFFF; border: 1px solid #AEBCCD; border-radius: 4px; }
        QCheckBox::indicator:checked { background: #3152D8; border: 1px solid #3152D8; border-radius: 4px; }
        QProgressBar { background: #E7EDF4; color: #334155; border: 1px solid #D5DFEA; border-radius: 6px; text-align: center; min-height: 10px; }
        QProgressBar::chunk { background: #3152D8; border-radius: 5px; }
        QStatusBar { color: #5B6B82; background: #FFFFFF; border-top: 1px solid #D8E1EC; }
        QToolTip { background: #142239; color: #F8FAFC; border: 1px solid #2B3F5C; padding: 5px 8px; border-radius: 6px; font-size: 8.5pt; }
        QDialog, QMessageBox { background: #FFFFFF; color: #182436; }
        QDialog QLabel, QMessageBox QLabel { color: #182436; }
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
