"""PySide6 desktop interface for the College Management System."""

from __future__ import annotations

import logging
import sys
import threading
from datetime import time
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Qt, Signal
from PySide6.QtGui import QAction, QFont, QColor
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFormLayout, QFrame,
    QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox,
    QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QStackedWidget,
    QTabWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
    QHeaderView, QSizePolicy, QAbstractItemView, QProgressBar,
    QGraphicsDropShadowEffect,
)

from cms_timetable.models import ScheduledSession
from cms_timetable.service import TimetableService
from cms_timetable.storage import SQLiteTimetableStore
from db import check_connection, get_connection, get_db_path, load_env
from question_paper import produce_paper

log = logging.getLogger(__name__)

BG = "#F4F7FB"
SURFACE = "#FFFFFF"
INK = "#17243A"
MUTED = "#718096"
LINE = "#E5EAF2"
NAV = "#111D32"
NAV_MUTED = "#A9B7CC"
BLUE = "#4263EB"
BLUE_DARK = "#3152D8"
GREEN = "#159A72"
RED = "#D94B59"

MODULES = [
    ("dashboard", "Overview", "⌂"),
    ("timetable", "Timetable", "▦"),
    ("question_paper", "Exam papers", "▤"),
    ("co_entry", "CO's entry", "◎"),
    ("admission", "Admissions", "＋"),
    ("semester_marks", "Semester marks", "▥"),
    ("attendance", "Attendance", "◷"),
]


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
    shadow = QGraphicsDropShadowEffect(panel)
    shadow.setBlurRadius(24)
    shadow.setOffset(0, 5)
    shadow.setColor(QColor(20, 35, 60, 32))
    panel.setGraphicsEffect(shadow)
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(22, 20, 22, 20)
    layout.setSpacing(12)
    if title:
        heading = QLabel(title)
        heading.setObjectName("CardTitle")
        layout.addWidget(heading)
    return panel, layout


def heading(title: str, subtitle: str) -> QWidget:
    w = QWidget()
    box = QVBoxLayout(w)
    box.setContentsMargins(0, 0, 0, 8)
    box.setSpacing(5)
    h = QLabel(title)
    h.setObjectName("PageTitle")
    s = QLabel(subtitle)
    s.setObjectName("PageSubtitle")
    s.setWordWrap(True)
    box.addWidget(h)
    box.addWidget(s)
    return w


def make_button(label: str, primary: bool = False) -> QPushButton:
    b = QPushButton(label)
    b.setObjectName("ActionButton")
    b.setAccessibleName(label)
    b.setToolTip(label)
    b.setCursor(Qt.PointingHandCursor)
    b.setProperty("primary", primary)
    b.setMinimumHeight(42)
    b.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
    return b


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

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(34, 30, 34, 36)
        root.setSpacing(22)

        intro = QVBoxLayout()
        eyebrow = QLabel("CAMPUS CONTROL CENTER")
        eyebrow.setObjectName("Eyebrow")
        title = QLabel("Good to see you.")
        title.setObjectName("PageTitle")
        subtitle = QLabel("Your academic operations, organised in one place.")
        subtitle.setObjectName("PageSubtitle")
        intro.addWidget(eyebrow)
        intro.addWidget(title)
        intro.addWidget(subtitle)
        root.addLayout(intro)

        hero = QFrame(self)
        hero.setObjectName("WelcomePanel")
        hero_box = QHBoxLayout(hero)
        hero_box.setContentsMargins(28, 25, 28, 25)
        copy = QVBoxLayout()
        overline = QLabel("THE CAMPUS WORKSPACE")
        overline.setObjectName("HeroEyebrow")
        hero_title = QLabel("Less admin. More teaching.")
        hero_title.setObjectName("WelcomeTitle")
        hero_title.setWordWrap(True)
        hero_desc = QLabel("Plan schedules, prepare examination papers and manage daily academic workflows from one focused workspace.")
        hero_desc.setObjectName("WelcomeCopy")
        hero_desc.setWordWrap(True)
        copy.addWidget(overline)
        copy.addWidget(hero_title)
        copy.addWidget(hero_desc)
        hero_box.addLayout(copy, 1)
        hero_mark = QLabel("CMS")
        hero_mark.setObjectName("HeroMark")
        hero_mark.setAlignment(Qt.AlignCenter)
        hero_box.addWidget(hero_mark)
        root.addWidget(hero)

        stats = QGridLayout()
        stats.setHorizontalSpacing(14)
        stats.setVerticalSpacing(14)
        for i, (label, value, hint) in enumerate((
            ("AVAILABLE MODULES", "02", "Ready to use"),
            ("SCHEDULING", "LIVE", "Timetable studio"),
            ("EXAM PAPERS", "LIVE", "Question paper builder"),
        )):
            panel, box = card(self)
            box.setSpacing(8)
            top = QLabel(label)
            top.setObjectName("Eyebrow")
            val = QLabel(value)
            val.setObjectName("StatValue")
            sub = QLabel(hint)
            sub.setObjectName("Muted")
            box.addWidget(top)
            box.addWidget(val)
            box.addWidget(sub)
            stats.addWidget(panel, 0, i)
        root.addLayout(stats)

        section_row = QHBoxLayout()
        section_title = QLabel("Your workspaces")
        section_title.setObjectName("SectionTitle")
        section_hint = QLabel("CHOOSE A MODULE")
        section_hint.setObjectName("SectionHint")
        section_row.addWidget(section_title)
        section_row.addStretch()
        section_row.addWidget(section_hint)
        root.addLayout(section_row)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(14)
        modules = [
            ("01", "Timetable studio", "Build conflict-aware weekly schedules, manage subjects and faculty, and export the final timetable.", "timetable", "SCHEDULING"),
            ("02", "Exam paper builder", "Create 40-mark papers from topics or lesson PDFs, with optional local Ollama generation.", "question_paper", "ASSESSMENTS"),
            ("03", "Course outcomes", "Manage course outcome records and academic mapping.", "co_entry", "ACADEMICS"),
            ("04", "Admissions", "Keep student intake and admission records organised.", "admission", "STUDENT SERVICES"),
            ("05", "Semester marks", "Enter and review semester assessment marks.", "semester_marks", "ASSESSMENTS"),
            ("06", "Attendance", "Track class attendance and review student records.", "attendance", "STUDENT SERVICES"),
        ]
        for i, (number, name, desc, key, category) in enumerate(modules):
            panel, box = card(self)
            panel.setMinimumHeight(190)
            box.setSpacing(10)
            top = QHBoxLayout()
            num = QLabel(number)
            num.setObjectName("CardNumber")
            tag = QLabel(category)
            tag.setObjectName("Tag")
            top.addWidget(num)
            top.addStretch()
            top.addWidget(tag)
            box.addLayout(top)
            name_lbl = QLabel(name)
            name_lbl.setObjectName("ModuleTitle")
            desc_lbl = QLabel(desc)
            desc_lbl.setObjectName("Muted")
            desc_lbl.setWordWrap(True)
            box.addWidget(name_lbl)
            box.addWidget(desc_lbl, 1)
            bottom = QHBoxLayout()
            available = key in ("timetable", "question_paper")
            state = QLabel("AVAILABLE" if available else "IN DEVELOPMENT")
            state.setObjectName("Status" if available else "PlannedStatus")
            bottom.addWidget(state)
            bottom.addStretch()
            box.addLayout(bottom)
            open_btn = make_button("Open workspace  →" if available else "Not available", available)
            open_btn.setEnabled(available)
            if available:
                open_btn.clicked.connect(lambda checked=False, k=key: self.navigate.emit(k))
            box.addWidget(open_btn)
            grid.addWidget(panel, i // 3, i % 3)
        root.addLayout(grid)
        root.addStretch()


class TimetablePage(QWidget):
    status = Signal(str)

    def __init__(self, service: TimetableService, parent=None):
        super().__init__(parent)
        self.service = service
        self.current_sessions = service.load_current_timetable()
        self.pool = QThreadPool.globalInstance()
        self._active_worker = None
        root = QVBoxLayout(self)
        root.setContentsMargins(34, 28, 34, 32)
        root.setSpacing(18)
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
        self.tabs.addTab(self.subject_tab, "Subjects")
        self.tabs.addTab(self.staff_tab, "Faculty")
        self.tabs.addTab(self.setup_tab, "Class & timings")
        self.tabs.addTab(self.schedule_tab, "Schedule")
        self._build_subjects()
        self._build_staff()
        self._build_setup()
        self._build_schedule()
        self.refresh()

    def _table(self, headers):
        t = QTableWidget(0, len(headers))
        t.setHorizontalHeaderLabels(headers)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        t.verticalHeader().hide()
        t.setAlternatingRowColors(True)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setMinimumHeight(250)
        return t

    def _build_subjects(self):
        root = QVBoxLayout(self.subject_tab)
        root.setContentsMargins(8, 16, 8, 8)
        form_card, form = card(self, "Add or update a subject")
        row = QGridLayout()
        self.subject_code = QLineEdit()
        self.subject_name = QLineEdit()
        self.subject_periods = QSpinBox()
        self.subject_periods.setRange(1, 40)
        self.subject_length = QSpinBox()
        self.subject_length.setRange(1, 6)
        self.subject_room = QComboBox()
        self.subject_room.addItems(["lecture", "lab"])
        for i, (label, widget) in enumerate((
            ("Code", self.subject_code), ("Subject name", self.subject_name),
            ("Periods / week", self.subject_periods), ("Block length", self.subject_length),
            ("Room type", self.subject_room),
        )):
            cell = QVBoxLayout()
            lbl = QLabel(label)
            lbl.setObjectName("FieldLabel")
            cell.addWidget(lbl)
            cell.addWidget(widget)
            row.addLayout(cell, 0, i)
        form.addLayout(row)
        actions = QHBoxLayout()
        add = make_button("Save subject", True)
        add.clicked.connect(self.add_subject)
        delete = make_button("Delete selected")
        delete.clicked.connect(self.delete_subject)
        actions.addWidget(add)
        actions.addWidget(delete)
        actions.addStretch()
        form.addLayout(actions)
        root.addWidget(form_card)
        self.subject_table = self._table(["Code", "Subject", "Weekly periods", "Block", "Room"])
        root.addWidget(self.subject_table, 1)

    def _build_staff(self):
        root = QVBoxLayout(self.staff_tab)
        root.setContentsMargins(8, 16, 8, 8)
        p, form = card(self, "Add or update faculty")
        row = QGridLayout()
        self.staff_id = QLineEdit()
        self.staff_name = QLineEdit()
        self.staff_email = QLineEdit()
        self.staff_max = QSpinBox()
        self.staff_max.setRange(1, 12)
        self.staff_max.setValue(6)
        for i, (label, widget) in enumerate((
            ("Staff ID", self.staff_id), ("Full name", self.staff_name),
            ("Email", self.staff_email), ("Max periods / day", self.staff_max),
        )):
            cell = QVBoxLayout()
            lbl = QLabel(label)
            lbl.setObjectName("FieldLabel")
            cell.addWidget(lbl)
            cell.addWidget(widget)
            row.addLayout(cell, 0, i)
        form.addLayout(row)
        actions = QHBoxLayout()
        save = make_button("Save faculty", True)
        save.clicked.connect(self.add_staff)
        remove = make_button("Delete selected")
        remove.clicked.connect(self.delete_staff)
        actions.addWidget(save)
        actions.addWidget(remove)
        actions.addStretch()
        form.addLayout(actions)
        root.addWidget(p)
        self.staff_table = self._table(["Staff ID", "Name", "Email", "Max periods/day", "Subjects"])
        root.addWidget(self.staff_table, 1)

    def _build_setup(self):
        root = QVBoxLayout(self.setup_tab)
        root.setContentsMargins(8, 16, 8, 8)
        p, form = card(self, "Class details")
        grid = QGridLayout()
        self.program = QLineEdit("DIPLOMA • CME")
        self.semester = QLineEdit("5th Semester")
        self.class_name = QLineEdit("CME - 5th Sem")
        self.academic_year = QLineEdit("")
        self.days = QLineEdit("Monday, Tuesday, Wednesday, Thursday, Friday")
        self.periods = QSpinBox()
        self.periods.setRange(1, 12)
        self.periods.setValue(7)
        self.break_after = QSpinBox()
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
            lbl = QLabel(label)
            lbl.setObjectName("FieldLabel")
            cell.addWidget(lbl)
            cell.addWidget(widget)
            grid.addLayout(cell, i // 2, i % 2)
        form.addLayout(grid)
        actions = QHBoxLayout()
        save = make_button("Apply class setup", True)
        save.clicked.connect(self.apply_setup)
        sample = make_button("Restore sample data")
        sample.clicked.connect(self.restore_sample)
        clear = make_button("Clear setup")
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
        root.setContentsMargins(8, 16, 8, 8)
        p, box = card(self, "Generate timetable")
        intro = QLabel("The scheduler checks subject requirements, faculty availability and timetable constraints.")
        intro.setObjectName("Muted")
        intro.setWordWrap(True)
        box.addWidget(intro)
        actions = QHBoxLayout()
        self.generate_btn = make_button("Generate schedule", True)
        self.generate_btn.clicked.connect(self.generate)
        self.export_btn = make_button("Export HTML")
        self.export_btn.clicked.connect(self.export_html)
        actions.addWidget(self.generate_btn)
        actions.addWidget(self.export_btn)
        actions.addStretch()
        box.addLayout(actions)
        root.addWidget(p)
        self.schedule_summary = QLabel("No generated timetable yet.")
        self.schedule_summary.setObjectName("SectionTitle")
        root.addWidget(self.schedule_summary)
        self.schedule_table = self._table(["Day", "Period", "Time", "Subject", "Faculty", "Class"])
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
        self.pool = QThreadPool.globalInstance()
        self._active_worker = None
        root = QVBoxLayout(self)
        root.setContentsMargins(34, 28, 34, 32)
        root.setSpacing(18)
        root.addWidget(heading("Exam paper generator", "Build a structured 40-mark mid-term paper from topics or lesson PDFs."))
        body = QHBoxLayout()
        body.setSpacing(18)
        root.addLayout(body, 1)

        form_card, form = card(self, "Paper settings")
        form_card.setMinimumWidth(360)
        form_card.setMaximumWidth(500)
        self.subject = QLineEdit()
        self.course = QLineEdit()
        self.duration = QLineEdit("2 Hours")
        self.difficulty = QComboBox()
        self.difficulty.addItems(["Easy", "Medium", "Hard"])
        self.topics = QPlainTextEdit()
        self.topics.setPlaceholderText("Enter one topic per line, or separate topics with commas…")
        self.topics.setMinimumHeight(115)
        self.pdf_label = QLabel("No lesson PDFs selected")
        self.pdf_label.setObjectName("Muted")
        pick = make_button("Choose lesson PDFs")
        pick.clicked.connect(self.choose_pdfs)
        self.programming = QCheckBox("Include programming questions")
        self.language = QLineEdit("Python")
        self.language.setPlaceholderText("e.g. Python, Java or C")
        self.ollama = QCheckBox("Generate with local Ollama AI")
        self.ollama_url = QLineEdit("http://localhost:11434")
        self.ollama_model = QLineEdit("llama3.2")
        for label, widget in (
            ("Subject", self.subject), ("Course / class", self.course),
            ("Duration", self.duration), ("Difficulty", self.difficulty),
            ("Topics", self.topics),
        ):
            lab = QLabel(label)
            lab.setObjectName("FieldLabel")
            form.addWidget(lab)
            form.addWidget(widget)
        form.addWidget(pick)
        form.addWidget(self.pdf_label)
        form.addSpacing(4)
        form.addWidget(self.programming)
        language_label = QLabel("Programming language")
        language_label.setObjectName("FieldLabel")
        form.addWidget(language_label)
        form.addWidget(self.language)
        form.addSpacing(4)
        form.addWidget(self.ollama)
        for label, widget in (("Ollama URL", self.ollama_url), ("Model", self.ollama_model)):
            lab = QLabel(label)
            lab.setObjectName("FieldLabel")
            form.addWidget(lab)
            form.addWidget(widget)
        self.generate_btn = make_button("Generate question paper", True)
        self.generate_btn.clicked.connect(self.generate)
        form.addWidget(self.generate_btn)
        form.addStretch()
        body.addWidget(form_card)

        preview_card, preview = card(self, "Paper preview")
        self.preview = QPlainTextEdit()
        self.preview.setPlaceholderText("Your generated question paper will appear here.")
        self.preview.setLineWrapMode(QPlainTextEdit.NoWrap)
        preview.addWidget(self.preview, 1)
        actions = QHBoxLayout()
        self.export_btn = make_button("Export as text")
        self.export_btn.clicked.connect(self.export)
        actions.addStretch()
        actions.addWidget(self.export_btn)
        preview.addLayout(actions)
        body.addWidget(preview_card, 1)

    def choose_pdfs(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Choose lesson PDFs", "", "PDF files (*.pdf)")
        if paths:
            self.pdf_paths = tuple(paths)
            self.pdf_label.setText(f"{len(paths)} PDF file(s) selected")

    def generate(self):
        values = {
            "subject": self.subject.text(),
            "course": self.course.text(),
            "duration": self.duration.text(),
            "difficulty": self.difficulty.currentText(),
            "programming_language": self.language.text(),
            "ollama_url": self.ollama_url.text(),
            "ollama_model": self.ollama_model.text(),
        }
        raw_topics = self.topics.toPlainText()
        include_programming = self.programming.isChecked()
        use_ollama = self.ollama.isChecked()
        self.generate_btn.setEnabled(False)
        self.generate_btn.setText("Generating…")
        worker = FunctionWorker(lambda: produce_paper(values, raw_topics, self.pdf_paths, include_programming, use_ollama))
        self._active_worker = worker
        worker.signals.finished.connect(self._generated)
        worker.signals.failed.connect(self._failed)
        self.pool.start(worker)

    def _generated(self, paper):
        self._active_worker = None
        self.generate_btn.setEnabled(True)
        self.generate_btn.setText("Generate question paper")
        self.preview.setPlainText(paper)

    def _failed(self, message):
        self._active_worker = None
        self.generate_btn.setEnabled(True)
        self.generate_btn.setText("Generate question paper")
        QMessageBox.warning(self, "Could not generate paper", message)

    def export(self):
        text = self.preview.toPlainText()
        if not text.strip():
            QMessageBox.information(self, "Export", "Generate a paper first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export question paper", "question-paper.txt", "Text files (*.txt)")
        if path:
            Path(path).write_text(text, encoding="utf-8")
            QMessageBox.information(self, "Export", f"Saved question paper to:\n{path}")


class PlaceholderPage(QWidget):
    def __init__(self, key: str, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(34, 30, 34, 34)
        root.addWidget(heading(key.replace("_", " ").title(), "This workspace is planned and has not been implemented yet."))
        p, box = card(self, "Coming soon")
        note = QLabel("The navigation and visual system are ready. This module will become available when its workflow is implemented.")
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
        self.sidebar.setFixedWidth(248)
        side = QVBoxLayout(self.sidebar)
        side.setContentsMargins(20, 26, 20, 22)
        side.setSpacing(9)

        brand = QHBoxLayout()
        mark = QLabel("C")
        mark.setObjectName("BrandMark")
        mark.setAlignment(Qt.AlignCenter)
        brand.addWidget(mark)
        brand_text = QVBoxLayout()
        name = QLabel("CAMPUS")
        name.setObjectName("BrandName")
        caption = QLabel("CONTROL CENTER")
        caption.setObjectName("BrandCaption")
        brand_text.addWidget(name)
        brand_text.addWidget(caption)
        brand.addLayout(brand_text)
        brand.addStretch()
        side.addLayout(brand)
        side.addSpacing(38)

        section = QLabel("NAVIGATION")
        section.setObjectName("NavSection")
        side.addWidget(section)
        self.nav_buttons = {}
        for key, label, glyph in MODULES:
            btn = QPushButton(f"{glyph}    {label}")
            btn.setObjectName("NavButton")
            btn.setAccessibleName(label)
            btn.setToolTip(label)
            btn.setMinimumHeight(46)
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, k=key: self.navigate(k))
            side.addWidget(btn)
            self.nav_buttons[key] = btn

        side.addStretch()
        db_caption = QLabel("SYSTEM STATUS")
        db_caption.setObjectName("NavSection")
        side.addWidget(db_caption)
        self.db_status = QLabel("SQLite · Checking…")
        self.db_status.setObjectName("DbStatus")
        self.db_status.setWordWrap(True)
        side.addWidget(self.db_status)
        footer = QLabel("COLLEGE MANAGEMENT SYSTEM\nDESKTOP EDITION")
        footer.setObjectName("SidebarFooter")
        side.addWidget(footer)
        layout.addWidget(self.sidebar)

        right = QWidget()
        right.setObjectName("MainArea")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)
        topbar = QFrame()
        topbar.setObjectName("Topbar")
        top_layout = QHBoxLayout(topbar)
        top_layout.setContentsMargins(32, 15, 34, 15)
        self.breadcrumb = QLabel("CAMPUS  /  OVERVIEW")
        self.breadcrumb.setObjectName("Breadcrumb")
        top_layout.addWidget(self.breadcrumb)
        top_layout.addStretch()
        self.clock_label = QLabel("OVERVIEW")
        self.clock_label.setObjectName("TopbarHint")
        top_layout.addWidget(self.clock_label)
        right_layout.addWidget(topbar)
        self.stack = QStackedWidget()
        right_layout.addWidget(self.stack, 1)
        layout.addWidget(right, 1)

    def _build_pages(self):
        self.pages = {}
        self.dashboard = DashboardPage()
        self.dashboard.navigate.connect(self.navigate)
        self.pages["dashboard"] = self.dashboard
        self.pages["timetable"] = TimetablePage(self.service)
        self.pages["question_paper"] = QuestionPaperPage()
        for key, _, _ in MODULES[3:]:
            self.pages[key] = PlaceholderPage(key)
        for page in self.pages.values():
            page.setObjectName("PageSurface")
            page.setAutoFillBackground(True)
            page.setAttribute(Qt.WA_StyledBackground, True)
            scroll = QScrollArea()
            scroll.setObjectName("PageScrollArea")
            scroll.setWidgetResizable(True)
            scroll.viewport().setAutoFillBackground(True)
            scroll.viewport().setStyleSheet("background-color: #0B1220;")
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
        for item, btn in self.nav_buttons.items():
            btn.setChecked(item == key)
        self.clock_label.setText(dict((k, label.upper()) for k, label, _ in MODULES).get(key, "WORKSPACE"))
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
        self.db_status.setText(("●  SQLite connected" if ok else "●  SQLite unavailable") + "\n" + message)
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
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet("""
        * { font-family: "Segoe UI"; }
        QWidget { color: #E5EDF5; font-size: 10pt; }
        QMainWindow, #MainArea, QWidget#PageSurface, QScrollArea#PageScrollArea,
        QScrollArea#PageScrollArea > QWidget > QWidget { background: #0B1220; }
        QScrollArea { border: 0; background: #0B1220; }
        QScrollArea::viewport { background: #0B1220; border: 0; }
        #Sidebar { background: #080F1B; border-right: 1px solid #1C2B3C; }
        #BrandMark { background: #20BFA9; color: #07151B; border-radius: 13px; font-size: 21pt; font-weight: 900; min-width: 46px; max-width: 46px; min-height: 46px; max-height: 46px; }
        #BrandName { color: #F1F6FA; font-size: 12pt; font-weight: 850; letter-spacing: 1.2px; }
        #BrandCaption { color: #6F8499; font-size: 7pt; font-weight: 800; letter-spacing: 1.1px; }
        #NavSection { color: #61768B; font-size: 8pt; font-weight: 850; letter-spacing: 1.4px; padding: 0 10px 9px; }
        QPushButton#NavButton { color: #9AABBC; background: transparent; border: 1px solid transparent; text-align: left; border-radius: 10px; padding: 12px 13px; font-size: 10pt; font-weight: 650; }
        QPushButton#NavButton:hover { color: #F2F8FC; background: #142536; border-color: #20384B; }
        QPushButton#NavButton:checked { color: #55E0CB; background: #12302F; border: 1px solid #1A514B; border-left: 3px solid #20BFA9; padding-left: 11px; }
        #DbStatus { color: #A8BAC9; background: #101D2B; border: 1px solid #24394A; border-radius: 10px; padding: 12px; font-size: 8pt; }
        #DbStatus[connected="true"] { color: #5CE0B8; }
        #SidebarFooter { color: #607589; font-size: 8pt; padding: 10px 5px 0; }
        #Topbar { background: #0E1927; border-bottom: 1px solid #1C2B3C; }
        #Breadcrumb { color: #71869A; font-size: 8pt; font-weight: 850; letter-spacing: 1.2px; }
        #TopbarHint { color: #55CDBB; font-size: 8pt; font-weight: 800; letter-spacing: 1px; }
        #PageTitle { color: #F0F5F8; font-size: 25pt; font-weight: 850; letter-spacing: -0.6px; }
        #PageSubtitle, #Muted { color: #91A4B6; }
        #Eyebrow, #SectionHint { color: #6E879A; font-size: 8pt; font-weight: 850; letter-spacing: 1.4px; }
        #SectionTitle { color: #EAF1F5; font-size: 14pt; font-weight: 800; }
        #WelcomePanel { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #123C43, stop:0.58 #155A5A, stop:1 #1B7770); border: 1px solid #287D75; border-radius: 18px; }
        #HeroEyebrow { color: #8BE6D9; font-size: 8pt; font-weight: 850; letter-spacing: 1.6px; }
        #WelcomeTitle { color: #F4FFFD; font-size: 23pt; font-weight: 900; }
        #WelcomeCopy { color: #C0E8E2; font-size: 10pt; }
        #HeroMark { color: #8CE7D9; background: #0D4548; border: 1px solid #3B9990; border-radius: 22px; font-size: 25pt; font-weight: 900; min-width: 116px; max-width: 116px; min-height: 116px; max-height: 116px; }
        QFrame#Card { background: #142132; border: 1px solid #26384B; border-radius: 15px; }
        QFrame#Card:hover { background: #192A3C; border-color: #365469; }
        #CardTitle { color: #DCE7EF; font-size: 11pt; font-weight: 750; }
        #StatValue { color: #F1F7FA; font-size: 25pt; font-weight: 900; }
        #CardNumber { color: #4ED3C0; background: #123C3B; border: 1px solid #1C5B54; border-radius: 8px; padding: 5px 9px; font-size: 8pt; font-weight: 900; }
        #ModuleTitle { color: #EDF4F8; font-size: 13pt; font-weight: 800; }
        #Tag { color: #91B8C5; background: #172F40; border: 1px solid #29485A; border-radius: 7px; padding: 5px 8px; font-size: 7pt; font-weight: 850; }
        #Status { color: #57D9B4; font-size: 8pt; font-weight: 850; }
        #PlannedStatus { color: #D5AA61; font-size: 8pt; font-weight: 850; }
        #InfoBanner { color: #A7DCD5; background: #10302F; border: 1px solid #1C5A52; border-radius: 10px; padding: 11px 14px; }
        #FieldLabel { color: #B6C5D2; font-size: 9pt; font-weight: 750; }
        QLineEdit, QComboBox, QSpinBox, QPlainTextEdit { background: #0E1A29; color: #E8F0F5; border: 1px solid #2A4054; border-radius: 9px; padding: 10px 12px; selection-background-color: #168F82; selection-color: #FFFFFF; min-height: 20px; }
        QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QPlainTextEdit:hover { border-color: #3B6174; }
        QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus { border: 1px solid #20BFA9; background: #122536; }
        QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: top right; width: 34px; background: #1A3041; border-left: 1px solid #2E4A5E; border-top-right-radius: 8px; border-bottom-right-radius: 8px; }
        QComboBox::down-arrow { width: 0; height: 0; border-left: 5px solid transparent; border-right: 5px solid transparent; border-top: 6px solid #6ADBCB; }
        QComboBox::down-arrow:on { border-top-color: #B5F5E9; }
        QSpinBox, QDoubleSpinBox { padding-right: 34px; }
        QSpinBox::up-button, QDoubleSpinBox::up-button { subcontrol-origin: border; subcontrol-position: top right; width: 29px; background: #1A3041; border-left: 1px solid #2E4A5E; border-bottom: 1px solid #2E4A5E; border-top-right-radius: 8px; }
        QSpinBox::down-button, QDoubleSpinBox::down-button { subcontrol-origin: border; subcontrol-position: bottom right; width: 29px; background: #1A3041; border-left: 1px solid #2E4A5E; border-top: 1px solid #2E4A5E; border-bottom-right-radius: 8px; }
        QSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover { background: #245064; }
        QSpinBox::up-button:pressed, QSpinBox::down-button:pressed, QDoubleSpinBox::up-button:pressed, QDoubleSpinBox::down-button:pressed { background: #17665F; }
        QSpinBox::up-arrow, QDoubleSpinBox::up-arrow { width: 0; height: 0; border-left: 5px solid transparent; border-right: 5px solid transparent; border-bottom: 6px solid #6ADBCB; }
        QSpinBox::down-arrow, QDoubleSpinBox::down-arrow { width: 0; height: 0; border-left: 5px solid transparent; border-right: 5px solid transparent; border-top: 6px solid #6ADBCB; }
        QComboBox QAbstractItemView { background: #142538; color: #E8F0F5; border: 1px solid #355064; selection-background-color: #1A5A55; selection-color: #FFFFFF; }
        QPushButton#ActionButton, QPushButton { color: #D7E4EC; background-color: #1B2C3E; border: 1px solid #344B60; border-radius: 9px; padding: 10px 16px; font-weight: 750; min-height: 20px; }
        QPushButton#ActionButton:hover, QPushButton:hover { color: #F4FAFC; background-color: #263D51; border-color: #4C687D; }
        QPushButton#ActionButton:pressed, QPushButton:pressed { color: #FFFFFF; background-color: #304B5E; }
        QPushButton[primary="true"] { color: #061A1B; background-color: #20BFA9; border: 1px solid #20BFA9; font-weight: 850; }
        QPushButton[primary="true"]:hover { color: #041515; background-color: #43D8C2; border-color: #43D8C2; }
        QPushButton[primary="true"]:pressed { color: #041515; background-color: #159C8D; }
        QPushButton[primary="true"]:disabled { color: #527B78; background-color: #183D3A; border-color: #24534E; }
        QPushButton:disabled { color: #617487; background-color: #142131; border-color: #25384A; }
        QToolButton { color: #D7E4EC; background: #1B2C3E; border: 1px solid #344B60; border-radius: 8px; padding: 6px; }
        QToolButton:hover { background: #263D51; border-color: #4C687D; }
        QToolButton:pressed { background: #17665F; }
        QTabWidget::pane { background: transparent; border: 0; top: -1px; }
        QTabBar::tab { color: #8298AA; background: transparent; padding: 13px 19px; border-bottom: 2px solid transparent; font-weight: 750; }
        QTabBar::tab:hover { color: #C8F4ED; background: #132536; }
        QTabBar::tab:selected { color: #53D9C5; border-bottom: 2px solid #20BFA9; }
        QTableWidget { background: #101D2B; alternate-background-color: #142436; color: #DFEAF1; border: 1px solid #2A4053; border-radius: 11px; gridline-color: #203448; selection-background-color: #18554F; selection-color: #FFFFFF; outline: 0; }
        QTableWidget::item { min-height: 34px; padding: 8px; border: 0; }
        QTableWidget::item:selected { background: #18554F; color: #FFFFFF; }
        QHeaderView { border: 0; }
        QHeaderView::section { color: #B7C9D6; background: #1A2C3D; border: 0; border-bottom: 1px solid #344B5F; padding: 12px; font-weight: 850; }
        QScrollBar:vertical { background: #0E1927; width: 11px; margin: 3px; border-radius: 5px; }
        QScrollBar::handle:vertical { background: #31485B; min-height: 30px; border-radius: 5px; }
        QScrollBar::handle:vertical:hover { background: #4D687C; }
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
        QScrollBar:horizontal { background: #0E1927; height: 11px; margin: 3px; border-radius: 5px; }
        QScrollBar::handle:horizontal { background: #31485B; min-width: 30px; border-radius: 5px; }
        QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
        QCheckBox { color: #C9D8E2; spacing: 9px; font-weight: 650; }
        QCheckBox::indicator { width: 17px; height: 17px; }
        QCheckBox::indicator:unchecked { background: #101D2B; border: 1px solid #496174; border-radius: 4px; }
        QCheckBox::indicator:checked { background: #20BFA9; border: 1px solid #20BFA9; border-radius: 4px; }
        QProgressBar { background: #17283A; color: #DCE8EF; border: 1px solid #2A4053; border-radius: 6px; text-align: center; min-height: 10px; }
        QProgressBar::chunk { background: #20BFA9; border-radius: 5px; }
        QStatusBar { color: #91A4B6; background: #0E1927; border-top: 1px solid #1C2B3C; }
        QMessageBox { background: #142132; color: #E5EDF5; }
        QMessageBox QLabel { color: #E5EDF5; }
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
