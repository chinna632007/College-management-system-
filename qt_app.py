"""PySide6 desktop interface for the College Management System."""

from __future__ import annotations

from contextlib import closing
import csv
import logging
import html
import re
import sys
import threading
from datetime import date, time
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
    QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox,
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
from attendance import AttendanceStore, MonthlyAttendance, parse_monthly_attendance_file
from db import check_connection, get_connection, get_db_path, load_env
from semester_marks import (
    SemesterMarksStore,
    StudentSemesterResult,
    parse_results_folder,
    parse_results_pdf,
)
from timetable.auto_timetable import (
    ACTIVITIES_STAFF_ID as TT_ACT_ID,
    DAYS as TT_DAYS,
    LUNCH_AFTER_PERIOD as TT_LUNCH_AFTER,
    LUNCH_LABEL as TT_LUNCH_LABEL,
    PERIOD_TIMINGS as TT_PERIOD_TIMINGS,
    TimetableEntry,
    active_sem5_shift,
    get_third_year_half,
    load_saved_auto_timetable,
    rebuild_and_save_auto_timetable,
    shifts_for_semester,
    third_year_half_for_date,
)
from question_paper import (
    list_curriculums,
    list_exam_semesters,
    list_exam_syllabus,
    list_master_subjects,
    list_subject_chapters,
    produce_paper,
)

log = logging.getLogger(__name__)

BG = "#F4F6F9"
SURFACE = "#FFFFFF"
INK = "#263445"
MUTED = "#64748B"
LINE = "#D8DEE8"
NAV = "#202B3B"
NAV_MUTED = "#AAB6C7"
BLUE = "#3B6EA8"
BLUE_DARK = "#2C5686"
GREEN = "#64748B"
RED = "#B94C43"

MODULES = [
    ("dashboard", "Overview", "home"),
    ("curriculum", "Curriculum", "book"),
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
    layout.setContentsMargins(16, 14, 16, 14)
    layout.setSpacing(8)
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


def _pick_ui_font() -> str:
    """Pick a clean sans-serif font available on the current OS."""
    from PySide6.QtGui import QFontDatabase
    available = set(QFontDatabase.families())
    for candidate in ("Inter", "Segoe UI", "Noto Sans", "Cantarell", "Liberation Sans", "DejaVu Sans"):
        if candidate in available:
            return candidate
    return "Sans Serif"


def _icon_badge(icon_name: str, color: str = "#334969") -> QLabel:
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
        icon_color = "#FFFFFF" if primary else "#334969"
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


def _restore_combo_data(combo: QComboBox, value) -> bool:
    """Restore combo selection by Python value equality (PySide6 findData fails on new tuple instances)."""
    for i in range(combo.count()):
        if combo.itemData(i) == value:
            combo.setCurrentIndex(i)
            return True
    return False


def _sync_curriculum_combo(
    combo: QComboBox, include_all: bool = False, code_only: bool = False
) -> None:
    """Refresh a curriculum dropdown directly from SQLite while preserving selection."""
    previous = combo.currentData()
    previous_text = combo.currentText()
    rows = list_curriculums()
    combo.blockSignals(True)
    try:
        combo.clear()
        if include_all:
            combo.addItem("All curriculums", None)
        for code, start_year in rows:
            label = code if code_only else f"{code} ({start_year})"
            combo.addItem(label, code)
        if previous is not None and _restore_combo_data(combo, previous):
            pass
        elif previous_text and combo.findText(previous_text) >= 0:
            combo.setCurrentText(previous_text)
        elif combo.count() > 0:
            combo.setCurrentIndex(0)
    finally:
        combo.blockSignals(False)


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
            <html><body style="background:#F8FAFC;color:#64748B;font-family:'Noto Sans','Segoe UI',Arial,sans-serif;margin:0;padding:0;">
                <table width="100%" height="100%" cellspacing="0" cellpadding="0" style="border:0;">
                    <tr><td align="center" valign="middle" style="padding:56px 32px;">
                        <table cellspacing="0" cellpadding="0" style="background:#FFFFFF;border:1px solid #E2E8F0;border-radius:10px;">
                            <tr><td align="center" style="padding:28px 36px;">
                                <div style="font-size:15px;font-weight:700;color:#1E293B;margin-bottom:8px;">No question paper generated yet</div>
                                <div style="font-size:12px;color:#64748B;line-height:1.6;">
                                    Choose curriculum, semester, subject, and exam above,<br>
                                    then click <b>Generate question paper</b> to preview it here.
                                </div>
                            </td></tr>
                        </table>
                    </td></tr>
                </table>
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
        body { background:#EEF3F8; color:#263445;
            font:13px "Segoe UI",Arial,sans-serif; margin:6px; }
        .paper { background:#FFFFFF; border:1px solid #D8E1EC;
            padding:20px 24px; }
        .paper-title { color:#0F172A; font-size:19px; font-weight:bold; text-align:center;
            margin:4px 0 14px; padding-bottom:10px;
            border-bottom:2px solid #334969; letter-spacing:1px; }
        .meta-table { width:100%; border-collapse:collapse; margin:6px 0 10px;
            border:1px solid #E1E8F0; background:#F8FAFC; }
        .meta-table td { padding:6px 10px; border-bottom:1px solid #E8EEF5;
            vertical-align:top; }
        .meta-key { width:130px; color:#5B6B82; font-size:11px; font-weight:bold;
            text-transform:uppercase; }
        .meta-val { color:#263445; font-weight:600; }
        .topics { background:#eef0f3; border:1px solid #cfd6e1; padding:8px 11px;
            margin:8px 0 12px; line-height:1.5; color:#0F172A; }
        .topics-label { color:#334969; font-size:11px; font-weight:bold; }
        .student-fields { background:#FAFBFD; border:1px dashed #C9D5E2;
            padding:10px 12px; margin:10px 0 14px; color:#334155; }
        .instructions-title { color:#334969; font-size:13px; font-weight:bold;
            margin:14px 0 6px; }
        .instruction,.paper-copy { margin:4px 0; line-height:1.5; color:#334155; }
        .section-bar { margin:14px 0 8px; border-collapse:collapse; }
        .section-title { color:#FFFFFF; background:#334969;
            padding:8px 12px; font-size:13px; font-weight:bold; }
        .question { background:#F8FAFC; border:1px solid #dde0e5;
            border-left:3px solid #334969; padding:8px 11px;
            margin:6px 0; line-height:1.5; }
        .option { color:#475569; margin:3px 0 3px 22px; line-height:1.45; }
        .or-label { color:#5B6B82; font-size:11px; font-weight:bold;
            text-align:center; margin:4px; }
        .rule { border:0; border-top:1px solid #D8E1EC; margin:10px 0; }
        .paper-end { color:#5B6B82; font-size:11px; text-align:center;
            letter-spacing:1px; margin:14px 0 4px; }
        .empty-state { color:#5B6B82; background:#FFFFFF; }
        .empty { margin:70px 28px; text-align:center; }
        .empty-title { color:#263445; font-size:15px; font-weight:bold; margin-bottom:6px; }
        .empty-sub { color:#5B6B82; font-size:12px; line-height:1.5; }
    """
    if print_layout:
        styles += """
        body { background:#FFFFFF; font:10pt Arial,sans-serif; margin:0; }
        .paper { border:0; padding:0; }
        .paper-title { font-size:17pt; color:#202B3B;
            border-bottom:1.5pt solid #202B3B; }
        .meta-table { background:#FFFFFF; border:0.5pt solid #B8C2CF; }
        .meta-table td { border-bottom:0.5pt solid #D5DDE6; padding:4pt 8pt; }
        .meta-key { color:#334155; }
        .topics { background:#FFFFFF; border:0.5pt solid #B8C2CF; }
        .topics-label { color:#202B3B; }
        .student-fields { background:#FFFFFF; border:0.5pt solid #B8C2CF; }
        .section-title { color:#202B3B; background:#EAF0F6;
            border-bottom:1pt solid #202B3B; }
        .question { background:#FFFFFF; border:0; border-left:1.5pt solid #202B3B;
            padding:5pt 8pt; margin:4pt 0; }
        .paper-end { color:#202B3B; }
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


def bind_row_context_menu(table: QTableWidget, actions_builder) -> None:
    """Attach a right-click context menu to rows of a QTableWidget.

    `actions_builder(row)` returns a sequence of tuples:
    `(label, icon_name, callback)` or `None` for a separator.
    """
    table.setContextMenuPolicy(Qt.CustomContextMenu)

    def _show_menu(pos):
        item = table.itemAt(pos)
        if item is None:
            return
        row = item.row()
        table.selectRow(row)
        table.setCurrentCell(row, max(0, item.column()))
        entries = actions_builder(row)
        if not entries:
            return
        menu = QMenu(table)
        for entry in entries:
            if entry is None:
                menu.addSeparator()
                continue
            label, icon_name, callback = entry
            is_delete = any(k in label.casefold() for k in ("delete", "remove"))
            color = "#DC2626" if is_delete else "#334969"
            act = menu.addAction(make_icon(icon_name, color, 16), label) if icon_name else menu.addAction(label)
            act.triggered.connect(lambda checked=False, cb=callback: cb())
        menu.exec(table.viewport().mapToGlobal(pos))

    table.customContextMenuRequested.connect(_show_menu)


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
        self._stat_labels: dict[str, QLabel] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(32, 24, 32, 28)
        root.setSpacing(18)

        # Welcome panel and focused shortcuts.
        hero = QFrame()
        hero.setObjectName("DashboardHero")
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(28, 22, 28, 22)
        hero_layout.setSpacing(24)

        intro = QVBoxLayout()
        intro.setSpacing(5)
        eyebrow = QLabel("CAMPUS OPERATIONS  ·  C-23")
        eyebrow.setObjectName("DashboardEyebrow")
        title = QLabel("Your campus, in one place.")
        title.setObjectName("DashboardTitle")
        title.setWordWrap(True)
        subtitle = QLabel(
            "A clear workspace for academic schedules, examinations and student records."
        )
        subtitle.setObjectName("DashboardSubtitle")
        subtitle.setWordWrap(True)
        intro.addWidget(eyebrow)
        intro.addWidget(title)
        intro.addWidget(subtitle)
        hero_layout.addLayout(intro, 1)

        shortcuts = QVBoxLayout()
        shortcuts.setSpacing(8)
        quick_tt = make_button("Manage timetable", False, "calendar")
        quick_tt.setObjectName("HeroPrimaryButton")
        quick_tt.setIcon(make_icon("calendar", "#1E293B"))
        quick_tt.clicked.connect(lambda: self.navigate.emit("timetable"))
        quick_qp = make_button("Create exam paper", False, "document")
        quick_qp.setObjectName("HeroSecondaryButton")
        quick_qp.setIcon(make_icon("document", "#E2E8F0"))
        quick_qp.clicked.connect(lambda: self.navigate.emit("question_paper"))
        shortcuts.addWidget(quick_tt)
        shortcuts.addWidget(quick_qp)
        hero_layout.addLayout(shortcuts)
        root.addWidget(hero)

        section_row = QHBoxLayout()
        section_title = QLabel("Workspace")
        section_title.setObjectName("SectionTitle")
        section_hint = QLabel("Choose a module to get started")
        section_hint.setObjectName("Muted")
        section_row.addWidget(section_title)
        section_row.addStretch()
        section_row.addWidget(section_hint)
        root.addLayout(section_row)

        modules_grid = QGridLayout()
        modules_grid.setHorizontalSpacing(16)
        modules_grid.setVerticalSpacing(16)
        modules_grid.setColumnStretch(0, 1)
        modules_grid.setColumnStretch(1, 1)
        modules_grid.setColumnStretch(2, 1)

        modules = [
            ("curriculum", "book", "Curriculum",
             "Manage curriculums, subjects, exam types, syllabus topics, and exam scopes.",
             "Loading curriculum summary…", "Manage curriculum", True),
            ("timetable", "calendar", "Timetable",
             "Assign faculty and subjects, then generate conflict-aware weekly schedules.",
             "Loading timetable summary…", "Open timetable", True),
            ("question_paper", "document", "Exam paper generator",
             "Create syllabus-based mid-term papers and export print-ready PDFs.",
             f"{self._subject_catalog_count} subjects in the syllabus catalogue",
             "Create a paper", True),
            ("co_entry", "target", "CO marks entry",
             "Record course-outcome mappings, student marks, assignments and EC scores.",
             "Loading CO marks summary…", "Enter marks", True),
            ("semester_marks", "chart", "Semester results",
             "Import SBTET result PDFs and review regular or supplementary performance.",
             "Loading results summary…", "View results", True),
            ("attendance", "calendar-check", "Attendance",
             "Review monthly attendance records, working days and student percentages.",
             "Loading attendance summary…", "Manage attendance", True),
            ("admission", "user-plus", "Admissions",
             "Counselling lists, spot admissions, sliding, transfers and detention.",
             "Excel import/export · student history", "Open admissions", True),
        ]

        for index, (route, icon_name, name, description, metric, action, ready) in enumerate(modules):
            panel, box = card(self)
            panel.setObjectName("ModuleCard")
            box.setContentsMargins(20, 18, 20, 18)
            box.setSpacing(10)
            top = QHBoxLayout()
            top.setSpacing(12)
            top.addWidget(_icon_badge(icon_name))
            top.addStretch()
            state = QLabel("ACTIVE" if ready else "PLANNED")
            state.setObjectName("StatusPill" if ready else "PlannedPill")
            top.addWidget(state, 0, Qt.AlignVCenter)
            box.addLayout(top)

            heading_label = QLabel(name)
            heading_label.setObjectName("ModuleTitle")
            box.addWidget(heading_label)

            detail = QLabel(description)
            detail.setObjectName("Muted")
            detail.setWordWrap(True)
            detail.setMinimumHeight(40)
            box.addWidget(detail)

            metric_label = QLabel(metric)
            metric_label.setObjectName("MetricLine")
            metric_label.setWordWrap(True)
            metric_label.setMinimumHeight(34)
            box.addWidget(metric_label)
            self._stat_labels[route] = metric_label

            action_button = make_button(action, False, "arrow-right" if ready else None)
            action_button.setObjectName("CardActionButton")
            action_button.setEnabled(ready)
            if ready:
                action_button.clicked.connect(lambda checked=False, key=route: self.navigate.emit(key))
            box.addWidget(action_button)
            box.addStretch(1)
            modules_grid.addWidget(panel, index // 3, index % 3)

        root.addLayout(modules_grid)
        root.addStretch(1)
        self.refresh_summary()

    @staticmethod
    def _table_names(conn) -> set[str]:
        return {
            str(row[0])
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }

    def _set_metric(self, route: str, value: str):
        label = self._stat_labels.get(route)
        if label is not None:
            label.setText(value)

    def refresh_summary(self):
        fallback = {
            "curriculum": "Curriculums · Subjects · Syllabus · Exam Syllabus",
            "timetable": "SQLite-backed weekly schedules · Shift 1 & Shift 2",
            "co_entry": "Mid 1–3 · Course outcomes · CSV export",
            "semester_marks": "SBTET PDF import · Regular & supplementary",
            "attendance": "Monthly attendance · Student-wise summaries",
        }
        try:
            with closing(get_connection()) as conn:
                tables = self._table_names(conn)

                def count(table: str, expression: str = "*") -> int:
                    if table not in tables:
                        return 0
                    return int(conn.execute(
                        f"SELECT COUNT({expression}) FROM {table}"
                    ).fetchone()[0] or 0)

                curr_n = count("curriculums")
                subj_n = count("subjects")
                topic_n = count("topics")
                self._set_metric(
                    "curriculum",
                    f"{curr_n} curriculums  ·  {subj_n} subjects  ·  {topic_n} syllabus topics",
                )

                staff_n = count("staff")
                assigned_n = count("faculty_subjects")
                periods_n = count("auto_timetable")
                self._set_metric(
                    "timetable",
                    f"{staff_n} faculty  ·  {assigned_n} subject assignments  ·  {periods_n} periods",
                )

                paper_n = count("co_exam_configs")
                marks_n = count("co_student_marks")
                self._set_metric(
                    "co_entry",
                    f"{paper_n} recorded papers  ·  {marks_n} student mark entries",
                )

                if "semester_results" in tables:
                    students_n = count("semester_results", "DISTINCT UPPER(pin)")
                    results_n = count("semester_results")
                    avg = conn.execute(
                        "SELECT AVG(gpa) FROM semester_results WHERE gpa IS NOT NULL"
                    ).fetchone()[0]
                    avg_text = f"{float(avg):.2f} average GPA" if avg is not None else "GPA not available"
                    self._set_metric(
                        "semester_marks",
                        f"{students_n} students  ·  {results_n} results  ·  {avg_text}",
                    )
                else:
                    self._set_metric("semester_marks", fallback["semester_marks"])

                attendance_n = count("attendance_records")
                roster_n = count("attendance_roster", "DISTINCT pin")
                if attendance_n or roster_n:
                    self._set_metric(
                        "attendance",
                        f"{roster_n} students  ·  {attendance_n} attendance records",
                    )
                else:
                    self._set_metric("attendance", fallback["attendance"])
        except Exception:
            log.exception("Could not refresh the dashboard summary.")
            for route, value in fallback.items():
                self._set_metric(route, value)


class TimetablePage(QWidget):
    """Faculty management, DB subject assignment, and conflict-free auto timetable."""

    status = Signal(str)

    def __init__(self, service: TimetableService | None = None, parent=None):
        super().__init__(parent)
        self.service = service
        self._staff_rows: list[tuple[str, str, int, int]] = []
        self._assignments: dict[tuple[str, str], list[tuple[str, str]]] = {}
        self._lab_codes: set[tuple[str, str]] = set()
        self._weekly_periods: dict[tuple[str, str], int] = {}
        self._schedule_entries: list[TimetableEntry] = []
        self._schedule_conflicts: list[str] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(32, 24, 32, 24)
        root.setSpacing(14)

        header_row = QHBoxLayout()
        header_row.addWidget(
            heading(
                "Timetable",
                "Manage faculty, assign DB subjects, and auto-generate conflict-free 50-minute weekly schedules (labs = 3 consecutive periods).",
            ),
            1,
        )
        self.banner = QLabel("Saved automatically to SQLite")
        self.banner.setObjectName("StatusPill")
        header_row.addWidget(self.banner, 0, Qt.AlignTop)
        root.addLayout(header_row)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("ModuleTabs")
        self.tabs.setDocumentMode(True)
        self.tabs.setMovable(False)
        self.tabs.tabBar().setExpanding(True)
        self.tabs.tabBar().setMinimumHeight(54)
        root.addWidget(self.tabs, 1)
        self.staff_tab = QWidget()
        self.assign_tab = QWidget()
        self.schedule_tab = QWidget()
        self.tabs.addTab(self.staff_tab, make_icon("user-plus", "#696f78"), "Faculty Directory")
        self.tabs.addTab(
            self.assign_tab,
            make_icon("book", "#696f78"),
            "Subject Assignments",
        )
        self.tabs.addTab(
            self.schedule_tab,
            make_icon("calendar-check", "#696f78"),
            "Weekly Timetable",
        )
        self.tabs.currentChanged.connect(self._update_tab_icons)
        self._build_staff()
        self._build_assignments()
        self._build_schedule()
        self._update_tab_icons(self.tabs.currentIndex())
        self.refresh()

    def _update_tab_icons(self, active_index: int) -> None:
        icons = ("user-plus", "book", "calendar-check")
        for index, name in enumerate(icons):
            color = "#FFFFFF" if index == active_index else "#475569"
            self.tabs.setTabIcon(index, make_icon(name, color))

    def _ensure_tables(self, conn) -> None:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS staff (
                staff_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL DEFAULT '',
                max_periods_per_day INTEGER NOT NULL DEFAULT 6 CHECK (max_periods_per_day >= 1),
                is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
            );
            CREATE TABLE IF NOT EXISTS faculty_subjects (
                staff_id TEXT NOT NULL,
                curriculum TEXT NOT NULL,
                subject_code TEXT NOT NULL,
                PRIMARY KEY (staff_id, curriculum, subject_code),
                FOREIGN KEY (staff_id) REFERENCES staff(staff_id) ON DELETE CASCADE,
                FOREIGN KEY (curriculum, subject_code) REFERENCES subjects(curriculum, subject_code) ON DELETE CASCADE
            );
            """
        )

    def _table(self, headers):
        t = QTableWidget(0, len(headers))
        t.setHorizontalHeaderLabels(headers)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        t.horizontalHeader().setMinimumHeight(38)
        t.verticalHeader().hide()
        t.verticalHeader().setDefaultSectionSize(42)
        t.setShowGrid(True)
        t.setAlternatingRowColors(True)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setMinimumHeight(230)
        return t

    def _build_staff(self):
        root = QVBoxLayout(self.staff_tab)
        root.setContentsMargins(0, 12, 0, 0)
        root.setSpacing(14)

        form_card, form = card(self, "Add or update faculty")
        row = QGridLayout()
        row.setHorizontalSpacing(12)
        self.staff_id = QLineEdit()
        self.staff_id.setPlaceholderText("e.g. S006 (optional)")
        self.staff_name = QLineEdit()
        self.staff_name.setPlaceholderText("e.g. Anasuya")
        self.staff_max = make_spinbox()
        self.staff_max.setRange(1, 7)
        self.staff_max.setValue(6)
        for i, (label, widget) in enumerate((
            ("Staff ID", self.staff_id),
            ("Full name", self.staff_name),
            ("Max periods / day", self.staff_max),
        )):
            cell = QVBoxLayout()
            cell.setSpacing(5)
            lbl = QLabel(label)
            lbl.setObjectName("FieldLabel")
            cell.addWidget(lbl)
            cell.addWidget(widget)
            row.addLayout(cell, 0, i)
        row.setColumnStretch(0, 1)
        row.setColumnStretch(1, 3)
        row.setColumnStretch(2, 1)
        form.addLayout(row)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        save = make_button("Add faculty", True, "plus")
        save.clicked.connect(self.add_staff)
        actions.addWidget(save)
        actions.addStretch()
        form.addLayout(actions)
        root.addWidget(form_card)

        list_card, list_box = card(self)
        hdr = QHBoxLayout()
        title = QLabel("Faculty in database")
        title.setObjectName("CardTitle")
        hint = QLabel("Right-click a row for options")
        hint.setObjectName("Muted")
        self.staff_count_pill = QLabel("0 faculty")
        self.staff_count_pill.setObjectName("TopbarHint")
        hdr.addWidget(title)
        hdr.addStretch()
        hdr.addWidget(hint)
        hdr.addWidget(self.staff_count_pill)
        list_box.addLayout(hdr)

        self.staff_empty_hint = QLabel("No faculty in the database yet. Add a faculty member above.")
        self.staff_empty_hint.setObjectName("EmptyHint")
        self.staff_empty_hint.setWordWrap(True)
        list_box.addWidget(self.staff_empty_hint)

        self.staff_table = self._table(["Staff ID", "Name", "Max periods/day", "Assigned subjects", "Allocated periods"])
        header = self.staff_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.staff_table.cellDoubleClicked.connect(lambda row, _col: self._view_faculty_periods(row))
        bind_row_context_menu(
            self.staff_table,
            lambda row: [
                ("View allocated periods", "calendar-check", lambda r=row: self._view_faculty_periods(r)),
                None,
                ("Delete faculty", "trash", self.delete_staff),
            ],
        )
        list_box.addWidget(self.staff_table, 1)
        root.addWidget(list_card, 1)

    def _build_assignments(self):
        root = QVBoxLayout(self.assign_tab)
        root.setContentsMargins(0, 12, 0, 0)
        root.setSpacing(14)

        form_card, form = card(self, "Select faculty to manage their subjects")
        row = QGridLayout()
        row.setHorizontalSpacing(12)

        self.assign_curriculum = SymbolComboBox()
        for code, start_year in list_curriculums():
            self.assign_curriculum.addItem(f"{code} ({start_year})", code)
        default_curr = self.assign_curriculum.findData("C23")
        if default_curr >= 0:
            self.assign_curriculum.setCurrentIndex(default_curr)

        self.assign_faculty = SymbolComboBox()
        self.assign_semester = SymbolComboBox()

        for col, (label, widget) in enumerate((
            ("Curriculum", self.assign_curriculum),
            ("Faculty (select once)", self.assign_faculty),
            ("Filter semester", self.assign_semester),
        )):
            cell = QVBoxLayout()
            cell.setSpacing(5)
            lbl = QLabel(label)
            lbl.setObjectName("FieldLabel")
            cell.addWidget(lbl)
            cell.addWidget(widget)
            row.addLayout(cell, 0, col)
        row.setColumnStretch(0, 1)
        row.setColumnStretch(1, 3)
        row.setColumnStretch(2, 2)
        form.addLayout(row)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        save_btn = make_button("Save assignments", True, "check")
        save_btn.clicked.connect(self.save_faculty_assignments)
        clear_btn = make_button("Clear all for faculty", icon_name="trash")
        clear_btn.clicked.connect(self.clear_faculty_assignments)
        self.assign_load_pill = QLabel("0 subjects · 0p/wk (max 36p/wk)")
        self.assign_load_pill.setObjectName("TopbarHint")
        actions.addWidget(save_btn)
        actions.addWidget(clear_btn)
        actions.addStretch()
        actions.addWidget(self.assign_load_pill, 0, Qt.AlignVCenter)
        form.addLayout(actions)
        root.addWidget(form_card)

        list_card, list_box = card(self)
        hdr = QHBoxLayout()
        title = QLabel("Check subjects taught by this faculty (both 1st & 2nd Shift)")
        title.setObjectName("CardTitle")
        self.assign_count_pill = QLabel("0 / 0 checked")
        self.assign_count_pill.setObjectName("TopbarHint")
        hdr.addWidget(title)
        hdr.addStretch()
        hdr.addWidget(self.assign_count_pill)
        list_box.addLayout(hdr)

        self.assign_empty_hint = QLabel("Select a faculty member above to check, uncheck, or edit their subjects.")
        self.assign_empty_hint.setObjectName("EmptyHint")
        self.assign_empty_hint.setWordWrap(True)
        list_box.addWidget(self.assign_empty_hint)

        self._assign_loading = False
        self._draft_checked: set[tuple[str, str]] = set()
        self.assign_table = self._table(["Use", "Semester", "Code", "Subject", "Type", "Other faculty"])
        header = self.assign_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        self.assign_table.itemChanged.connect(self._on_assign_item_changed)
        self.assign_table.cellClicked.connect(self._toggle_assign_row)
        list_box.addWidget(self.assign_table, 1)
        root.addWidget(list_card, 1)

        self.assign_curriculum.currentIndexChanged.connect(self._reload_semesters)
        self.assign_faculty.currentIndexChanged.connect(self._load_draft_for_faculty)
        self.assign_semester.currentIndexChanged.connect(self._reload_subjects_table)

    def _build_schedule(self):
        root = QVBoxLayout(self.schedule_tab)
        root.setContentsMargins(0, 12, 0, 0)
        root.setSpacing(14)

        filter_card, filter_box = card(self)
        filter_hdr = QHBoxLayout()
        filter_title = QLabel("Auto-generated weekly timetable (50 min / period)")
        filter_title.setObjectName("CardTitle")
        filter_hdr.addWidget(filter_title)
        filter_hdr.addStretch()

        active_s5 = active_sem5_shift()
        self.tt_half_badge = QLabel(f"Sem 5 active: {active_s5}")
        self.tt_half_badge.setObjectName("StatusPill")
        self.tt_half_badge.setToolTip(
            "Auto-detected from today's date:\n"
            "• May 15 – Nov 14: Shift 1 in Sem 6 (IT), Shift 2 in Sem 5\n"
            "• Nov 15 – May 14: Shift 2 in Sem 6 (IT), Shift 1 in Sem 5"
        )
        filter_hdr.addWidget(self.tt_half_badge, 0, Qt.AlignVCenter)
        filter_box.addLayout(filter_hdr)

        bar = QGridLayout()
        bar.setHorizontalSpacing(10)
        bar.setVerticalSpacing(5)

        mode_lbl = QLabel("View by")
        mode_lbl.setObjectName("FieldLabel")
        self.tt_view_mode = SymbolComboBox()
        self.tt_view_mode.addItems(["Semester & Shift", "Faculty"])
        self.tt_view_mode.setMinimumWidth(140)

        curr_lbl = QLabel("Curriculum")
        curr_lbl.setObjectName("FieldLabel")
        self.tt_curriculum = SymbolComboBox()
        for code, start_year in list_curriculums():
            self.tt_curriculum.addItem(f"{code} ({start_year})", code)
        default_tt_curr = self.tt_curriculum.findData("C23")
        if default_tt_curr >= 0:
            self.tt_curriculum.setCurrentIndex(default_tt_curr)
        self.tt_curriculum.setMinimumWidth(115)

        target_lbl = QLabel("Select")
        target_lbl.setObjectName("FieldLabel")
        self.tt_target = SymbolComboBox()
        self.tt_target.setMinimumWidth(200)

        regen_btn = make_button("Regenerate", True, "refresh")
        regen_btn.clicked.connect(self._regenerate_timetable)

        bar.addWidget(mode_lbl, 0, 0)
        bar.addWidget(self.tt_view_mode, 1, 0)
        bar.addWidget(curr_lbl, 0, 1)
        bar.addWidget(self.tt_curriculum, 1, 1)
        bar.addWidget(target_lbl, 0, 2)
        bar.addWidget(self.tt_target, 1, 2)
        bar.addWidget(regen_btn, 1, 3)
        bar.setColumnStretch(0, 1)
        bar.setColumnStretch(1, 1)
        bar.setColumnStretch(2, 2)
        filter_box.addLayout(bar)

        self.tt_conflict_banner = QLabel("")
        self.tt_conflict_banner.setObjectName("WarnBanner")
        self.tt_conflict_banner.setWordWrap(True)
        self.tt_conflict_banner.setVisible(False)
        filter_box.addWidget(self.tt_conflict_banner)
        root.addWidget(filter_card)

        grid_card, grid_box = card(self)
        hdr = QHBoxLayout()
        title = QLabel("Weekly schedule")
        title.setObjectName("CardTitle")
        self.tt_summary_pill = QLabel("0 periods scheduled")
        self.tt_summary_pill.setObjectName("TopbarHint")
        hdr.addWidget(title)
        hdr.addStretch()
        hdr.addWidget(self.tt_summary_pill)
        grid_box.addLayout(hdr)

        self.tt_empty_hint = QLabel(
            "No sessions scheduled yet. Assign faculty to subjects in the 'Subject assignments' tab and the timetable will fill automatically."
        )
        self.tt_empty_hint.setObjectName("EmptyHint")
        self.tt_empty_hint.setWordWrap(True)
        grid_box.addWidget(self.tt_empty_hint)

        col_headers = ["Day"]
        for p, timing in TT_PERIOD_TIMINGS:
            col_headers.append(f"P{p}\n{timing}")
            if p == TT_LUNCH_AFTER:
                col_headers.append(TT_LUNCH_LABEL)

        self.tt_grid_table = QTableWidget(len(TT_DAYS), len(col_headers))
        self.tt_grid_table.setHorizontalHeaderLabels(col_headers)
        self.tt_grid_table.verticalHeader().hide()
        self.tt_grid_table.verticalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.tt_grid_table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.tt_grid_table.horizontalHeader().setMinimumHeight(46)
        self.tt_grid_table.setShowGrid(True)
        self.tt_grid_table.setWordWrap(True)
        self.tt_grid_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tt_grid_table.setSelectionMode(QAbstractItemView.NoSelection)
        self.tt_grid_table.setMinimumHeight(390)
        g_hdr = self.tt_grid_table.horizontalHeader()
        g_hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        for col in range(1, len(col_headers)):
            g_hdr.setSectionResizeMode(col, QHeaderView.Stretch)
        grid_box.addWidget(self.tt_grid_table, 1)
        root.addWidget(grid_card, 1)

        self.tt_view_mode.currentIndexChanged.connect(self._reload_tt_targets)
        self.tt_curriculum.currentIndexChanged.connect(self._reload_tt_targets)
        self.tt_target.currentIndexChanged.connect(self._render_tt_grid)

    def _pick_subject_from_row(self, _row: int, _col: int) -> None:
        return

    def _toggle_assign_row(self, row: int, col: int) -> None:
        if col == 0 or self._assign_loading:
            return
        chk = self.assign_table.item(row, 0)
        if chk is not None:
            chk.setCheckState(
                Qt.Unchecked if chk.checkState() == Qt.Checked else Qt.Checked
            )

    def _on_assign_item_changed(self, item: QTableWidgetItem) -> None:
        if self._assign_loading or item.column() != 0:
            return
        key = item.data(Qt.UserRole)
        if not key:
            return
        if item.checkState() == Qt.Checked:
            self._draft_checked.add(key)
        else:
            self._draft_checked.discard(key)
        self._update_assign_load_pill()

    def _load_draft_for_faculty(self, *_args) -> None:
        curr = str(self.assign_curriculum.currentData() or "")
        sid = str(self.assign_faculty.currentData() or "")
        self._draft_checked = {
            (c, code)
            for (c, code), pairs in self._assignments.items()
            if c == curr and any(p_sid == sid for p_sid, _name in pairs)
        }
        self._reload_subjects_table()

    def _update_assign_load_pill(self) -> None:
        curr = str(self.assign_curriculum.currentData() or "")
        sid = str(self.assign_faculty.currentData() or "")
        max_p = next((r[2] for r in self._staff_rows if r[0] == sid), 6)
        max_week = max_p * len(TT_DAYS)
        total_wk = 0
        count = 0
        for c, code in self._draft_checked:
            if c != curr:
                continue
            count += 1
            is_lab = (c, code) in self._lab_codes
            mult = self._effective_shift_multiplier(c, code)
            total_wk += self._weekly_periods.get((c, code), 3 if is_lab else 4) * mult
        self.assign_load_pill.setText(
            f"{count} subject(s) · {total_wk}p/wk total (max {max_week}p/wk)"
        )
        if total_wk > max_week:
            self.assign_load_pill.setObjectName("CoPillWarn")
        elif count > 0:
            self.assign_load_pill.setObjectName("StatusPill")
        else:
            self.assign_load_pill.setObjectName("TopbarHint")
        self.assign_load_pill.style().unpolish(self.assign_load_pill)
        self.assign_load_pill.style().polish(self.assign_load_pill)

    def _next_staff_id(self, conn) -> str:
        existing = {r[0] for r in conn.execute("SELECT staff_id FROM staff")}
        num = 1
        while f"S{num:03d}" in existing:
            num += 1
        return f"S{num:03d}"

    def _period_col_index(self, period: int) -> int:
        return period if period <= TT_LUNCH_AFTER else period + 1

    def refresh(self) -> None:
        all_subjects = list_master_subjects()
        with closing(get_connection()) as conn:
            self._ensure_tables(conn)
            self._staff_rows = conn.execute(
                "SELECT staff_id, name, max_periods_per_day, is_active FROM staff ORDER BY staff_id"
            ).fetchall()
            assign_rows = conn.execute(
                """
                SELECT DISTINCT fs.curriculum, fs.subject_code, s.staff_id, s.name
                FROM faculty_subjects fs
                JOIN staff s ON s.staff_id = fs.staff_id
                ORDER BY s.name COLLATE NOCASE
                """
            ).fetchall()
            lab_rows = conn.execute(
                """
                SELECT sub.curriculum, sub.subject_code
                FROM subjects sub
                WHERE EXISTS (
                    SELECT 1 FROM topics t
                    WHERE t.curriculum = sub.curriculum
                      AND t.subject_code = sub.subject_code
                      AND t.topic_type = 'lab'
                ) OR LOWER(sub.subject_name) LIKE '%lab%'
                """
            ).fetchall()
            sub_cols = {r[1] for r in conn.execute("PRAGMA table_info(subjects)")}
            if "weekly_periods" in sub_cols:
                wp_rows = conn.execute(
                    "SELECT curriculum, subject_code, weekly_periods FROM subjects"
                ).fetchall()
                self._weekly_periods = {(str(r[0]), str(r[1])): int(r[2]) for r in wp_rows}
            else:
                self._weekly_periods = {}
            conn.commit()

        self._lab_codes = {(str(r[0]), str(r[1])) for r in lab_rows}
        self._assignments = {}
        staff_subjects: dict[str, list[str]] = {}
        for curr, code, sid, sname in assign_rows:
            self._assignments.setdefault((curr, code), []).append((sid, sname))
            staff_subjects.setdefault(sid, []).append(code)
        self._staff_subjects_map = staff_subjects

        self._schedule_entries = load_saved_auto_timetable()
        self._populate_staff_table(staff_subjects)

        current_staff = self.assign_faculty.currentData()
        self.assign_faculty.blockSignals(True)
        self.assign_faculty.clear()
        for sid, name, _max_p, _active in self._staff_rows:
            self.assign_faculty.addItem(f"{name} ({sid})", sid)
        if current_staff:
            _restore_combo_data(self.assign_faculty, current_staff)
        self.assign_faculty.blockSignals(False)

        self._all_subjects = all_subjects
        self._reload_semesters()
        self._reload_tt_targets()
        self._refresh_overload_banner()

    def _refresh_overload_banner(self) -> None:
        overloaded = []
        for sid, name, max_p, _active in self._staff_rows:
            needed = 0
            for (curr, code), pairs in self._assignments.items():
                if any(p_sid == sid for p_sid, _name in pairs):
                    is_lab = (curr, code) in self._lab_codes
                    mult = self._effective_shift_multiplier(curr, code)
                    needed += self._weekly_periods.get((curr, code), 3 if is_lab else 4) * mult
            max_week = max_p * len(TT_DAYS)
            if needed > max_week:
                overloaded.append(f"{name} ({needed}/{max_week}p)")
        if overloaded:
            self.tt_conflict_banner.setText(
                "Faculty overload (cannot place all periods without double-booking): "
                + ", ".join(overloaded)
                + ". Reassign some subjects to other faculty, then click Regenerate."
            )
            self.tt_conflict_banner.setToolTip("\n".join(self._schedule_conflicts or overloaded))
            self.tt_conflict_banner.setVisible(True)
        elif not self._schedule_conflicts:
            self.tt_conflict_banner.setVisible(False)

    def _entry_merge_key(self, entry: TimetableEntry) -> tuple[str, int, str, str, str, bool]:
        return (
            entry.curriculum,
            entry.semester,
            entry.shift,
            entry.subject_code,
            entry.staff_id,
            entry.is_lab,
        )

    def _fill_weekly_grid(
        self,
        table: QTableWidget,
        filtered: list[TimetableEntry],
        mode: str,
    ) -> None:
        """Render a Day × Period grid, merging consecutive identical sessions horizontally."""
        table.clearSpans()
        table.clearContents()
        lookup = {(e.day, e.period): e for e in filtered}
        lunch_col = TT_LUNCH_AFTER + 1
        morning_periods = [p for p, _t in TT_PERIOD_TIMINGS if p <= TT_LUNCH_AFTER]
        afternoon_periods = [p for p, _t in TT_PERIOD_TIMINGS if p > TT_LUNCH_AFTER]

        for row, day in enumerate(TT_DAYS):
            day_item = QTableWidgetItem(day)
            day_item.setTextAlignment(Qt.AlignCenter)
            f = day_item.font()
            f.setBold(True)
            day_item.setFont(f)
            day_item.setBackground(QColor("#F8FAFC"))
            table.setItem(row, 0, day_item)

            lunch_item = QTableWidgetItem("LUNCH")
            lunch_item.setTextAlignment(Qt.AlignCenter)
            lunch_item.setBackground(QColor("#F1F5F9"))
            lunch_item.setForeground(QColor("#64748B"))
            lf = lunch_item.font()
            lf.setBold(True)
            lunch_item.setFont(lf)
            table.setItem(row, lunch_col, lunch_item)

            for session_periods in (morning_periods, afternoon_periods):
                i = 0
                while i < len(session_periods):
                    p = session_periods[i]
                    col = self._period_col_index(p)
                    entry = lookup.get((day, p))
                    if not entry:
                        empty = QTableWidgetItem("")
                        empty.setTextAlignment(Qt.AlignCenter)
                        table.setItem(row, col, empty)
                        i += 1
                        continue
                    key = self._entry_merge_key(entry)
                    run = 1
                    while i + run < len(session_periods):
                        nxt = lookup.get((day, session_periods[i + run]))
                        if nxt and self._entry_merge_key(nxt) == key:
                            run += 1
                        else:
                            break
                    if mode == "Semester & Shift":
                        text = f"{entry.subject_name}\n{entry.staff_name}"
                    else:
                        short_shift = "S1" if entry.shift == "1st Shift" else "S2"
                        text = f"{entry.subject_name}\nSem {entry.semester} · {short_shift}"
                    if entry.is_lab:
                        text += " (Lab)"
                    if run > 1:
                        text += f"  [{run}p]"
                    cell = QTableWidgetItem(text)
                    cell.setTextAlignment(Qt.AlignCenter)
                    cell.setToolTip(
                        f"{entry.subject_code} — {entry.subject_name}\n"
                        f"Faculty: {entry.staff_name}\n"
                        f"Class: {entry.curriculum} · Sem {entry.semester} · {entry.shift}\n"
                        f"Duration: {run} period(s)"
                    )
                    if entry.staff_id == TT_ACT_ID:
                        cell.setBackground(QColor("#F5F3FF"))
                        cell.setForeground(QColor("#6D28D9"))
                    elif entry.is_lab:
                        cell.setBackground(QColor("#FFFBEB"))
                        cell.setForeground(QColor("#B45309"))
                    else:
                        cell.setBackground(QColor("#eef0f3"))
                        cell.setForeground(QColor("#273953"))
                    cf = cell.font()
                    cf.setBold(True)
                    cell.setFont(cf)
                    table.setItem(row, col, cell)
                    if run > 1:
                        table.setSpan(row, col, 1, run)
                    i += run

    def _populate_staff_table(self, staff_subjects: dict[str, list[str]]) -> None:
        s1_counts: dict[str, int] = {}
        s2_counts: dict[str, int] = {}
        for e in self._schedule_entries:
            if e.shift == "1st Shift":
                s1_counts[e.staff_id] = s1_counts.get(e.staff_id, 0) + 1
            else:
                s2_counts[e.staff_id] = s2_counts.get(e.staff_id, 0) + 1

        self.staff_table.setRowCount(0)
        for sid, name, max_p, _active in self._staff_rows:
            row = self.staff_table.rowCount()
            self.staff_table.insertRow(row)
            assigned_list = sorted(staff_subjects.get(sid, []))
            assigned_codes = ", ".join(assigned_list) or "—"
            s1 = s1_counts.get(sid, 0)
            s2 = s2_counts.get(sid, 0)
            total = s1 + s2
            needed = 0
            for (curr, code), pairs in self._assignments.items():
                if any(p_sid == sid for p_sid, _name in pairs):
                    is_lab = (curr, code) in self._lab_codes
                    mult = self._effective_shift_multiplier(curr, code)
                    needed += self._weekly_periods.get((curr, code), 3 if is_lab else 4) * mult
            max_week = max_p * len(TT_DAYS)
            if needed > max_week:
                alloc_text = f"{total}/{needed}p (max {max_week})"
            elif total:
                alloc_text = f"{total}/wk  (S1: {s1} · S2: {s2})"
            else:
                alloc_text = "0"
            for col, value in enumerate((sid, name, max_p, assigned_codes, alloc_text)):
                item = QTableWidgetItem(str(value))
                if col in (0, 2, 4):
                    item.setTextAlignment(Qt.AlignCenter)
                if col in (0, 1):
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                if col == 4 and needed > max_week:
                    item.setForeground(QColor("#B91C1C"))
                    item.setBackground(QColor("#FEF2F2"))
                    item.setToolTip(
                        f"Overloaded: assigned {needed} periods/week across both shifts, "
                        f"but max capacity is {max_week} ({len(TT_DAYS)} days × {max_p}/day)."
                    )
                    f = item.font()
                    f.setBold(True)
                    item.setFont(f)
                elif col == 4 and total > 0:
                    item.setForeground(QColor("#334969"))
                    f = item.font()
                    f.setBold(True)
                    item.setFont(f)
                self.staff_table.setItem(row, col, item)
        self.staff_empty_hint.setVisible(not self._staff_rows)
        self.staff_count_pill.setText(f"{len(self._staff_rows)} faculty")

    def _view_selected_faculty_periods(self) -> None:
        row = self.staff_table.currentRow()
        if row < 0:
            QMessageBox.information(self, "Faculty periods", "Select a faculty member to view their allocated periods.")
            return
        self._view_faculty_periods(row)

    def _view_faculty_periods(self, row: int) -> None:
        item = self.staff_table.item(row, 0)
        if not item:
            return
        sid = item.text()
        self.tt_view_mode.setCurrentText("Faculty")
        self._reload_tt_targets()
        idx = self.tt_target.findData(sid)
        if idx >= 0:
            self.tt_target.setCurrentIndex(idx)
        self.tabs.setCurrentWidget(self.schedule_tab)

    def _effective_shift_multiplier(self, curr: str, code: str) -> int:
        subj = next((s for s in getattr(self, "_all_subjects", ()) if s.curriculum == curr and s.code == code), None)
        if subj is None:
            return 2
        return len(shifts_for_semester(subj.semester))

    def _regenerate_timetable(self) -> None:
        try:
            result = rebuild_and_save_auto_timetable()
        except Exception as exc:
            QMessageBox.warning(self, "Timetable regeneration failed", str(exc))
            self.banner.setText("Regeneration failed")
            return
        self._schedule_entries = result.entries
        self._schedule_conflicts = result.conflicts
        if result.conflicts:
            preview = " · ".join(result.conflicts[:3])
            extra = f" (+{len(result.conflicts) - 3} more — hover for full list)" if len(result.conflicts) > 3 else ""
            self.tt_conflict_banner.setText(f"{len(result.conflicts)} issue(s): {preview}{extra}")
            self.tt_conflict_banner.setToolTip("\n".join(result.conflicts))
            self.tt_conflict_banner.setVisible(True)
            self.banner.setText(f"Timetable updated ({len(result.conflicts)} issue(s))")
        else:
            self.tt_conflict_banner.setVisible(False)
            self.banner.setText(f"Timetable updated · {len(result.entries)} periods")
        if hasattr(self, "_staff_subjects_map"):
            self._populate_staff_table(self._staff_subjects_map)
        self._reload_tt_targets()

    def refresh_curriculums(self) -> None:
        _sync_curriculum_combo(self.assign_curriculum)
        _sync_curriculum_combo(self.tt_curriculum)
        self.refresh()

    def _reload_tt_targets(self, *_args) -> None:
        mode = self.tt_view_mode.currentText()
        curr = str(self.tt_curriculum.currentData() or "C23")
        self.tt_curriculum.setEnabled(mode == "Semester & Shift")
        prev = self.tt_target.currentData()
        self.tt_target.blockSignals(True)
        self.tt_target.clear()
        if mode == "Semester & Shift":
            sem_set = sorted(
                {s.semester for s in getattr(self, "_all_subjects", ()) if s.curriculum == curr and s.semester != 6}
                | {e.semester for e in self._schedule_entries if e.curriculum == curr and e.semester != 6}
            )
            if not sem_set:
                sem_set = [1, 3, 4, 5]
            for sem in sem_set:
                for shift in shifts_for_semester(sem):
                    self.tt_target.addItem(f"{_semester_label(sem)} · {shift}", (curr, sem, shift))
        else:
            staff_pairs = sorted(
                {(sid, name) for sid, name, _max_p, _active in self._staff_rows},
                key=lambda x: x[1].lower(),
            )
            for sid, name in staff_pairs:
                self.tt_target.addItem(f"{name} ({sid})", sid)
        if prev is not None:
            _restore_combo_data(self.tt_target, prev)
        self.tt_target.blockSignals(False)
        self._render_tt_grid()

    def _render_tt_grid(self, *_args) -> None:
        mode = self.tt_view_mode.currentText()
        target = self.tt_target.currentData()
        if mode == "Semester & Shift" and target is not None:
            curr, sem, shift = target
            filtered = [e for e in self._schedule_entries if (e.curriculum, e.semester, e.shift) == (curr, sem, shift)]
        elif mode == "Faculty" and target is not None:
            filtered = [e for e in self._schedule_entries if e.staff_id == target]
        else:
            filtered = []

        self.tt_empty_hint.setVisible(not filtered)
        if mode == "Faculty" and filtered:
            s1 = sum(1 for e in filtered if e.shift == "1st Shift")
            s2 = sum(1 for e in filtered if e.shift == "2nd Shift")
            self.tt_summary_pill.setText(f"{len(filtered)} period(s)/wk  ·  S1: {s1}  ·  S2: {s2}")
        else:
            self.tt_summary_pill.setText(f"{len(filtered)} period(s) shown · {len(self._schedule_entries)} total")

        self._fill_weekly_grid(self.tt_grid_table, filtered, mode)

    def _reload_semesters(self, *_args) -> None:
        curr = str(self.assign_curriculum.currentData() or "")
        sid = str(self.assign_faculty.currentData() or "")
        self._draft_checked = {
            (c, code)
            for (c, code), pairs in self._assignments.items()
            if c == curr and any(p_sid == sid for p_sid, _name in pairs)
        }
        semesters = sorted({s.semester for s in getattr(self, "_all_subjects", ()) if s.curriculum == curr and s.semester != 6})
        prev_sem = self.assign_semester.currentData()
        self.assign_semester.blockSignals(True)
        self.assign_semester.clear()
        self.assign_semester.addItem("All semesters", None)
        for sem in semesters:
            self.assign_semester.addItem(_semester_label(sem), sem)
        if prev_sem in semesters:
            _restore_combo_data(self.assign_semester, prev_sem)
        else:
            self.assign_semester.setCurrentIndex(0)
        self.assign_semester.blockSignals(False)
        self._reload_subjects_table()

    def _reload_subjects_table(self, *_args) -> None:
        curr = str(self.assign_curriculum.currentData() or "")
        sem = self.assign_semester.currentData()
        sid = str(self.assign_faculty.currentData() or "")
        subjects = sorted(
            [
                s for s in getattr(self, "_all_subjects", ())
                if s.curriculum == curr and s.semester != 6 and (sem is None or s.semester == sem)
            ],
            key=lambda s: (s.semester, s.code),
        )
        self._assign_loading = True
        try:
            self.assign_table.setRowCount(0)
            checked_visible = 0
            for s in subjects:
                row = self.assign_table.rowCount()
                self.assign_table.insertRow(row)
                is_checked = (curr, s.code) in self._draft_checked
                if is_checked:
                    checked_visible += 1
                is_lab = (curr, s.code) in self._lab_codes
                wp = self._weekly_periods.get((curr, s.code), 3 if is_lab else 4)
                other_names = [
                    name for p_sid, name in self._assignments.get((curr, s.code), [])
                    if p_sid != sid
                ]

                chk_item = QTableWidgetItem("")
                chk_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
                chk_item.setCheckState(Qt.Checked if is_checked else Qt.Unchecked)
                chk_item.setData(Qt.UserRole, (curr, s.code))
                chk_item.setTextAlignment(Qt.AlignCenter)

                sem_item = QTableWidgetItem(f"Sem {s.semester}")
                sem_item.setTextAlignment(Qt.AlignCenter)

                code_item = QTableWidgetItem(s.code)
                code_item.setTextAlignment(Qt.AlignCenter)
                font = code_item.font()
                font.setBold(True)
                code_item.setFont(font)

                name_item = QTableWidgetItem(s.name)

                type_item = QTableWidgetItem(f"Lab · {wp}p/wk" if is_lab else f"Theory · {wp}p/wk")
                type_item.setTextAlignment(Qt.AlignCenter)
                if is_lab:
                    type_item.setBackground(QColor("#e8eaed"))
                    type_item.setForeground(QColor("#B45309"))
                else:
                    type_item.setBackground(QColor("#F8FAFC"))
                    type_item.setForeground(QColor("#475569"))

                other_item = QTableWidgetItem(", ".join(other_names) if other_names else "—")
                other_item.setForeground(QColor("#64748B"))

                self.assign_table.setItem(row, 0, chk_item)
                self.assign_table.setItem(row, 1, sem_item)
                self.assign_table.setItem(row, 2, code_item)
                self.assign_table.setItem(row, 3, name_item)
                self.assign_table.setItem(row, 4, type_item)
                self.assign_table.setItem(row, 5, other_item)
        finally:
            self._assign_loading = False

        self.assign_empty_hint.setVisible(not (sid and subjects))
        self.assign_count_pill.setText(f"{checked_visible} / {len(subjects)} checked")
        self._update_assign_load_pill()

    def add_staff(self) -> None:
        name = self.staff_name.text().strip()
        if not name:
            QMessageBox.warning(self, "Faculty", "Enter the faculty member's full name.")
            self.staff_name.setFocus()
            return
        max_p = self.staff_max.value()
        with closing(get_connection()) as conn:
            self._ensure_tables(conn)
            sid = self.staff_id.text().strip() or self._next_staff_id(conn)
            conn.execute(
                """
                INSERT INTO staff (staff_id, name, email, max_periods_per_day, is_active)
                VALUES (?, ?, '', ?, 1)
                ON CONFLICT(staff_id) DO UPDATE SET
                    name = excluded.name,
                    max_periods_per_day = excluded.max_periods_per_day,
                    is_active = 1
                """,
                (sid, name, max_p),
            )
            conn.commit()
        self.staff_id.clear()
        self.staff_name.clear()
        self.refresh()
        self._regenerate_timetable()
        self.banner.setText(f"Saved faculty {name} ({sid})")

    def delete_staff(self) -> None:
        row = self.staff_table.currentRow()
        if row < 0:
            return
        sid = self.staff_table.item(row, 0).text()
        name = self.staff_table.item(row, 1).text()
        if QMessageBox.question(
            self, "Delete faculty", f"Delete {name} ({sid}) and remove their subject assignments?"
        ) != QMessageBox.Yes:
            return
        with closing(get_connection()) as conn:
            self._ensure_tables(conn)
            conn.execute("DELETE FROM staff WHERE staff_id = ?", (sid,))
            conn.commit()
        self.refresh()
        self._regenerate_timetable()
        self.banner.setText(f"Deleted faculty {name}")

    def save_faculty_assignments(self) -> None:
        curr = str(self.assign_curriculum.currentData() or "")
        sid = str(self.assign_faculty.currentData() or "")
        if not (curr and sid):
            QMessageBox.information(self, "Subject assignments", "Select a faculty member first.")
            return
        selected = sorted(code for c, code in self._draft_checked if c == curr)
        with closing(get_connection()) as conn:
            self._ensure_tables(conn)
            conn.execute(
                "DELETE FROM faculty_subjects WHERE staff_id = ? AND curriculum = ?",
                (sid, curr),
            )
            conn.executemany(
                "INSERT INTO faculty_subjects (staff_id, curriculum, subject_code) VALUES (?, ?, ?)",
                [(sid, curr, code) for code in selected],
            )
            conn.commit()
        self.refresh()
        self._regenerate_timetable()
        self.banner.setText(f"Saved {len(selected)} subject(s) for {self.assign_faculty.currentText()}")

    def clear_faculty_assignments(self) -> None:
        curr = str(self.assign_curriculum.currentData() or "")
        sid = str(self.assign_faculty.currentData() or "")
        if not (curr and sid):
            return
        if QMessageBox.question(
            self,
            "Clear assignments",
            f"Remove all {curr} subjects assigned to {self.assign_faculty.currentText()}?",
        ) != QMessageBox.Yes:
            return
        self._draft_checked = {(c, code) for c, code in self._draft_checked if c != curr}
        self.save_faculty_assignments()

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

    def refresh_curriculums(self) -> None:
        self.subject_catalog = list_master_subjects()
        _sync_curriculum_combo(self.curriculum)
        self._curriculum_changed()

    def _curriculum_changed(self, *_args):
        curriculum_code = str(self.curriculum.currentData() or "")
        semesters = list_exam_semesters(curriculum_code) if curriculum_code else ()
        prev_sem = self.semester.currentData()
        self.semester.blockSignals(True)
        self.semester.clear()
        if semesters:
            self.semester.addItem("Select a semester…", None)
            for semester in semesters:
                self.semester.addItem(_semester_label(semester), semester)
            if not (prev_sem is not None and _restore_combo_data(self.semester, prev_sem)):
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
        prev_subj = self.subject.currentData()
        self.subject.blockSignals(True)
        self.subject.clear()
        if subjects:
            self.subject.addItem("Select a subject…", None)
            for subject in subjects:
                self.subject.addItem(
                    f"{subject.code} — {subject.name}",
                    subject.code,
                )
            if not (prev_subj is not None and _restore_combo_data(self.subject, prev_subj)):
                self.subject.setCurrentIndex(0)
        else:
            self.subject.addItem("No subjects available", None)
            self.subject.setCurrentIndex(0)
        self.subject.blockSignals(False)
        self._subject_changed()

    def _subject_changed(self, *_args):
        subject_code = str(self.subject.currentData() or "")
        semester = self.semester.currentData()
        self._selected_language = ""
        prev_exam = self.exam.currentText()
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
            if prev_exam in exams:
                self.exam.setCurrentText(prev_exam)
            else:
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


def next_pin_number(pin: str) -> str:
    """Increment the trailing numeric sequence of a student PIN, preserving padding.

    Examples:
        '24010-CM-001' -> '24010-CM-002'
        '26010CS001'   -> '26010CS002'
    """
    text = pin.strip()
    match = re.search(r"(\d+)$", text)
    if not match:
        return ""
    num_str = match.group(1)
    next_num = str(int(num_str) + 1).zfill(len(num_str))
    return text[: match.start(1)] + next_num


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
        show_save_and_next: bool = False,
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
        self.save_and_next: bool = False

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

        all_fields: list[QLineEdit] = []
        for q in MID_PAPER_QUESTIONS:
            initial = format_mark((existing_marks or {}).get(q.key))
            field = QLineEdit(initial)
            field.setPlaceholderText(f"0–{format_mark(q.max_marks)}")
            field.setAlignment(Qt.AlignCenter)
            field.setFixedWidth(104)
            field.textChanged.connect(self._update_live_total)
            self.inputs[q.key] = field
            all_fields.append(field)
            lbl = QLabel(f"Q{q.label}  <span style='color:#64748B;font-weight:500;'>({format_mark(q.max_marks)}m · {question_cos[q.key]})</span>")
            lbl.setTextFormat(Qt.RichText)
            lbl.setObjectName("FieldLabel")
            if q.section == "A":
                sec_a.addRow(lbl, field)
            else:
                sec_b.addRow(lbl, field)
                if q.key in ("6b", "7b"):
                    sep = QFrame()
                    sep.setFixedHeight(1)
                    sep.setStyleSheet("background:#E2E8F0;margin:2px 0;")
                    sec_b.addRow(sep)
                elif q.key in ("6a", "7a", "8a"):
                    or_lbl = QLabel("— OR —")
                    or_lbl.setAlignment(Qt.AlignCenter)
                    or_lbl.setStyleSheet("color:#94A3B8;font-size:7pt;font-weight:700;letter-spacing:1px;")
                    sec_b.addRow(or_lbl)

        self._question_cos = dict(question_cos)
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
            field.setAlignment(Qt.AlignCenter)
            field.setFixedWidth(104)
            self.assignment_inputs[a_key] = field
            all_fields.append(field)
            lbl = QLabel(f"Assignment {idx}  <span style='color:#64748B;font-weight:500;'>({format_mark(ASSIGNMENT_MAX_MARKS)}m)</span>")
            lbl.setTextFormat(Qt.RichText)
            lbl.setObjectName("FieldLabel")
            assign_form.addRow(lbl, field)

        ec_box = QFrame(self)
        ec_box.setObjectName("DialogPanel")
        ec_form = QFormLayout(ec_box)
        ec_form.setContentsMargins(14, 12, 14, 12)
        ec_form.setSpacing(8)
        ec_title = QLabel("Extra curricular")
        ec_title.setObjectName("DialogSection")
        ec_form.addRow(ec_title)
        self.ec1_input = QLineEdit(format_mark(existing_ec[0]))
        self.ec1_input.setPlaceholderText(f"0–{format_mark(EC_MAX_MARKS)}")
        self.ec1_input.setAlignment(Qt.AlignCenter)
        self.ec1_input.setFixedWidth(104)
        self.ec2_input = QLineEdit(format_mark(existing_ec[1]))
        self.ec2_input.setPlaceholderText(f"0–{format_mark(EC_MAX_MARKS)}")
        self.ec2_input.setAlignment(Qt.AlignCenter)
        self.ec2_input.setFixedWidth(104)
        ec1_lbl = QLabel(f"EC1  <span style='color:#64748B;font-weight:500;'>({format_mark(EC_MAX_MARKS)}m)</span>")
        ec1_lbl.setTextFormat(Qt.RichText)
        ec1_lbl.setObjectName("FieldLabel")
        ec2_lbl = QLabel(f"EC2  <span style='color:#64748B;font-weight:500;'>({format_mark(EC_MAX_MARKS)}m)</span>")
        ec2_lbl.setTextFormat(Qt.RichText)
        ec2_lbl.setObjectName("FieldLabel")
        ec_form.addRow(ec1_lbl, self.ec1_input)
        ec_form.addRow(ec2_lbl, self.ec2_input)
        all_fields.extend((self.ec1_input, self.ec2_input))
        for idx, cur_field in enumerate(all_fields[:-1]):
            nxt_field = all_fields[idx + 1]
            cur_field.returnPressed.connect(nxt_field.setFocus)

        extra_columns.addWidget(assign_box, 1)
        extra_columns.addWidget(ec_box, 1)
        root.addLayout(extra_columns)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.total_preview = QLabel("Total: 0 / 40")
        self.total_preview.setStyleSheet(
            "color:#1E3A5F;background:#EBF2FA;border:1px solid #C5D7EE;"
            "border-radius:10px;padding:6px 14px;font-size:9pt;font-weight:700;"
        )
        cancel_btn = make_button("Cancel")
        cancel_btn.setAutoDefault(False)
        cancel_btn.setDefault(False)
        cancel_btn.clicked.connect(self.reject)
        actions.addWidget(self.total_preview)
        actions.addStretch()
        actions.addWidget(cancel_btn)
        if show_save_and_next:
            next_btn = make_button("Next PIN", False, "arrow-right")
            next_btn.setAutoDefault(False)
            next_btn.setDefault(False)
            next_btn.setToolTip("Save this student and open marks for the next sequential PIN")
            next_btn.clicked.connect(lambda: self._submit(and_next=True))
            actions.addWidget(next_btn)
        save_btn = make_button(submit_label, True, "check")
        save_btn.setDefault(False)
        save_btn.setAutoDefault(False)
        save_btn.clicked.connect(lambda: self._submit(and_next=False))
        actions.addWidget(save_btn)
        root.addLayout(actions)
        self._update_live_total()

    def _update_live_total(self) -> None:
        if not hasattr(self, "total_preview"):
            return
        draft: dict[str, float | None] = {}
        for q in MID_PAPER_QUESTIONS:
            raw = self.inputs[q.key].text().strip()
            if not raw:
                draft[q.key] = None
                continue
            try:
                val = parse_mark(raw, q.max_marks)
                draft[q.key] = val
            except ValueError:
                draft[q.key] = None
        total, _ = compute_student_totals(self._question_cos, draft)
        self.total_preview.setText(f"Total: {format_mark(total) or '0'} / 40")

    def _submit(self, and_next: bool = False) -> None:
        collected: dict[str, float | None] = {}
        for q in MID_PAPER_QUESTIONS:
            raw = self.inputs[q.key].text().strip()
            if not raw:
                QMessageBox.warning(
                    self,
                    "Missing marks",
                    f"Question {q.label}: Please enter marks for every question before saving.",
                )
                self.inputs[q.key].setFocus()
                return
            try:
                collected[q.key] = parse_mark(raw, q.max_marks)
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
            raw_a = self.assignment_inputs[a_key].text().strip()
            if not raw_a:
                QMessageBox.warning(
                    self,
                    "Missing marks",
                    f"Assignment {idx}: Please enter marks before saving.",
                )
                self.assignment_inputs[a_key].setFocus()
                return
            try:
                collected_assignments[a_key] = parse_mark(
                    raw_a,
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

        raw_ec1 = self.ec1_input.text().strip()
        if not raw_ec1:
            QMessageBox.warning(self, "Missing marks", "EC1: Please enter marks before saving.")
            self.ec1_input.setFocus()
            return
        try:
            ec1 = parse_mark(raw_ec1, EC_MAX_MARKS)
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid marks", f"EC1: {exc}")
            self.ec1_input.setFocus()
            return

        raw_ec2 = self.ec2_input.text().strip()
        if not raw_ec2:
            QMessageBox.warning(self, "Missing marks", "EC2: Please enter marks before saving.")
            self.ec2_input.setFocus()
            return
        try:
            ec2 = parse_mark(raw_ec2, EC_MAX_MARKS)
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid marks", f"EC2: {exc}")
            self.ec2_input.setFocus()
            return

        self.parsed_marks = collected
        self.parsed_assignments = collected_assignments
        self.parsed_ec1 = ec1
        self.parsed_ec2 = ec2
        self.save_and_next = and_next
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
            combo.setMinimumWidth(116)
            self.selectors[q.key] = combo
            lbl = QLabel(f"Q{q.label}  <span style='color:#64748B;font-weight:500;'>({format_mark(q.max_marks)}m)</span>")
            lbl.setTextFormat(Qt.RichText)
            lbl.setObjectName("FieldLabel")
            if q.section == "A":
                sec_a.addRow(lbl, combo)
            else:
                sec_b.addRow(lbl, combo)
                if q.key in ("6b", "7b"):
                    sep = QFrame()
                    sep.setFixedHeight(1)
                    sep.setStyleSheet("background:#E2E8F0;margin:2px 0;")
                    sec_b.addRow(sep)
                elif q.key in ("6a", "7a", "8a"):
                    or_lbl = QLabel("— OR —")
                    or_lbl.setAlignment(Qt.AlignCenter)
                    or_lbl.setStyleSheet("color:#94A3B8;font-size:7pt;font-weight:700;letter-spacing:1px;")
                    sec_b.addRow(or_lbl)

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
        root.setContentsMargins(20, 16, 20, 18)
        root.setSpacing(10)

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

        rec_card, rec_box = card(view)
        rec_hdr = QHBoxLayout()
        rec_title = QLabel("Recorded mid papers")
        rec_title.setObjectName("CardTitle")
        self.recorded_count_label = QLabel("0 recorded paper(s)")
        self.recorded_count_label.setObjectName("TopbarHint")
        dbl_hint = QLabel("Double-click to open · Right-click for options")
        dbl_hint.setObjectName("Muted")
        rec_hdr.addWidget(rec_title)
        rec_hdr.addStretch()
        rec_hdr.addWidget(dbl_hint, 0, Qt.AlignVCenter)
        rec_hdr.addWidget(self.recorded_count_label, 0, Qt.AlignVCenter)
        rec_box.addLayout(rec_hdr)

        self.empty_recorded_hint = QLabel(
            "No mid papers recorded yet. Click 'Add CO Entry' above to configure a CO format and start entering marks."
        )
        self.empty_recorded_hint.setObjectName("EmptyHint")
        self.empty_recorded_hint.setWordWrap(True)
        rec_box.addWidget(self.empty_recorded_hint)

        self.recorded_table = QTableWidget(0, 6)
        self.recorded_table.setHorizontalHeaderLabels(
            ["Curriculum", "Semester", "Shift", "Subject", "Mid exam", "Students"]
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
        r_header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        r_header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        r_header.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        self.recorded_table.cellDoubleClicked.connect(
            lambda row, _col: self.open_recorded_exam(row)
        )
        bind_row_context_menu(
            self.recorded_table,
            lambda row: [
                ("Open paper", "arrow-right", lambda r=row: self.open_recorded_exam(r)),
                None,
                ("Delete paper", "trash", self.delete_selected_exam),
            ],
        )
        rec_box.addWidget(self.recorded_table, 1)
        root.addWidget(rec_card, 1)
        return view

    def _build_entry_view(self) -> QWidget:
        view = QWidget()
        root = QVBoxLayout(view)
        root.setContentsMargins(18, 12, 18, 14)
        root.setSpacing(10)

        # Compact single-row header: Back + Title + Status + CO Format + Export CSV
        header_row = QHBoxLayout()
        header_row.setSpacing(10)
        self.back_btn = make_button("← Recorded")
        self.back_btn.setToolTip("Back to recorded papers")
        self.back_btn.clicked.connect(self.show_recorded_list)
        title_lbl = QLabel("CO Marks Entry")
        title_lbl.setObjectName("PageTitle")
        self.exam_status = QLabel("Ready")
        self.exam_status.setObjectName("TopbarHint")
        self.co_status_pill = QLabel("REQUIRED")
        self.co_status_pill.setObjectName("CoPillWarn")
        self.edit_co_btn = make_button("Set CO format", True, "target")
        self.edit_co_btn.clicked.connect(self.edit_co_format)
        self.export_csv_btn = make_button("Export CSV", icon_name="export")
        self.export_csv_btn.clicked.connect(self.export_csv)

        header_row.addWidget(self.back_btn)
        header_row.addWidget(title_lbl)
        header_row.addWidget(self.exam_status, 0, Qt.AlignVCenter)
        header_row.addStretch()
        header_row.addWidget(self.co_status_pill, 0, Qt.AlignVCenter)
        header_row.addWidget(self.edit_co_btn)
        header_row.addWidget(self.export_csv_btn)
        root.addLayout(header_row)

        # Unified exam context & CO format card
        ctx_card, ctx_box = card(view)
        ctx_box.setContentsMargins(14, 12, 14, 12)
        ctx_box.setSpacing(8)
        ctx_grid = QGridLayout()
        ctx_grid.setHorizontalSpacing(10)
        ctx_grid.setVerticalSpacing(4)

        self.year = SymbolComboBox()
        _sync_curriculum_combo(self.year, code_only=True)
        self.curriculum = self.year

        self.semester = SymbolComboBox()
        for sem in sorted({s.semester for s in self.subject_catalog}):
            self.semester.addItem(_semester_label(sem), sem)

        self.shift = SymbolComboBox()
        self.shift.addItems(list(SHIFTS))

        self.subject = SymbolComboBox()

        self.mid_exam = SymbolComboBox()

        for col, (label, widget) in enumerate((
            ("Curriculum", self.year),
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
        ctx_grid.setColumnStretch(3, 3)
        ctx_grid.setColumnStretch(4, 1)
        ctx_box.addLayout(ctx_grid)

        hint_row = QHBoxLayout()
        hint_row.setSpacing(8)
        self.syllabus_hint = QLabel("")
        self.syllabus_hint.setObjectName("Muted")
        self.syllabus_hint.setWordWrap(True)
        self.assign_badge = QLabel("3 ASSIGNMENTS · 5M EACH")
        self.assign_badge.setObjectName("StatusPill")
        hint_row.addWidget(self.syllabus_hint, 1)
        hint_row.addWidget(self.assign_badge)
        ctx_box.addLayout(hint_row)

        self.co_summary = QLabel("")
        self.co_summary.setObjectName("WarnBanner")
        self.co_summary.setWordWrap(True)
        ctx_box.addWidget(self.co_summary)
        root.addWidget(ctx_card)

        # Full-height student marks workspace
        marks_card, marks_box = card(view)
        marks_box.setContentsMargins(14, 12, 14, 12)
        marks_box.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.add_student_btn = make_button("Add student", False, "plus")
        self.add_student_btn.clicked.connect(self.add_student)
        self.next_pin_btn = make_button("Next PIN", False, "arrow-right")
        self.next_pin_btn.setVisible(False)
        self.next_pin_btn.clicked.connect(self.add_next_pin)

        legend_total = QLabel("Total / 40")
        legend_total.setStyleSheet("color:#1E40AF;background:#EFF6FF;border:1px solid #BFDBFE;border-radius:8px;padding:2px 8px;font-size:7.3pt;font-weight:700;")
        legend_assign = QLabel("A / 5")
        legend_assign.setStyleSheet("color:#0F766E;background:#F0FDFA;border:1px solid #99F6E4;border-radius:8px;padding:2px 8px;font-size:7.3pt;font-weight:700;")
        legend_ec = QLabel("EC1–EC2")
        legend_ec.setStyleSheet("color:#92400E;background:#FFFBEB;border:1px solid #FDE68A;border-radius:8px;padding:2px 8px;font-size:7.3pt;font-weight:700;")
        row_hint = QLabel("Right-click row for options")
        row_hint.setObjectName("Muted")

        bar.addWidget(self.add_student_btn)
        bar.addWidget(self.next_pin_btn)
        bar.addStretch()
        bar.addWidget(row_hint, 0, Qt.AlignVCenter)
        bar.addWidget(legend_total, 0, Qt.AlignVCenter)
        bar.addWidget(legend_assign, 0, Qt.AlignVCenter)
        bar.addWidget(legend_ec, 0, Qt.AlignVCenter)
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
        bind_row_context_menu(
            self.marks_table,
            lambda _row: [
                ("Edit marks", "document", self.edit_selected_student),
                None,
                ("Delete student", "trash", self.delete_selected_student),
            ],
        )
        marks_box.addWidget(self.marks_table, 1)
        root.addWidget(marks_card, 1)

        self.semester.currentIndexChanged.connect(self._semester_changed)
        self.year.currentTextChanged.connect(self._curriculum_changed)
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

        curr_code = self._curriculum_code(rec.academic_year)
        subjects = [
            s for s in self.subject_catalog
            if s.semester == rec.semester and s.curriculum == curr_code
        ]
        if not subjects:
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

    @staticmethod
    def _curriculum_code(label: str) -> str:
        cleaned = label.strip().upper().replace("-", "")
        return cleaned or "C23"

    def refresh_curriculums(self) -> None:
        self.subject_catalog = list_master_subjects()
        _sync_curriculum_combo(self.year, code_only=True)
        self._curriculum_changed()

    def _curriculum_changed(self, *_args):
        curr_code = self._curriculum_code(self.year.currentText())
        sems = sorted({s.semester for s in self.subject_catalog if s.curriculum == curr_code})
        if not sems:
            sems = sorted({s.semester for s in self.subject_catalog})
        prev_sem = self.semester.currentData()
        self.semester.blockSignals(True)
        self.semester.clear()
        for sem in sems:
            self.semester.addItem(_semester_label(sem), sem)
        if not (prev_sem is not None and _restore_combo_data(self.semester, prev_sem)):
            self.semester.setCurrentIndex(0)
        self.semester.blockSignals(False)
        self._semester_changed()

    def _semester_changed(self, *_args):
        sem = self.semester.currentData()
        curr_code = self._curriculum_code(self.year.currentText())
        subjects = [
            s for s in self.subject_catalog
            if s.semester == sem and s.curriculum == curr_code
        ]
        if not subjects:
            subjects = [s for s in self.subject_catalog if s.semester == sem]
        prev_subj = self.subject.currentData()
        self.subject.blockSignals(True)
        self.subject.clear()
        for subj in subjects:
            self.subject.addItem(f"{subj.code} — {subj.name}", subj.code)
        if not (prev_subj is not None and _restore_combo_data(self.subject, prev_subj)):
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
        button.setIcon(make_icon(icon_name, "#FFFFFF" if primary else "#334969"))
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
        self.co_summary.setTextFormat(Qt.RichText)
        self.co_summary.style().unpolish(self.co_summary)
        self.co_summary.style().polish(self.co_summary)

        def _chips(section: str) -> str:
            parts = []
            for q in MID_PAPER_QUESTIONS:
                if q.section != section:
                    continue
                co = html.escape(self._question_cos[q.key])
                parts.append(
                    f'<span style="color:#475569;font-weight:600;">{html.escape(q.label)}</span>'
                    f'&nbsp;<span style="color:#1E40AF;font-weight:700;">{co}</span>'
                )
            return "&nbsp;&nbsp;&nbsp;·&nbsp;&nbsp;&nbsp;".join(parts)

        self.co_summary.setText(
            f'<table cellspacing="0" cellpadding="2">'
            f'<tr><td style="color:#334969;font-weight:700;font-size:7.6pt;padding-right:10px;">SECTION A</td><td>{_chips("A")}</td></tr>'
            f'<tr><td style="color:#334969;font-weight:700;font-size:7.6pt;padding-right:10px;">SECTION B</td><td>{_chips("B")}</td></tr>'
            f'</table>'
        )
        self.co_summary.setMinimumHeight(46)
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
            QMessageBox.information(self, "CO Marks Entry", "Select curriculum, semester, shift, subject, and mid exam first.")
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
        header.setMinimumHeight(42)
        header.setMinimumSectionSize(36)
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        for col in range(1, len(headers)):
            header.setSectionResizeMode(col, QHeaderView.Stretch)

        for student in self._students:
            row = self.marks_table.rowCount()
            self.marks_table.insertRow(row)
            self._populate_row(row, student, q_cos)
        self._update_next_pin_button()

    def _compute_next_pin(self) -> str:
        if not self._students:
            return ""
        base_pin = self._students[-1].pin
        existing = {s.pin.casefold() for s in self._students}
        candidate = next_pin_number(base_pin)
        guard = 0
        while candidate and candidate.casefold() in existing and guard < 1000:
            candidate = next_pin_number(candidate)
            guard += 1
        return candidate

    def _update_next_pin_button(self) -> None:
        if not hasattr(self, "next_pin_btn"):
            return
        nxt = self._compute_next_pin()
        show = bool(nxt and self._co_format_set)
        self.next_pin_btn.setVisible(show)
        self.next_pin_btn.setEnabled(show)
        if nxt:
            self.next_pin_btn.setText(f"Next: {nxt}")
            self.next_pin_btn.setToolTip(f"Add marks for {nxt}")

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
        assign_bg = QColor("#F0FDFA")
        assign_fg = QColor("#0F766E")
        for idx in range(self._assignment_count):
            a_key = f"A{idx + 1}"
            item = QTableWidgetItem(format_mark(student.assignments.get(a_key)))
            item.setTextAlignment(Qt.AlignCenter)
            item.setBackground(assign_bg)
            item.setForeground(assign_fg)
            self.marks_table.setItem(row, assign_col + idx, item)

        ec_col = self._ec_start_col()
        ec_bg = QColor("#FFFBEB")
        ec_fg = QColor("#92400E")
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
        total_item.setForeground(QColor("#1E40AF"))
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
            self.store.upsert_student_marks(
                *key, updated.pin, updated.marks, updated.assignments,
                ec1=new_ec1, ec2=new_ec2, update_ec=True,
            )
            self.exam_status.setText(f"Saved {ec_label} for {updated.pin}")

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
            else (None, None)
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
            show_save_and_next=False,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        self._last_save_and_next = bool(dialog.save_and_next)
        return (
            dialog.parsed_marks,
            dialog.parsed_assignments,
            dialog.parsed_ec1,
            dialog.parsed_ec2,
        )

    def add_next_pin(self) -> None:
        nxt = self._compute_next_pin()
        if not nxt:
            self.add_student()
            return
        self._add_student_with_pin(nxt)

    def add_student(self):
        key = self._exam_key()
        if not key:
            QMessageBox.information(self, "CO Marks Entry", "Select curriculum, semester, shift, subject, and mid exam first.")
            return
        if not self._co_format_set:
            QMessageBox.warning(
                self,
                "CO format required",
                "Please set and save the CO format for this mid paper before adding student marks.",
            )
            return
        raw_pin, ok = QInputDialog.getText(
            self,
            "Add student",
            "Enter PIN:",
        )
        if not ok:
            return
        pin = raw_pin.strip()
        if not pin:
            QMessageBox.warning(self, "Student PIN", "Enter a student PIN number.")
            return
        self._add_student_with_pin(pin)

    def _add_student_with_pin(self, pin: str) -> None:
        key = self._exam_key()
        if not key or not self._co_format_set:
            return
        current_pin = pin.strip()
        while current_pin:
            existing = next(
                (s for s in self._students if s.pin.casefold() == current_pin.casefold()),
                None,
            )
            q_cos = self.current_question_cos()
            self._last_save_and_next = False
            result = self._prompt_student_marks(
                current_pin, key, q_cos, existing_student=existing
            )
            if result is None:
                return
            entered_marks, entered_assignments, ec1, ec2 = result
            target_pin = existing.pin if existing else current_pin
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
            self._load_exam_data()
            for row, s in enumerate(self._students):
                if s.pin.casefold() == target_pin.casefold():
                    self.marks_table.setCurrentCell(row, 0)
                    break
            verb = "Updated" if existing else "Added"
            self.exam_status.setText(f"{verb} {target_pin} · {len(self._students)} student(s)")
            if not self._last_save_and_next:
                return
            current_pin = self._compute_next_pin()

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


class _SemesterResultDialog(QDialog):
    """Show a student's full subject-wise semester marks imported from an official PDF."""

    def __init__(self, record: StudentSemesterResult, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Semester marks · {record.pin}")
        self.setModal(True)
        self.setMinimumWidth(720)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(12)

        title = QLabel(f"{record.student_name}  ({record.pin})")
        title.setObjectName("ModuleTitle")
        meta = QLabel(
            f"{record.curriculum}  ·  {_semester_label(record.semester)}  ·  {record.exam_session}  ·  "
            f"Total: {format_mark(record.grand_total)}  ·  GPA: {record.gpa if record.gpa is not None else '—'}  ·  {record.result}"
        )
        meta.setObjectName("MetricLine")
        meta.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(meta)

        table = QTableWidget(len(record.subjects), 8)
        table.setHorizontalHeaderLabels(
            ["Paper", "External", "Internal", "Total", "Grade pts", "Credits", "Grade", "Result"]
        )
        table.verticalHeader().hide()
        table.verticalHeader().setDefaultSectionSize(38)
        table.horizontalHeader().setMinimumHeight(38)
        table.setShowGrid(True)
        table.setAlternatingRowColors(True)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        hdr = table.horizontalHeader()
        for col in range(8):
            hdr.setSectionResizeMode(col, QHeaderView.Stretch)

        for row, s in enumerate(record.subjects):
            vals = (
                s.paper_code,
                format_mark(s.external) or s.raw_external or "—",
                format_mark(s.internal) or s.raw_internal or "—",
                format_mark(s.total) or s.raw_total or "—",
                format_mark(s.grade_points) or "—",
                f"{s.credits_earned:.1f}" if s.credits_earned is not None else "—",
                s.grade or "—",
                s.sub_result or "—",
            )
            for col, text in enumerate(vals):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignCenter)
                if col in (0, 3, 6, 7):
                    f = item.font()
                    f.setBold(True)
                    item.setFont(f)
                if col == 7:
                    if text == "P":
                        item.setBackground(QColor("#f2f6fb"))
                        item.setForeground(QColor("#475569"))
                    elif text == "N":
                        item.setBackground(QColor("#e8eaed"))
                        item.setForeground(QColor("#334969"))
                        item.setToolTip("Previously passed in an earlier exam")
                    elif text in {"F", "AB", "A"}:
                        item.setBackground(QColor("#FEF2F2"))
                        item.setForeground(QColor("#B91C1C"))
                table.setItem(row, col, item)
        table.setMinimumHeight(320)
        root.addWidget(table, 1)

        actions = QHBoxLayout()
        close_btn = make_button("Close", True, "check")
        close_btn.clicked.connect(self.accept)
        actions.addStretch()
        actions.addWidget(close_btn)
        root.addLayout(actions)


class SemesterMarksPage(QWidget):
    """Import official SBTET results PDFs (single file or folder) and browse student marks."""

    def __init__(self, store: SemesterMarksStore | None = None, parent=None):
        super().__init__(parent)
        self.store = store or SemesterMarksStore()
        self._all_results: list[StudentSemesterResult] = []
        self._visible_results: list[StudentSemesterResult] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(32, 24, 32, 24)
        root.setSpacing(14)

        header_row = QHBoxLayout()
        header_row.addWidget(
            heading(
                "Semester marks",
                "Import official SBTET results PDFs (single file or entire folder) to automatically extract student names, marks, and GPA.",
            ),
            1,
        )
        import_pdf_btn = make_button("Import PDF", True, "pdf")
        import_pdf_btn.clicked.connect(self.import_single_pdf)
        import_folder_btn = make_button("Import folder", icon_name="export")
        import_folder_btn.clicked.connect(self.import_folder)
        header_row.addWidget(import_folder_btn, 0, Qt.AlignTop)
        header_row.addWidget(import_pdf_btn, 0, Qt.AlignTop)
        root.addLayout(header_row)

        stats_row = QHBoxLayout()
        stats_row.setSpacing(12)
        self.stat_students = QLabel("0")
        self.stat_passed = QLabel("0")
        self.stat_avg_gpa = QLabel("—")
        for caption, value_lbl, icon_name in (
            ("STUDENTS", self.stat_students, "user-plus"),
            ("PASSED", self.stat_passed, "check"),
            ("AVG GPA", self.stat_avg_gpa, "chart"),
        ):
            stat_card, stat_box = card(self)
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

        list_card, list_box = card(self)
        hdr_row = QHBoxLayout()
        hdr_title = QLabel("Imported results")
        hdr_title.setObjectName("CardTitle")
        self.count_pill = QLabel("0 student(s)")
        self.count_pill.setObjectName("TopbarHint")
        hdr_row.addWidget(hdr_title)
        hdr_row.addStretch()
        hdr_row.addWidget(self.count_pill, 0, Qt.AlignVCenter)
        list_box.addLayout(hdr_row)

        bar = QHBoxLayout()
        bar.setSpacing(10)
        self.curriculum_filter = SymbolComboBox()
        self.curriculum_filter.setMinimumWidth(125)
        self.sem_filter = SymbolComboBox()
        self.sem_filter.setMinimumWidth(125)
        self.type_filter = SymbolComboBox()
        self.type_filter.addItem("All types", None)
        self.type_filter.addItem("Regular", "Regular")
        self.type_filter.addItem("Supplementary", "Supplementary")
        self.type_filter.setMinimumWidth(125)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search PIN or student name…")
        self.search_input.setMinimumWidth(160)
        self.export_btn = make_button("Export CSV", icon_name="export")
        self.export_btn.clicked.connect(self.export_csv)
        bar.addWidget(self.curriculum_filter)
        bar.addWidget(self.sem_filter)
        bar.addWidget(self.type_filter)
        bar.addWidget(self.search_input, 1)
        bar.addWidget(self.export_btn)
        list_box.addLayout(bar)

        self.empty_hint = QLabel(
            "No semester results imported yet. Click 'Import PDF' or 'Import folder' above to load official SBTET results."
        )
        self.empty_hint.setObjectName("EmptyHint")
        self.empty_hint.setWordWrap(True)
        list_box.addWidget(self.empty_hint)

        self.results_table = QTableWidget(0, 9)
        self.results_table.setHorizontalHeaderLabels(
            ["PIN", "Student name", "Curriculum", "Semester", "Type", "Total", "GPA", "Result", "Papers"]
        )
        self.results_table.verticalHeader().hide()
        self.results_table.verticalHeader().setDefaultSectionSize(42)
        self.results_table.horizontalHeader().setMinimumHeight(38)
        self.results_table.setShowGrid(True)
        self.results_table.setAlternatingRowColors(True)
        self.results_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.results_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.results_table.setMinimumHeight(280)
        hdr = self.results_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(7, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(8, QHeaderView.ResizeToContents)
        self.results_table.cellDoubleClicked.connect(self._open_result_dialog)
        bind_row_context_menu(
            self.results_table,
            lambda row: [
                ("View marks breakdown", "document", lambda r=row: self._open_result_dialog(r, 0)),
                None,
                ("Delete result", "trash", self.delete_selected),
            ],
        )
        list_box.addWidget(self.results_table, 1)
        root.addWidget(list_card, 1)

        self.curriculum_filter.currentIndexChanged.connect(self._render_table)
        self.sem_filter.currentIndexChanged.connect(self._render_table)
        self.type_filter.currentIndexChanged.connect(self._render_table)
        self.search_input.textChanged.connect(self._render_table)
        self.refresh()

    def refresh(self) -> None:
        self._all_results = self.store.list_results()
        prev_curr = self.curriculum_filter.currentData()
        prev_sem = self.sem_filter.currentData()

        self.curriculum_filter.blockSignals(True)
        self.curriculum_filter.clear()
        self.curriculum_filter.addItem("All curriculums", None)
        currs = sorted({code for code, _year in list_curriculums()} | {r.curriculum for r in self._all_results if r.curriculum})
        for code in currs:
            self.curriculum_filter.addItem(code, code)
        if prev_curr is not None:
            _restore_combo_data(self.curriculum_filter, prev_curr)
        self.curriculum_filter.blockSignals(False)

        self.sem_filter.blockSignals(True)
        self.sem_filter.clear()
        self.sem_filter.addItem("All semesters", None)
        for sem in sorted({r.semester for r in self._all_results if r.semester > 0}):
            self.sem_filter.addItem(_semester_label(sem), sem)
        if prev_sem is not None:
            _restore_combo_data(self.sem_filter, prev_sem)
        self.sem_filter.blockSignals(False)

        self._render_table()

    def _render_table(self, *_args) -> None:
        curr = self.curriculum_filter.currentData()
        sem = self.sem_filter.currentData()
        exam_type = self.type_filter.currentData()
        query = self.search_input.text().strip().casefold()

        self._visible_results = [
            r for r in self._all_results
            if (curr is None or r.curriculum == curr)
            and (sem is None or r.semester == sem)
            and (exam_type is None or r.exam_type == exam_type)
            and (not query or query in r.pin.casefold() or query in r.student_name.casefold())
        ]

        self.results_table.setRowCount(0)
        passed = 0
        gpas: list[float] = []
        for r in self._visible_results:
            row = self.results_table.rowCount()
            self.results_table.insertRow(row)
            if r.result.upper() == "PASS":
                passed += 1
            if r.gpa is not None:
                gpas.append(r.gpa)
            vals = (
                r.pin,
                r.student_name,
                r.curriculum or "—",
                _semester_label(r.semester) if r.semester else "—",
                r.exam_type or "Regular",
                format_mark(r.grand_total) or "—",
                f"{r.gpa:.2f}" if r.gpa is not None else "—",
                r.result or "—",
                str(len(r.subjects)),
            )
            for col, text in enumerate(vals):
                item = QTableWidgetItem(text)
                if col != 1:
                    item.setTextAlignment(Qt.AlignCenter)
                if col in (0, 5, 6, 7):
                    f = item.font()
                    f.setBold(True)
                    item.setFont(f)
                if col == 7:
                    if text.upper() == "PASS":
                        item.setBackground(QColor("#f2f6fb"))
                        item.setForeground(QColor("#475569"))
                    elif text.upper() == "PROMOTED":
                        item.setBackground(QColor("#FFF7ED"))
                        item.setForeground(QColor("#9A3412"))
                    elif text.upper() == "FAIL":
                        item.setBackground(QColor("#FEF2F2"))
                        item.setForeground(QColor("#B91C1C"))
                self.results_table.setItem(row, col, item)

        unique_students = len({r.pin.casefold() for r in self._visible_results})
        self.empty_hint.setVisible(not self._all_results)
        if unique_students != len(self._visible_results):
            self.count_pill.setText(f"{len(self._visible_results)} record(s) · {unique_students} student(s)")
        else:
            self.count_pill.setText(f"{unique_students} student(s)")
        self.stat_students.setText(str(unique_students))
        self.stat_passed.setText(str(passed))
        self.stat_avg_gpa.setText(f"{sum(gpas) / len(gpas):.2f}" if gpas else "—")

    def import_single_pdf(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Import semester results PDF", "", "PDF files (*.pdf)"
        )
        if not path:
            return
        try:
            parsed = parse_results_pdf(path)
        except Exception as exc:
            QMessageBox.warning(self, "Import failed", f"Could not read PDF:\n{exc}")
            return
        if not parsed:
            QMessageBox.warning(
                self,
                "No results found",
                "Could not detect any student PIN/marks in this PDF. Make sure it is a text-based official SBTET results PDF (not a scanned image).",
            )
            return
        count = self.store.upsert_results(parsed)
        self.refresh()
        QMessageBox.information(
            self,
            "Import complete",
            f"Imported {count} student record(s) from:\n{Path(path).name}",
        )

    def import_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select folder with results PDFs")
        if not folder:
            return
        parsed, errors = parse_results_folder(folder)
        if not parsed:
            detail = "\n".join(errors[:6]) or "No PDF files found in the selected folder."
            QMessageBox.warning(self, "No results imported", detail)
            return
        count = self.store.upsert_results(parsed)
        self.refresh()
        msg = f"Imported {count} student record(s) from:\n{folder}"
        if errors:
            msg += f"\n\nSkipped {len(errors)} file(s):\n" + "\n".join(errors[:5])
        QMessageBox.information(self, "Folder import complete", msg)

    def _open_result_dialog(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._visible_results):
            _SemesterResultDialog(self._visible_results[row], self).exec()

    def delete_selected(self) -> None:
        row = self.results_table.currentRow()
        if row < 0 or row >= len(self._visible_results):
            return
        rec = self._visible_results[row]
        if QMessageBox.question(
            self,
            "Delete result",
            f"Delete imported marks for {rec.student_name} ({rec.pin}) — {rec.exam_session}?",
        ) != QMessageBox.Yes:
            return
        self.store.delete_result(rec.curriculum, rec.semester, rec.exam_session, rec.pin)
        self.refresh()

    def export_csv(self) -> None:
        if not self._visible_results:
            QMessageBox.information(self, "Export CSV", "Import at least one result PDF before exporting.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export semester marks as CSV", "semester_marks.csv", "CSV files (*.csv)"
        )
        if not path:
            return
        paper_codes = sorted({s.paper_code for r in self._visible_results for s in r.subjects})
        header = ["PIN", "Name", "Curriculum", "Semester", "Exam Session"] + paper_codes + ["Grand Total", "GPA", "Result"]
        with open(path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(header)
            for r in self._visible_results:
                by_code = {s.paper_code: format_mark(s.total) or s.raw_total for s in r.subjects}
                writer.writerow(
                    [r.pin, r.student_name, r.curriculum, r.semester, r.exam_session]
                    + [by_code.get(code, "") for code in paper_codes]
                    + [format_mark(r.grand_total), f"{r.gpa:.2f}" if r.gpa is not None else "", r.result]
                )
        QMessageBox.information(self, "Export CSV", f"Saved semester marks to:\n{path}")


_MONTH_NAMES = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


class _MonthPickerDialog(QDialog):
    """Calendar-style month & year picker dialog."""

    def __init__(self, current_ym: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Select month")
        self.setModal(True)
        self.setMinimumWidth(340)
        parts = current_ym.split("-", 1)
        self._year = int(parts[0]) if len(parts) == 2 and parts[0].isdigit() else date.today().year
        self._selected_year = self._year
        self._selected_month = int(parts[1]) if len(parts) == 2 and parts[1].isdigit() else date.today().month

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        nav = QHBoxLayout()
        prev_btn = make_button("◀")
        prev_btn.setMaximumWidth(46)
        prev_btn.clicked.connect(lambda: self._shift_year(-1))
        self.year_label = QLabel(str(self._year))
        self.year_label.setAlignment(Qt.AlignCenter)
        self.year_label.setObjectName("ModuleTitle")
        next_btn = make_button("▶")
        next_btn.setMaximumWidth(46)
        next_btn.clicked.connect(lambda: self._shift_year(1))
        nav.addWidget(prev_btn)
        nav.addWidget(self.year_label, 1)
        nav.addWidget(next_btn)
        root.addLayout(nav)

        grid = QGridLayout()
        grid.setSpacing(8)
        self._month_btns: list[QPushButton] = []
        for idx, name in enumerate(_MONTH_NAMES, start=1):
            btn = make_button(name)
            btn.setMinimumHeight(40)
            btn.clicked.connect(lambda _checked=False, m=idx: self._pick(m))
            grid.addWidget(btn, (idx - 1) // 3, (idx - 1) % 3)
            self._month_btns.append(btn)
        root.addLayout(grid)
        self._refresh_highlight()

    def _shift_year(self, delta: int) -> None:
        self._year += delta
        self.year_label.setText(str(self._year))
        self._refresh_highlight()

    def _refresh_highlight(self) -> None:
        for idx, btn in enumerate(self._month_btns, start=1):
            is_sel = self._year == self._selected_year and idx == self._selected_month
            btn.setProperty("primary", is_sel)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _pick(self, month: int) -> None:
        self._selected_year = self._year
        self._selected_month = month
        self.accept()

    def selected_year_month(self) -> str:
        return f"{self._selected_year:04d}-{self._selected_month:02d}"


class AttendancePage(QWidget):
    """Monthly attendance summary sheet per curriculum, semester, and shift."""

    _SEM_OPTIONS = (1, 3, 4, 5, 6)

    def __init__(self, store: AttendanceStore | None = None, parent=None):
        super().__init__(parent)
        self.store = store or AttendanceStore()
        self._records: list[MonthlyAttendance] = []
        self._loading = False

        root = QVBoxLayout(self)
        root.setContentsMargins(32, 24, 32, 24)
        root.setSpacing(14)

        root.addWidget(
            heading(
                "Attendance",
                "Record monthly Present, Absent, Working days, Attended, and Percentage per curriculum, semester, and shift.",
            )
        )

        ctx_card, ctx_box = card(self, "Select class & month")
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
        for sem in self._SEM_OPTIONS:
            self.semester.addItem(_semester_label(sem), sem)

        self.shift = SymbolComboBox()
        self.shift.addItems(list(SHIFTS))

        self._year_month = date.today().strftime("%Y-%m")
        self.month_btn = make_button(self._format_month_label(self._year_month), icon_name="calendar")
        self.month_btn.setMinimumWidth(145)
        self.month_btn.clicked.connect(self._open_month_picker)

        for col, (label, widget) in enumerate((
            ("Curriculum", self.curriculum),
            ("Semester", self.semester),
            ("Shift", self.shift),
            ("Month", self.month_btn),
        )):
            lbl = QLabel(label)
            lbl.setObjectName("FieldLabel")
            grid.addWidget(lbl, 0, col)
            grid.addWidget(widget, 1, col)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        grid.setColumnStretch(3, 1)
        ctx_box.addLayout(grid)

        self.shift_note = QLabel("")
        self.shift_note.setObjectName("InfoBanner")
        self.shift_note.setWordWrap(True)
        self.shift_note.setVisible(False)
        ctx_box.addWidget(self.shift_note)
        root.addWidget(ctx_card)

        sheet_card, sheet_box = card(self)
        hdr = QHBoxLayout()
        title = QLabel("Monthly attendance sheet")
        title.setObjectName("CardTitle")
        self.summary_pill = QLabel("0 student(s)")
        self.summary_pill.setObjectName("TopbarHint")
        hdr.addWidget(title)
        hdr.addStretch()
        hdr.addWidget(self.summary_pill, 0, Qt.AlignVCenter)
        sheet_box.addLayout(hdr)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.pin_input = QLineEdit()
        self.pin_input.setPlaceholderText("PIN (e.g. 24010-CM-001)")
        self.pin_input.setMinimumWidth(185)
        self.pin_input.returnPressed.connect(self.add_student)
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Student name (optional)")
        self.name_input.setMinimumWidth(200)
        self.name_input.returnPressed.connect(self.add_student)
        add_btn = make_button("Add student", True, "plus")
        add_btn.clicked.connect(self.add_student)
        load_btn = make_button("Load known PINs", icon_name="refresh")
        load_btn.clicked.connect(self.load_known_pins)
        import_btn = make_button("Import Excel / CSV", True, "pdf")
        import_btn.clicked.connect(self.import_sheet)
        export_btn = make_button("Export CSV", icon_name="export")
        export_btn.clicked.connect(self.export_csv)
        att_hint = QLabel("Right-click a row to remove")
        att_hint.setObjectName("Muted")
        input_row = QHBoxLayout()
        input_row.setSpacing(8)
        input_row.addWidget(self.pin_input, 1)
        input_row.addWidget(self.name_input, 2)
        input_row.addWidget(add_btn)
        input_row.addWidget(load_btn)
        sheet_box.addLayout(input_row)
        bar.addWidget(att_hint, 0, Qt.AlignVCenter)
        bar.addStretch()
        bar.addWidget(import_btn)
        bar.addWidget(export_btn)
        sheet_box.addLayout(bar)

        self.empty_hint = QLabel(
            "No attendance records for this month yet. Add a student, click 'Load known PINs', or upload an Excel/CSV sheet."
        )
        self.empty_hint.setObjectName("EmptyHint")
        self.empty_hint.setWordWrap(True)
        sheet_box.addWidget(self.empty_hint)

        self.att_table = QTableWidget(0, 7)
        self.att_table.setHorizontalHeaderLabels(
            ["PIN", "Student name", "Present", "Absent", "Working days", "Attended", "Percentage"]
        )
        self.att_table.verticalHeader().hide()
        self.att_table.verticalHeader().setDefaultSectionSize(42)
        self.att_table.horizontalHeader().setMinimumHeight(38)
        self.att_table.setShowGrid(True)
        self.att_table.setAlternatingRowColors(True)
        self.att_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.att_table.setMinimumHeight(280)
        t_hdr = self.att_table.horizontalHeader()
        t_hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        t_hdr.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        for col in range(2, 7):
            t_hdr.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        self.att_table.cellChanged.connect(self._on_cell_changed)
        bind_row_context_menu(
            self.att_table,
            lambda _row: [
                ("Remove student", "trash", self.remove_selected),
            ],
        )
        sheet_box.addWidget(self.att_table, 1)
        root.addWidget(sheet_card, 1)

        self.curriculum.currentIndexChanged.connect(self._load_month)
        self.semester.currentIndexChanged.connect(self._semester_changed)
        self.shift.currentIndexChanged.connect(self._load_month)
        self._semester_changed()

    def _format_month_label(self, ym: str) -> str:
        y_s, m_s = ym.split("-", 1)
        return f"{_MONTH_NAMES[int(m_s) - 1]} {y_s}"

    def _open_month_picker(self) -> None:
        dlg = _MonthPickerDialog(self._year_month, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._year_month = dlg.selected_year_month()
            self.month_btn.setText(self._format_month_label(self._year_month))
            self._semester_changed()

    def _active_shift_for_3rd_year(self, sem: int) -> str:
        y_s, m_s = self._year_month.split("-", 1)
        half = third_year_half_for_date(date(int(y_s), int(m_s), 15))
        if sem == 5:
            return "2nd Shift" if half == "H1" else "1st Shift"
        return "1st Shift" if half == "H1" else "2nd Shift"

    def _semester_changed(self, *_args) -> None:
        sem = int(self.semester.currentData() or 1)
        if sem in (5, 6):
            active_shift = self._active_shift_for_3rd_year(sem)
            self.shift.blockSignals(True)
            self.shift.setCurrentText(active_shift)
            self.shift.setEnabled(False)
            self.shift.blockSignals(False)
            other_shift = "1st Shift" if active_shift == "2nd Shift" else "2nd Shift"
            role = "on-campus 5th Sem" if sem == 5 else "Industrial Training (6th Sem)"
            other_role = "Industrial Training (6th Sem)" if sem == 5 else "on-campus 5th Sem"
            self.shift_note.setText(
                f"Auto-detected for {self._format_month_label(self._year_month)}: "
                f"{active_shift} is active for {role} · {other_shift} is in {other_role} "
                f"(May 15–Nov 14: S1 IT / Nov 15–May 14: S2 IT)."
            )
            self.shift_note.setVisible(True)
        else:
            self.shift.setEnabled(True)
            self.shift_note.setVisible(False)
        self._load_month()

    def _context(self) -> tuple[str, int, str, str] | None:
        curr = str(self.curriculum.currentData() or "")
        sem = self.semester.currentData()
        shift = self.shift.currentText().strip()
        ym = self._year_month
        if not (curr and sem and shift and re.match(r"^\d{4}-(0[1-9]|1[0-2])$", ym)):
            return None
        return curr, int(sem), shift, ym

    def refresh_curriculums(self) -> None:
        _sync_curriculum_combo(self.curriculum)
        self._load_month()

    def _load_month(self, *_args) -> None:
        ctx = self._context()
        if not ctx:
            return
        self._records = self.store.load_monthly(*ctx)
        self._render_table()

    def _render_table(self) -> None:
        self._loading = True
        try:
            self.att_table.setRowCount(0)
            for rec in self._records:
                row = self.att_table.rowCount()
                self.att_table.insertRow(row)

                pin_item = QTableWidgetItem(rec.pin)
                pin_item.setFlags(pin_item.flags() & ~Qt.ItemIsEditable)
                pin_item.setTextAlignment(Qt.AlignCenter)
                f = pin_item.font()
                f.setBold(True)
                pin_item.setFont(f)
                self.att_table.setItem(row, 0, pin_item)

                name_item = QTableWidgetItem(rec.student_name)
                self.att_table.setItem(row, 1, name_item)

                for col, val in (
                    (2, rec.present_days),
                    (3, rec.absent_days),
                    (4, rec.working_days),
                ):
                    item = QTableWidgetItem(format_mark(val) or "0")
                    item.setTextAlignment(Qt.AlignCenter)
                    self.att_table.setItem(row, col, item)

                self._update_row_derived(row, rec)
        finally:
            self._loading = False
        self.empty_hint.setVisible(not self._records)
        self.summary_pill.setText(
            f"{len(self._records)} student(s)  ·  {self._format_month_label(self._year_month)}"
        )

    def _update_row_derived(self, row: int, rec: MonthlyAttendance) -> None:
        attended_txt = (
            f"{format_mark(rec.present_days) or '0'} / {format_mark(rec.working_days) or '0'}"
            if rec.working_days > 0
            else (format_mark(rec.present_days) or "0")
        )
        att_item = QTableWidgetItem(attended_txt)
        att_item.setFlags(att_item.flags() & ~Qt.ItemIsEditable)
        att_item.setTextAlignment(Qt.AlignCenter)
        att_item.setBackground(QColor("#eef0f3"))
        att_item.setForeground(QColor("#2C5686"))
        af = att_item.font()
        af.setBold(True)
        att_item.setFont(af)
        self.att_table.setItem(row, 5, att_item)

        pct = rec.percentage
        pct_item = QTableWidgetItem(f"{pct:.1f}%" if pct is not None else "—")
        pct_item.setFlags(pct_item.flags() & ~Qt.ItemIsEditable)
        pct_item.setTextAlignment(Qt.AlignCenter)
        pf = pct_item.font()
        pf.setBold(True)
        pct_item.setFont(pf)
        if pct is None:
            pct_item.setForeground(QColor("#64748B"))
        elif pct >= 75:
            pct_item.setBackground(QColor("#f2f6fb"))
            pct_item.setForeground(QColor("#475569"))
        elif pct >= 65:
            pct_item.setBackground(QColor("#FFF7ED"))
            pct_item.setForeground(QColor("#9A3412"))
        else:
            pct_item.setBackground(QColor("#FEF2F2"))
            pct_item.setForeground(QColor("#B91C1C"))
        self.att_table.setItem(row, 6, pct_item)

    def _on_cell_changed(self, row: int, col: int) -> None:
        if self._loading or not (0 <= row < len(self._records)) or col not in (1, 2, 3, 4):
            return
        ctx = self._context()
        if not ctx:
            return
        prev = self._records[row]
        item = self.att_table.item(row, col)
        if item is None:
            return
        text = item.text().strip()

        name = prev.student_name
        p_val, a_val, w_val = prev.present_days, prev.absent_days, prev.working_days
        if col == 1:
            name = text
        else:
            try:
                num = float(text) if text else 0.0
                if num < 0:
                    raise ValueError("Value cannot be negative.")
            except ValueError as exc:
                QMessageBox.warning(self, "Invalid attendance value", str(exc))
                self._loading = True
                try:
                    revert = {2: p_val, 3: a_val, 4: w_val}[col]
                    item.setText(format_mark(revert) or "0")
                finally:
                    self._loading = False
                return
            if col == 2:
                p_val = num
            elif col == 3:
                a_val = num
            elif col == 4:
                w_val = num

        updated = MonthlyAttendance(
            pin=prev.pin,
            student_name=name,
            working_days=w_val,
            present_days=p_val,
            absent_days=a_val,
        )
        self._records[row] = updated
        self.store.upsert_monthly(*ctx, updated)
        self._loading = True
        try:
            self._update_row_derived(row, updated)
        finally:
            self._loading = False

    def import_sheet(self) -> None:
        ctx = self._context()
        if not ctx:
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Import attendance Excel or CSV",
            "",
            "Spreadsheets (*.xlsx *.csv);;Excel files (*.xlsx);;CSV files (*.csv)",
        )
        if not path:
            return
        try:
            records = parse_monthly_attendance_file(path)
        except Exception as exc:
            QMessageBox.warning(self, "Import failed", f"Could not read file:\n{exc}")
            return
        if not records:
            QMessageBox.warning(
                self,
                "No attendance found",
                "Expected columns: PIN, Student name (optional), Present, Absent, Working days (or daily 1–31 P/A columns).",
            )
            return
        count = self.store.import_monthly(*ctx, records)
        self._load_month()
        QMessageBox.information(
            self,
            "Import complete",
            f"Imported attendance for {count} student(s) into {self._format_month_label(ctx[3])}.",
        )

    def add_student(self) -> None:
        ctx = self._context()
        if not ctx:
            return
        pin = self.pin_input.text().strip().upper()
        if not pin:
            QMessageBox.warning(self, "Attendance", "Enter a student PIN.")
            return
        name = self.name_input.text().strip() or self.store.lookup_student_name(pin)
        self.store.upsert_monthly(
            *ctx,
            MonthlyAttendance(pin=pin, student_name=name, working_days=0, present_days=0, absent_days=0),
        )
        self.pin_input.clear()
        self.name_input.clear()
        self._load_month()

    def load_known_pins(self) -> None:
        ctx = self._context()
        if not ctx:
            return
        students = self.store.known_students(ctx[0])
        if not students:
            QMessageBox.information(
                self, "Load known PINs", "No existing PINs found in Semester marks or CO Marks yet."
            )
            return
        existing = {r.pin.upper() for r in self._records}
        for pin, name in students:
            if pin.upper() not in existing:
                self.store.upsert_monthly(
                    *ctx,
                    MonthlyAttendance(pin=pin, student_name=name, working_days=0, present_days=0, absent_days=0),
                )
        self._load_month()

    def remove_selected(self) -> None:
        row = self.att_table.currentRow()
        ctx = self._context()
        if not ctx or not (0 <= row < len(self._records)):
            return
        pin = self._records[row].pin
        self.store.remove_monthly(*ctx, pin)
        self._load_month()

    def export_csv(self) -> None:
        ctx = self._context()
        if not ctx or not self._records:
            QMessageBox.information(self, "Export CSV", "Add at least one student before exporting.")
            return
        curr, sem, shift, ym = ctx
        default_name = f"attendance_{curr}_sem{sem}_{shift.replace(' ', '_')}_{ym}.csv"
        path, _ = QFileDialog.getSaveFileName(
            self, "Export attendance as CSV", default_name, "CSV files (*.csv)"
        )
        if not path:
            return
        header = ["PIN", "Student name", "Present", "Absent", "Working days", "Attended", "Percentage"]
        with open(path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(header)
            for rec in self._records:
                pct = rec.percentage
                writer.writerow([
                    rec.pin,
                    rec.student_name,
                    format_mark(rec.present_days) or "0",
                    format_mark(rec.absent_days) or "0",
                    format_mark(rec.working_days) or "0",
                    f"{format_mark(rec.present_days) or '0'} / {format_mark(rec.working_days) or '0'}",
                    f"{pct:.1f}%" if pct is not None else "",
                ])
        QMessageBox.information(self, "Export CSV", f"Saved attendance to:\n{path}")

class PlaceholderPage(QWidget):
    _DESCRIPTIONS = {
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
        sidebar.setFixedWidth(216)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(12, 16, 12, 14)
        side.setSpacing(5)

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
            ("ACADEMIC TOOLS", ["curriculum", "timetable", "question_paper", "co_entry"]),
            ("STUDENT RECORDS", ["semester_marks", "attendance", "admission"]),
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
                button.setMinimumHeight(41)
                button.setCheckable(True)
                button.setFocusPolicy(Qt.NoFocus)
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
        top_layout.setContentsMargins(22, 10, 22, 10)
        top_layout.setSpacing(12)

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
        from admissions.page import AdmissionsPage
        from curriculum.page import CurriculumPage

        page_map = {
            "dashboard": self.dashboard if hasattr(self, "dashboard") else DashboardPage(self.service),
            "curriculum": CurriculumPage(),
            "timetable": TimetablePage(self.service),
            "question_paper": QuestionPaperPage(),
            "co_entry": COMarksEntryPage(),
            "admission": AdmissionsPage(),
            "semester_marks": SemesterMarksPage(),
            "attendance": AttendancePage(),
        }
        self.pages = {key: page_map[key] for key, _, _ in MODULES}
        self.dashboard = self.pages["dashboard"]
        self.dashboard.navigate.connect(self.navigate)
        self.pages["curriculum"].data_changed.connect(self.refresh_curriculum_data)

        for key, page in self.pages.items():
            page.setObjectName("PageSurface")
            page.setAutoFillBackground(True)
            page.setAttribute(Qt.WA_StyledBackground, True)
            scroll = QScrollArea()
            scroll.setObjectName("PageScrollArea")
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.NoFrame)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            scroll.setWidget(page)
            self.stack.addWidget(scroll)

    def refresh_curriculum_data(self) -> None:
        """Keep curriculum, subject, and exam dropdowns synced across every module."""
        self.pages["timetable"].refresh_curriculums()
        self.pages["question_paper"].refresh_curriculums()
        self.pages["co_entry"].refresh_curriculums()
        self.pages["semester_marks"].refresh()
        self.pages["attendance"].refresh_curriculums()
        self.dashboard.refresh_summary()

    def navigate(self, key: str):
        if key not in self.pages:
            return
        index = next(i for i, (route, _, _) in enumerate(MODULES) if route == key)
        self.stack.setCurrentIndex(index)
        if key == "dashboard":
            self.dashboard.refresh_summary()
        elif key == "curriculum":
            self.pages["curriculum"].refresh()
        elif key == "timetable":
            self.pages["timetable"].refresh_curriculums()
        elif key == "question_paper":
            self.pages["question_paper"].refresh_curriculums()
        elif key == "co_entry":
            self.pages["co_entry"].refresh_curriculums()
            self.pages["co_entry"].refresh_recorded_list()
        elif key == "semester_marks":
            self.pages["semester_marks"].refresh()
        elif key == "attendance":
            self.pages["attendance"].refresh_curriculums()
        elif key == "admission":
            self.pages[key].refresh()
        for item, btn in self.nav_buttons.items():
            selected = item == key
            btn.setChecked(selected)
            btn.setIcon(
                make_icon(
                    self.nav_icon_names[item],
                    "#FFFFFF" if selected else "#94A3B8",
                )
            )
        labels = {route: label for route, label, _ in MODULES}
        self.clock_label.setText("DCME  /  C-23")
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
        dot = "#34D399" if ok else "#F87171"
        label = "SQLite connected" if ok else "SQLite unavailable"
        detail = db_name if ok else message
        self.db_status.setTextFormat(Qt.RichText)
        self.db_status.setText(
            f'<span style="color:{dot}; font-size:9pt;">●</span>&nbsp;&nbsp;'
            f'<span style="color:#E2E8F0; font-weight:600;">{html.escape(label)}</span>'
            f'<br><span style="color:#94A3B8; font-size:7.5pt;">&nbsp;&nbsp;&nbsp;&nbsp;{html.escape(detail)}</span>'
        )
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
    font_family = _pick_ui_font()
    app.setFont(QFont(font_family, 10))
    app.setStyleSheet(f"""
        * {{ font-family: "{font_family}"; }}
        QWidget {{ color: #1E293B; font-size: 10pt; }}
        QMainWindow, #AppShell, #MainArea, #PageScrollArea {{
            background: #E8ECF2;
        }}
        QScrollArea > QWidget > QWidget, #PageSurface {{
            background: #E8ECF2;
        }}
        QScrollArea {{ border: 0; background: #E8ECF2; }}
        QScrollArea::viewport {{ background: #E8ECF2; border: 0; }}

        #Sidebar {{
            background: #1C2431;
            border-right: 1px solid #2A3446;
        }}
        #BrandMark {{
            color: #F1F5F9;
            background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #4A6A94, stop:1 #334969);
            border: 1px solid #5A7BA8;
            border-radius: 9px;
            font-size: 12.5pt; font-weight: 700;
            min-width: 34px; max-width: 34px; min-height: 34px; max-height: 34px;
        }}
        #BrandName {{ color: #F1F5F9; font-size: 11.2pt; font-weight: 700; letter-spacing: 1.2px; }}
        #BrandCaption {{ color: #8B9BB2; font-size: 7pt; font-weight: 600; letter-spacing: 0.8px; }}
        #NavGroupLabel {{
            color: #64748B; font-size: 7.4pt; font-weight: 700;
            letter-spacing: 1px; padding: 10px 8px 3px;
        }}
        QPushButton#NavButton {{
            color: #CBD5E1; background: transparent;
            border: 1px solid transparent;
            border-left: 3px solid transparent;
            border-radius: 7px; text-align: left; padding: 7px 10px;
            font-size: 9.8pt; font-weight: 500;
        }}
        QPushButton#NavButton:hover {{
            color: #FFFFFF; background: #263144;
        }}
        QPushButton#NavButton:checked {{
            color: #FFFFFF; background: #2F3E55;
            border: 1px solid #3E506C;
            border-left: 3px solid #7BA3D6;
            font-weight: 600;
        }}
        #SidebarRule {{ background: #2A3446; }}

        #Topbar {{
            background: #EEF1F5;
            border-bottom: 1px solid #D3DAE4;
        }}
        #Breadcrumb {{
            color: #0F172A; font-size: 9.6pt; font-weight: 700; letter-spacing: 0.7px;
        }}
        #TopbarContext {{ color: #526071; font-size: 8.8pt; }}
        #TopbarHint {{
            color: #334969; background: #E3E8F0; border: 1px solid #CFD6E0;
            border-radius: 11px; padding: 4px 10px; font-size: 8.6pt; font-weight: 600;
        }}
        #DbStatus {{
            color: #CBD5E1; background: #242E3F; border: 1px solid #334155;
            border-radius: 8px; padding: 8px 10px; font-size: 8.6pt; font-weight: 500;
        }}
        #DbStatus[connected="true"] {{
            background: #202C3D; border-color: #2E4158;
        }}

        #PageTitle {{ color: #0F172A; font-size: 17pt; font-weight: 700; letter-spacing: -0.2px; }}
        #PageSubtitle, #Muted {{ color: #526071; font-size: 9.4pt; }}
        #SectionTitle {{ color: #1E293B; font-size: 11.6pt; font-weight: 700; }}

        QFrame#DashboardHero {{
            background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                stop:0 #1C2431, stop:0.55 #28384E, stop:1 #334969);
            border: 1px solid #3B5273;
            border-radius: 14px;
        }}
        #DashboardEyebrow {{
            color: #93B4DC; font-size: 6.8pt; font-weight: 700; letter-spacing: 1.2px;
        }}
        #DashboardTitle {{
            color: #F8FAFC; font-size: 17.5pt; font-weight: 700; letter-spacing: -0.3px;
        }}
        #DashboardSubtitle {{ color: #CBD5E1; font-size: 8.8pt; }}
        QPushButton#HeroPrimaryButton {{
            color: #1E293B; background: #EEF2F7; border: 1px solid #E2E8F0;
            border-radius: 8px; padding: 7px 14px; font-weight: 600; min-height: 18px;
        }}
        QPushButton#HeroPrimaryButton:hover {{
            color: #0F172A; background: #FFFFFF; border-color: #DBEAFE;
        }}
        QPushButton#HeroSecondaryButton {{
            color: #E2E8F0; background: rgba(255, 255, 255, 18); border: 1px solid rgba(255, 255, 255, 65);
            border-radius: 8px; padding: 7px 14px; font-weight: 600; min-height: 18px;
        }}
        QPushButton#HeroSecondaryButton:hover {{
            color: #FFFFFF; background: rgba(255, 255, 255, 34); border-color: rgba(255, 255, 255, 110);
        }}

        QFrame#Card, QFrame#ModuleCard {{
            background: #F1F4F8; border: 1px solid #D3DAE4; border-radius: 12px;
        }}
        QFrame#ModuleCard:hover {{
            border-color: #94A3B8; background: #F4F6FA;
        }}
        #CardTitle, #ModuleTitle {{ color: #0F172A; font-size: 11.2pt; font-weight: 700; }}
        #IconBadge {{
            background: #E4EAF2; border: 1px solid #CFD8E5; border-radius: 9px;
            min-width: 34px; max-width: 34px; min-height: 34px; max-height: 34px;
        }}
        #MetricLine {{
            color: #3E4C5E; background: #E8EDF4; border: 1px solid #D5DCE6;
            border-radius: 7px; padding: 6px 9px; font-size: 8.8pt; font-weight: 500;
        }}
        #StatusPill {{
            color: #2C5282; background: #E2EAF4; border: 1px solid #C5D4E8;
            border-radius: 9px; padding: 3px 8px; font-size: 7.6pt; font-weight: 700;
            letter-spacing: 0.4px;
        }}
        #PlannedPill {{
            color: #92400E; background: #F7ECCD; border: 1px solid #EBD494;
            border-radius: 9px; padding: 3px 8px; font-size: 7.6pt; font-weight: 700;
            letter-spacing: 0.4px;
        }}

        QPushButton#CardActionButton {{
            color: #334969; background: #E8EDF3; border: 1px solid #C3CCD9;
            border-radius: 8px; padding: 6px 12px; font-weight: 600; min-height: 18px;
        }}
        QPushButton#CardActionButton:hover {{
            color: #FFFFFF; background: #334969; border-color: #334969;
        }}
        QPushButton#CardActionButton:pressed {{
            color: #FFFFFF; background: #263854; border-color: #263854;
        }}

        #DialogPanel {{ background: #EBEEF3; border: 1px solid #D3DAE4; border-radius: 9px; }}
        #DialogSection {{ color: #1E293B; background: #E1E6EE; border: 1px solid #CFD6E0; border-radius: 6px; padding: 5px 8px; font-weight: 600; font-size: 9.6pt; }}
        #CoPillWarn {{ color: #92400E; background: #F9ECC7; border: 1px solid #E6C97B; border-radius: 9px; padding: 3px 8px; font-size: 8pt; font-weight: 700; }}
        #WarnBanner {{ color: #8A4A0B; background: #F8F0D8; border: 1px solid #E5CF95; border-radius: 8px; padding: 8px 12px; font-size: 9.4pt; font-weight: 500; }}
        #InfoBanner {{ color: #244775; background: #E1EBF7; border: 1px solid #BBD0EB; border-radius: 8px; padding: 8px 12px; font-size: 9.4pt; font-weight: 500; }}
        #EmptyHint {{ color: #526071; background: #E9EDF3; border: 1px dashed #BFC8D6; border-radius: 8px; padding: 9px 12px; font-size: 9.4pt; }}
        #FieldLabel {{ color: #3E4C5E; font-size: 9pt; font-weight: 600; }}

        QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit, QPlainTextEdit {{
            color: #1E293B; background: #F5F7FA; border: 1px solid #C5CDD9;
            border-radius: 7px; padding: 5px 8px; min-height: 22px; font-size: 9.6pt;
            selection-background-color: #CBDDF5; selection-color: #1E3A5F;
        }}
        QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover, QDateEdit:hover, QPlainTextEdit:hover {{
            border-color: #8C9AB0; background: #F8FAFC;
        }}
        QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QDateEdit:focus, QPlainTextEdit:focus {{
            border: 1.5px solid #334969; background: #F8FAFC;
        }}
        QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QDateEdit:disabled, QPlainTextEdit:disabled {{
            color: #8B97A8; background: #E5E9F0; border-color: #D2D9E3;
        }}
        QComboBox::drop-down {{
            width: 24px; background: #E8ECF2; border-left: 1px solid #D3DAE4;
            border-top-right-radius: 6px; border-bottom-right-radius: 6px;
        }}
        QComboBox::down-arrow {{ image: none; width: 0; height: 0; }}
        QComboBox QAbstractItemView {{
            color: #1E293B; background: #F4F6F9; border: 1px solid #BFC8D6;
            selection-background-color: #DFE7F2; selection-color: #1E3A5F;
            padding: 3px; outline: 0; font-size: 9.6pt;
        }}
        QSpinBox, QDoubleSpinBox {{ padding-right: 28px; }}
        QSpinBox::up-button, QDoubleSpinBox::up-button {{
            width: 24px; background: #E8ECF2; border-left: 1px solid #D3DAE4;
            border-bottom: 1px solid #D3DAE4; border-top-right-radius: 6px;
        }}
        QSpinBox::down-button, QDoubleSpinBox::down-button {{
            width: 24px; background: #E8ECF2; border-left: 1px solid #D3DAE4;
            border-top: 1px solid #D3DAE4; border-bottom-right-radius: 6px;
        }}
        QSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover {{
            background: #DCE3ED;
        }}

        QPushButton, QPushButton#ActionButton {{
            color: #2B394B; background: #F3F5F8; border: 1px solid #C3CCD9;
            border-radius: 7px; padding: 6px 12px; font-weight: 600; font-size: 9.6pt; min-height: 20px;
        }}
        QPushButton:hover, QPushButton#ActionButton:hover {{
            color: #0F172A; background: #E5EAF1; border-color: #94A3B8;
        }}
        QPushButton:pressed, QPushButton#ActionButton:pressed {{
            background: #D8DFE9; border-color: #8896AA;
        }}
        QPushButton:focus, QPushButton#ActionButton:focus {{
            border: 1.5px solid #4A6A94;
        }}
        QPushButton[primary="true"], QPushButton#ActionButton[primary="true"] {{
            color: #F8FAFC; background: #334969; border: 1px solid #334969; font-weight: 600;
        }}
        QPushButton[primary="true"]:hover, QPushButton#ActionButton[primary="true"]:hover {{
            color: #FFFFFF; background: #263854; border-color: #263854;
        }}
        QPushButton[primary="true"]:pressed, QPushButton#ActionButton[primary="true"]:pressed {{
            color: #FFFFFF; background: #1C2A40; border-color: #1C2A40;
        }}
        QPushButton[primary="true"]:disabled, QPushButton#ActionButton[primary="true"]:disabled {{
            color: #CBD5E1; background: #8A99AD; border-color: #8A99AD;
        }}
        QPushButton:disabled, QPushButton#ActionButton:disabled {{
            color: #8B97A8; background: #E8ECF2; border-color: #D2D9E3;
        }}
        QToolButton {{
            color: #2B394B; background: #F3F5F8; border: 1px solid #C3CCD9;
            border-radius: 6px; padding: 4px;
        }}
        QToolButton:hover {{ color: #0F172A; background: #E5EAF1; border-color: #94A3B8; }}

        QTabWidget::pane {{ background: transparent; border: 0; margin-top: 6px; }}
        QTabBar {{
            background: #DFE4EC; border: 1px solid #CBD2DC;
            border-radius: 9px; padding: 3px;
        }}
        QTabBar::tab {{
            color: #3E4C5E; background: transparent; padding: 7px 14px;
            margin: 0 2px; border: 1px solid transparent; border-radius: 7px;
            font-size: 9.6pt; font-weight: 600; min-width: 96px;
        }}
        QTabBar::tab:hover {{ color: #0F172A; background: #EEF1F6; border-color: #D0D7E2; }}
        QTabBar::tab:selected {{
            color: #F8FAFC; background: #334969; border: 1px solid #263854; font-weight: 600;
        }}
        QTabBar#AdmissionsTabs {{
            background: #DFE4EC; border: 1px solid #CBD2DC;
            border-radius: 9px; padding: 3px;
        }}
        QTabBar#AdmissionsTabs::tab {{
            min-width: 0px; padding: 6px 10px; margin: 0 2px;
            font-size: 9.2pt; font-weight: 600; border-radius: 6px;
        }}
        QTabBar::scroller {{ width: 26px; }}
        QTabBar QToolButton {{
            background: #F1F4F8; border: 1px solid #C3CCD9; border-radius: 5px; padding: 2px;
        }}

        QTableWidget, QTableWidget#AddedTopics, QTableWidget#MarksTable {{
            color: #1E293B; background: #F5F7FA; alternate-background-color: #ECEFF4;
            border: 1px solid #CED5DF; border-radius: 8px; gridline-color: #DFE5EE;
            selection-background-color: #D5E1F0; selection-color: #0F172A; outline: 0;
            font-size: 9.6pt;
        }}
        QTableWidget::item {{
            min-height: 32px; padding: 5px 8px; border-bottom: 1px solid #E3E8F0;
        }}
        QTableWidget::item:hover {{ background: #E5EAF2; }}
        QHeaderView {{ background: #E2E7EE; border: 0; }}
        QHeaderView::section {{
            color: #334155; background: #E2E7EE; border: 0;
            border-right: 1px solid #D1D8E2; border-bottom: 1px solid #BFC8D6;
            padding: 7px 8px; font-size: 9pt; font-weight: 700;
        }}
        QTableCornerButton::section {{
            background: #E2E7EE; border: 0;
            border-right: 1px solid #D1D8E2; border-bottom: 1px solid #BFC8D6;
        }}
        QTextBrowser#PaperPreview {{
            color: #1E293B; background: #EDEFF3; border: 1px solid #CFD6E0;
            border-radius: 9px; padding: 4px;
        }}

        QScrollBar:vertical {{ background: transparent; width: 7px; margin: 2px; border-radius: 3px; }}
        QScrollBar::handle:vertical {{ background: #B8C2D0; min-height: 28px; border-radius: 3px; }}
        QScrollBar::handle:vertical:hover {{ background: #8B98AB; }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
        QScrollBar:horizontal {{ background: transparent; height: 7px; margin: 2px; border-radius: 3px; }}
        QScrollBar::handle:horizontal {{ background: #B8C2D0; min-width: 28px; border-radius: 3px; }}
        QScrollBar::handle:horizontal:hover {{ background: #8B98AB; }}
        QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}

        QCheckBox {{ color: #2B394B; spacing: 7px; font-weight: 500; font-size: 9.5pt; }}
        QCheckBox::indicator {{ width: 15px; height: 15px; }}
        QCheckBox::indicator:unchecked {{ background: #F5F7FA; border: 1.5px solid #8A98AC; border-radius: 4px; }}
        QCheckBox::indicator:unchecked:hover {{ border-color: #334969; }}
        QCheckBox::indicator:checked {{ background: #334969; border: 1.5px solid #334969; border-radius: 4px; }}

        QProgressBar {{ color: #3E4C5E; background: #D7DEE8; border: 0; border-radius: 5px; text-align: center; min-height: 9px; }}
        QProgressBar::chunk {{ background: #334969; border-radius: 5px; }}
        QStatusBar {{ color: #526071; background: #EEF1F5; border-top: 1px solid #D3DAE4; font-size: 8.8pt; }}
        QToolTip {{ color: #F1F5F9; background: #1E293B; border: 1px solid #334155; padding: 5px 9px; border-radius: 6px; font-size: 9pt; }}
        QMenu {{
            background: #F1F4F8; border: 1px solid #BFC8D6; border-radius: 9px;
            padding: 4px; font-size: 9.6pt;
        }}
        QMenu::item {{
            color: #1E293B; padding: 6px 18px 6px 9px; border-radius: 6px; font-weight: 500;
        }}
        QMenu::item:selected {{
            background: #DFE7F2; color: #0F172A;
        }}
        QMenu::separator {{
            height: 1px; background: #D3DAE4; margin: 3px 5px;
        }}
        QDialog, QMessageBox {{ color: #1E293B; background: #EEF1F5; }}
        QDialog QLabel, QMessageBox QLabel {{ color: #1E293B; }}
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
