"""Qt workspace for managing curriculums, subjects, exam types, syllabus topics, and exam syllabus."""

from __future__ import annotations

from PySide6.QtCore import Qt, QSignalBlocker, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDoubleSpinBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from qt_app import (
    SymbolComboBox,
    SymbolSpinBox,
    bind_row_context_menu,
    card,
    heading,
    make_button,
)
from .store import (
    CurriculumRecord,
    CurriculumStore,
    ExamSyllabusRecord,
    ExamTypeRecord,
    SubjectRecord,
    TopicRecord,
)


def _field_label(text: str, buddy: QWidget | None = None) -> QLabel:
    label = QLabel(text)
    label.setObjectName("FieldLabel")
    if buddy is not None:
        label.setBuddy(buddy)
    return label


def _setup_table(headers: list[str]) -> QTableWidget:
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setSelectionMode(QAbstractItemView.SingleSelection)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setAlternatingRowColors(True)
    table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
    table.setMinimumHeight(360)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(34)
    header = table.horizontalHeader()
    header.setStretchLastSection(False)
    header.setMinimumSectionSize(52)
    for col in range(len(headers)):
        header.setSectionResizeMode(col, QHeaderView.ResizeToContents)
    return table


def _cell(value: object, align: Qt.AlignmentFlag | None = None) -> QTableWidgetItem:
    item = QTableWidgetItem("" if value is None else str(value))
    if align is not None:
        item.setTextAlignment(align | Qt.AlignVCenter)
    return item


def _dialog_buttons(dialog: QDialog, root: QVBoxLayout, save_label: str, on_save) -> None:
    row = QHBoxLayout()
    row.addStretch()
    cancel_btn = make_button("Cancel", False)
    cancel_btn.setAutoDefault(False)
    cancel_btn.clicked.connect(dialog.reject)
    save_btn = make_button(save_label, True)
    save_btn.setDefault(True)
    save_btn.clicked.connect(on_save)
    row.addWidget(cancel_btn)
    row.addWidget(save_btn)
    root.addLayout(row)


# ----------------------------------------------------------------------
# Dialogs
# ----------------------------------------------------------------------
class _CurriculumDialog(QDialog):
    def __init__(self, parent: QWidget, store: CurriculumStore, record: CurriculumRecord | None = None):
        super().__init__(parent)
        self.store = store
        self.record = record
        self.setWindowTitle("Edit curriculum" if record else "Add curriculum")
        self.resize(420, 230)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)
        root.addWidget(
            heading(
                self.windowTitle(),
                "Renaming a curriculum updates all linked subjects, exam types, and syllabus rows.",
            )
        )

        grid = QGridLayout()
        self.name_edit = QLineEdit(record.curriculum if record else "")
        self.name_edit.setPlaceholderText("e.g. C26")
        self.year_spin = SymbolSpinBox()
        self.year_spin.setRange(1990, 2100)
        self.year_spin.setValue(record.start_year if record else 2026)

        grid.addWidget(_field_label("Curriculum name *", self.name_edit), 0, 0)
        grid.addWidget(self.name_edit, 1, 0)
        grid.addWidget(_field_label("Start year *", self.year_spin), 0, 1)
        grid.addWidget(self.year_spin, 1, 1)
        root.addLayout(grid)
        root.addStretch()

        _dialog_buttons(self, root, "Save curriculum", self._submit)

    def _submit(self) -> None:
        try:
            if self.record is None:
                self.store.add_curriculum(self.name_edit.text(), self.year_spin.value())
            else:
                self.store.update_curriculum(
                    self.record.curriculum, self.name_edit.text(), self.year_spin.value()
                )
        except ValueError as exc:
            QMessageBox.warning(self, "Could not save curriculum", str(exc))
            return
        self.accept()


class _SubjectDialog(QDialog):
    def __init__(
        self,
        parent: QWidget,
        store: CurriculumStore,
        curriculums: list[str],
        default_curriculum: str = "",
        record: SubjectRecord | None = None,
    ):
        super().__init__(parent)
        self.store = store
        self.record = record
        self.setWindowTitle("Edit subject" if record else "Add subject")
        self.resize(560, 360)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)
        root.addWidget(heading(self.windowTitle(), "Manage all columns of the master subject catalog."))

        grid = QGridLayout()
        self.curr_combo = SymbolComboBox()
        self.curr_combo.addItems(curriculums)
        if record:
            self.curr_combo.setCurrentText(record.curriculum)
        elif default_curriculum:
            self.curr_combo.setCurrentText(default_curriculum)

        self.code_edit = QLineEdit(record.subject_code if record else "")
        self.code_edit.setPlaceholderText("e.g. 26CM101T")
        self.name_edit = QLineEdit(record.subject_name if record else "")
        self.name_edit.setPlaceholderText("e.g. English Communication")

        self.sem_spin = SymbolSpinBox()
        self.sem_spin.setRange(1, 6)
        self.sem_spin.setValue(record.semester if record else 1)

        self.periods_spin = SymbolSpinBox()
        self.periods_spin.setRange(1, 40)
        self.periods_spin.setValue(record.weekly_periods if record else 4)

        self.course_edit = QLineEdit(
            record.course_name if record else "Diploma in Computer Engineering (DCME)"
        )
        self.lang_edit = QLineEdit(record.programming_language if record else "")
        self.lang_edit.setPlaceholderText("Optional, e.g. Python, Java, SQL")

        grid.addWidget(_field_label("Curriculum *", self.curr_combo), 0, 0)
        grid.addWidget(self.curr_combo, 1, 0)
        grid.addWidget(_field_label("Subject code *", self.code_edit), 0, 1)
        grid.addWidget(self.code_edit, 1, 1)

        grid.addWidget(_field_label("Subject name *", self.name_edit), 2, 0, 1, 2)
        grid.addWidget(self.name_edit, 3, 0, 1, 2)

        grid.addWidget(_field_label("Semester (1–6) *", self.sem_spin), 4, 0)
        grid.addWidget(self.sem_spin, 5, 0)
        grid.addWidget(_field_label("Weekly periods *", self.periods_spin), 4, 1)
        grid.addWidget(self.periods_spin, 5, 1)

        grid.addWidget(_field_label("Course name *", self.course_edit), 6, 0)
        grid.addWidget(self.course_edit, 7, 0)
        grid.addWidget(_field_label("Programming language", self.lang_edit), 6, 1)
        grid.addWidget(self.lang_edit, 7, 1)
        root.addLayout(grid)
        root.addStretch()

        _dialog_buttons(self, root, "Save subject", self._submit)

    def _submit(self) -> None:
        item = SubjectRecord(
            curriculum=self.curr_combo.currentText(),
            subject_code=self.code_edit.text(),
            subject_name=self.name_edit.text(),
            semester=self.sem_spin.value(),
            course_name=self.course_edit.text(),
            programming_language=self.lang_edit.text(),
            weekly_periods=self.periods_spin.value(),
        )
        try:
            if self.record is None:
                self.store.add_subject(item)
            else:
                self.store.update_subject(
                    self.record.curriculum, self.record.subject_code, item
                )
        except ValueError as exc:
            QMessageBox.warning(self, "Could not save subject", str(exc))
            return
        self.accept()


class _ExamTypeDialog(QDialog):
    def __init__(
        self,
        parent: QWidget,
        store: CurriculumStore,
        curriculums: list[str],
        default_curriculum: str = "",
        record: ExamTypeRecord | None = None,
    ):
        super().__init__(parent)
        self.store = store
        self.record = record
        self.setWindowTitle("Edit exam type" if record else "Add exam type")
        self.resize(460, 290)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)
        root.addWidget(heading(self.windowTitle(), "Define mid exams and end exams per curriculum and semester."))

        grid = QGridLayout()
        self.curr_combo = SymbolComboBox()
        self.curr_combo.addItems(curriculums)
        if record:
            self.curr_combo.setCurrentText(record.curriculum)
        elif default_curriculum:
            self.curr_combo.setCurrentText(default_curriculum)

        self.sem_spin = SymbolSpinBox()
        self.sem_spin.setRange(1, 6)
        self.sem_spin.setValue(record.semester if record else 1)

        self.name_edit = QLineEdit(record.exam_name if record else "")
        self.name_edit.setPlaceholderText("e.g. Mid 1, Mid 2, End Exam")

        self.marks_spin = QDoubleSpinBox()
        self.marks_spin.setRange(0.5, 500.0)
        self.marks_spin.setDecimals(1)
        self.marks_spin.setSingleStep(5.0)
        self.marks_spin.setValue(record.max_marks if record else 40.0)

        grid.addWidget(_field_label("Curriculum *", self.curr_combo), 0, 0)
        grid.addWidget(self.curr_combo, 1, 0)
        grid.addWidget(_field_label("Semester (1–6) *", self.sem_spin), 0, 1)
        grid.addWidget(self.sem_spin, 1, 1)
        grid.addWidget(_field_label("Exam name *", self.name_edit), 2, 0)
        grid.addWidget(self.name_edit, 3, 0)
        grid.addWidget(_field_label("Max marks *", self.marks_spin), 2, 1)
        grid.addWidget(self.marks_spin, 3, 1)
        root.addLayout(grid)
        root.addStretch()

        _dialog_buttons(self, root, "Save exam type", self._submit)

    def _submit(self) -> None:
        try:
            if self.record is None:
                self.store.add_exam_type(
                    self.curr_combo.currentText(),
                    self.sem_spin.value(),
                    self.name_edit.text(),
                    self.marks_spin.value(),
                )
            else:
                self.store.update_exam_type(
                    self.record.id,
                    self.curr_combo.currentText(),
                    self.sem_spin.value(),
                    self.name_edit.text(),
                    self.marks_spin.value(),
                )
        except ValueError as exc:
            QMessageBox.warning(self, "Could not save exam type", str(exc))
            return
        self.accept()


class _TopicDialog(QDialog):
    def __init__(
        self,
        parent: QWidget,
        store: CurriculumStore,
        curriculums: list[str],
        default_curriculum: str = "",
        default_subject: str = "",
        record: TopicRecord | None = None,
    ):
        super().__init__(parent)
        self.store = store
        self.record = record
        self.setWindowTitle("Edit syllabus topic" if record else "Add syllabus topic")
        self.resize(620, 470)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)
        root.addWidget(heading(self.windowTitle(), "Manage chapter, topic, subtopic, CO label, and parent links."))

        grid = QGridLayout()
        self.curr_combo = SymbolComboBox()
        self.curr_combo.addItems(curriculums)
        if record:
            self.curr_combo.setCurrentText(record.curriculum)
        elif default_curriculum:
            self.curr_combo.setCurrentText(default_curriculum)

        self.subject_combo = SymbolComboBox()
        self.index_edit = QLineEdit(record.topic_index if record else "")
        self.index_edit.setPlaceholderText("e.g. 1, 1.1, L1")
        self.code_edit = QLineEdit((record.topic_code or "") if record else "")
        self.code_edit.setPlaceholderText("Optional, e.g. 1.1")

        self.type_combo = SymbolComboBox()
        self.type_combo.addItems(["theory", "lab"])
        if record:
            self.type_combo.setCurrentText(record.topic_type)

        self.co_edit = QLineEdit((record.course_outcome or "") if record else "")
        self.co_edit.setPlaceholderText("Optional, e.g. CO1")

        self.parent_code_edit = QLineEdit((record.parent_topic_code or "") if record else "")
        self.parent_code_edit.setPlaceholderText("Optional parent topic code")

        self.parent_id_combo = SymbolComboBox()

        self.sort_spin = SymbolSpinBox()
        self.sort_spin.setRange(0, 100000)
        self.sort_spin.setValue(record.sort_order if record else 1)

        self.page_spin = SymbolSpinBox()
        self.page_spin.setRange(0, 10000)
        self.page_spin.setValue(record.source_page if record else 0)

        self.title_edit = QPlainTextEdit(record.title if record else "")
        self.title_edit.setPlaceholderText("Chapter, learning outcome, or lab exercise title")
        self.title_edit.setFixedHeight(86)

        grid.addWidget(_field_label("Curriculum *", self.curr_combo), 0, 0)
        grid.addWidget(self.curr_combo, 1, 0)
        grid.addWidget(_field_label("Subject code *", self.subject_combo), 0, 1)
        grid.addWidget(self.subject_combo, 1, 1)

        grid.addWidget(_field_label("Topic index *", self.index_edit), 2, 0)
        grid.addWidget(self.index_edit, 3, 0)
        grid.addWidget(_field_label("Topic code", self.code_edit), 2, 1)
        grid.addWidget(self.code_edit, 3, 1)

        grid.addWidget(_field_label("Topic type *", self.type_combo), 4, 0)
        grid.addWidget(self.type_combo, 5, 0)
        grid.addWidget(_field_label("Course outcome (CO)", self.co_edit), 4, 1)
        grid.addWidget(self.co_edit, 5, 1)

        grid.addWidget(_field_label("Parent topic code", self.parent_code_edit), 6, 0)
        grid.addWidget(self.parent_code_edit, 7, 0)
        grid.addWidget(_field_label("Parent topic (ID)", self.parent_id_combo), 6, 1)
        grid.addWidget(self.parent_id_combo, 7, 1)

        grid.addWidget(_field_label("Sort order *", self.sort_spin), 8, 0)
        grid.addWidget(self.sort_spin, 9, 0)
        grid.addWidget(_field_label("Source page", self.page_spin), 8, 1)
        grid.addWidget(self.page_spin, 9, 1)

        grid.addWidget(_field_label("Title *", self.title_edit), 10, 0, 1, 2)
        grid.addWidget(self.title_edit, 11, 0, 1, 2)
        root.addLayout(grid)

        self.curr_combo.currentTextChanged.connect(lambda: self._load_subjects(None))
        self.subject_combo.currentIndexChanged.connect(lambda: self._load_parents(None))
        self._load_subjects(record.subject_code if record else default_subject)
        if record:
            self._load_parents(record.parent_topic_id)

        _dialog_buttons(self, root, "Save topic", self._submit)

    def _load_subjects(self, select_code: str | None) -> None:
        curr = self.curr_combo.currentText()
        subjects = self.store.list_subjects(curriculum=curr) if curr else []
        with QSignalBlocker(self.subject_combo):
            self.subject_combo.clear()
            for s in subjects:
                self.subject_combo.addItem(f"{s.subject_code} — {s.subject_name}", s.subject_code)
            if select_code:
                idx = self.subject_combo.findData(select_code)
                if idx >= 0:
                    self.subject_combo.setCurrentIndex(idx)
        self._load_parents(None)

    def _load_parents(self, select_id: int | None) -> None:
        curr = self.curr_combo.currentText()
        subj = self.subject_combo.currentData()
        topics = self.store.list_topics(curriculum=curr, subject_code=subj) if curr and subj else []
        with QSignalBlocker(self.parent_id_combo):
            self.parent_id_combo.clear()
            self.parent_id_combo.addItem("None", None)
            for t in topics:
                if self.record and t.id == self.record.id:
                    continue
                short = t.title if len(t.title) <= 45 else t.title[:42] + "…"
                self.parent_id_combo.addItem(f"{t.topic_index} — {short} (#{t.id})", t.id)
            if select_id is not None:
                idx = self.parent_id_combo.findData(select_id)
                if idx >= 0:
                    self.parent_id_combo.setCurrentIndex(idx)

    def _submit(self) -> None:
        subject_code = self.subject_combo.currentData() or ""
        item = TopicRecord(
            id=self.record.id if self.record else 0,
            curriculum=self.curr_combo.currentText(),
            subject_code=str(subject_code),
            topic_code=self.code_edit.text().strip() or None,
            topic_index=self.index_edit.text().strip(),
            topic_type=self.type_combo.currentText(),
            course_outcome=self.co_edit.text().strip() or None,
            parent_topic_code=self.parent_code_edit.text().strip() or None,
            parent_topic_id=self.parent_id_combo.currentData(),
            title=self.title_edit.toPlainText().strip(),
            sort_order=self.sort_spin.value(),
            source_page=self.page_spin.value(),
        )
        try:
            if self.record is None:
                self.store.add_topic(item)
            else:
                self.store.update_topic(self.record.id, item)
        except ValueError as exc:
            QMessageBox.warning(self, "Could not save topic", str(exc))
            return
        self.accept()


class _ExamSyllabusDialog(QDialog):
    def __init__(
        self,
        parent: QWidget,
        store: CurriculumStore,
        curriculums: list[str],
        default_curriculum: str = "",
        default_subject: str = "",
        record: ExamSyllabusRecord | None = None,
    ):
        super().__init__(parent)
        self.store = store
        self.record = record
        self.setWindowTitle("Edit exam syllabus" if record else "Add exam syllabus")
        self.resize(620, 440)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)
        root.addWidget(heading(self.windowTitle(), "Map a subject's syllabus scope to an exam type (Mid / End Exam)."))

        grid = QGridLayout()
        self.curr_combo = SymbolComboBox()
        self.curr_combo.addItems(curriculums)
        if record:
            self.curr_combo.setCurrentText(record.curriculum)
        elif default_curriculum:
            self.curr_combo.setCurrentText(default_curriculum)

        self.subject_combo = SymbolComboBox()
        self.exam_combo = SymbolComboBox()

        self.scope_edit = QLineEdit(record.syllabus_scope if record else "")
        self.scope_edit.setPlaceholderText("e.g. From L.O. 1.1 to L.O. 2.9 or Chapters 1, 2, 3")
        self.lo_start_edit = QLineEdit(record.lo_start if record else "")
        self.lo_start_edit.setPlaceholderText("e.g. 1.1")
        self.lo_end_edit = QLineEdit(record.lo_end if record else "")
        self.lo_end_edit.setPlaceholderText("e.g. 2.9")
        self.chapters_edit = QLineEdit(record.chapter_numbers if record else "")
        self.chapters_edit.setPlaceholderText("e.g. 1, 2")
        self.page_spin = SymbolSpinBox()
        self.page_spin.setRange(0, 10000)
        self.page_spin.setValue(record.source_page if record else 0)
        self.summary_edit = QPlainTextEdit(record.topics_summary if record else "")
        self.summary_edit.setPlaceholderText("Summary of learning outcomes / topics covered")
        self.summary_edit.setFixedHeight(96)

        grid.addWidget(_field_label("Curriculum *", self.curr_combo), 0, 0)
        grid.addWidget(self.curr_combo, 1, 0)
        grid.addWidget(_field_label("Subject *", self.subject_combo), 0, 1)
        grid.addWidget(self.subject_combo, 1, 1)

        grid.addWidget(_field_label("Exam type *", self.exam_combo), 2, 0)
        grid.addWidget(self.exam_combo, 3, 0)
        grid.addWidget(_field_label("Source page", self.page_spin), 2, 1)
        grid.addWidget(self.page_spin, 3, 1)

        grid.addWidget(_field_label("Syllabus scope *", self.scope_edit), 4, 0, 1, 2)
        grid.addWidget(self.scope_edit, 5, 0, 1, 2)

        grid.addWidget(_field_label("LO start", self.lo_start_edit), 6, 0)
        grid.addWidget(self.lo_start_edit, 7, 0)
        grid.addWidget(_field_label("LO end", self.lo_end_edit), 6, 1)
        grid.addWidget(self.lo_end_edit, 7, 1)

        grid.addWidget(_field_label("Chapter numbers", self.chapters_edit), 8, 0, 1, 2)
        grid.addWidget(self.chapters_edit, 9, 0, 1, 2)

        grid.addWidget(_field_label("Topics summary", self.summary_edit), 10, 0, 1, 2)
        grid.addWidget(self.summary_edit, 11, 0, 1, 2)
        root.addLayout(grid)

        self.curr_combo.currentTextChanged.connect(lambda: self._load_options(None, None))
        self.subject_combo.currentIndexChanged.connect(lambda: self._load_exam_types(None))
        self._load_options(
            record.subject_code if record else default_subject,
            record.exam_type_id if record else None,
        )

        _dialog_buttons(self, root, "Save exam syllabus", self._submit)

    def _load_options(self, select_subject: str | None, select_exam_id: int | None) -> None:
        curr = self.curr_combo.currentText()
        subjects = self.store.list_subjects(curriculum=curr) if curr else []
        with QSignalBlocker(self.subject_combo):
            self.subject_combo.clear()
            for s in subjects:
                self.subject_combo.addItem(
                    f"{s.subject_code} — {s.subject_name} (Sem {s.semester})",
                    (s.subject_code, s.semester),
                )
            if select_subject:
                for i in range(self.subject_combo.count()):
                    data = self.subject_combo.itemData(i)
                    if data and data[0] == select_subject:
                        self.subject_combo.setCurrentIndex(i)
                        break
        self._load_exam_types(select_exam_id)

    def _load_exam_types(self, select_exam_id: int | None) -> None:
        curr = self.curr_combo.currentText()
        data = self.subject_combo.currentData()
        semester = data[1] if data else None
        exams = self.store.list_exam_types(curriculum=curr, semester=semester) if curr else []
        if not exams and curr:
            exams = self.store.list_exam_types(curriculum=curr)
        with QSignalBlocker(self.exam_combo):
            self.exam_combo.clear()
            for e in exams:
                self.exam_combo.addItem(
                    f"{e.exam_name} (Sem {e.semester} · {e.max_marks:g} marks)", e.id
                )
            if select_exam_id is not None:
                idx = self.exam_combo.findData(select_exam_id)
                if idx >= 0:
                    self.exam_combo.setCurrentIndex(idx)

    def _submit(self) -> None:
        data = self.subject_combo.currentData()
        subject_code = data[0] if data else ""
        exam_type_id = self.exam_combo.currentData() or 0
        item = ExamSyllabusRecord(
            id=self.record.id if self.record else 0,
            curriculum=self.curr_combo.currentText(),
            subject_code=str(subject_code),
            exam_type_id=int(exam_type_id),
            exam_name="",
            semester=0,
            syllabus_scope=self.scope_edit.text().strip(),
            lo_start=self.lo_start_edit.text().strip(),
            lo_end=self.lo_end_edit.text().strip(),
            chapter_numbers=self.chapters_edit.text().strip(),
            topics_summary=self.summary_edit.toPlainText().strip(),
            source_page=self.page_spin.value(),
        )
        try:
            if self.record is None:
                self.store.add_exam_syllabus(item)
            else:
                self.store.update_exam_syllabus(self.record.id, item)
        except ValueError as exc:
            QMessageBox.warning(self, "Could not save exam syllabus", str(exc))
            return
        self.accept()


# ----------------------------------------------------------------------
# Main page
# ----------------------------------------------------------------------
class CurriculumPage(QWidget):
    """Tabbed master-data workspace for curriculums, subjects, exams, syllabus, and exam syllabus."""

    data_changed = Signal()

    def __init__(self, store: CurriculumStore | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.store = store or CurriculumStore()
        self._curriculums: list[CurriculumRecord] = []
        self._subjects: list[SubjectRecord] = []
        self._exam_types: list[ExamTypeRecord] = []
        self._topics: list[TopicRecord] = []
        self._exam_syllabus: list[ExamSyllabusRecord] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 24)
        root.setSpacing(14)

        top = QHBoxLayout()
        top.addWidget(
            heading(
                "Curriculum Management",
                "Manage curriculum versions, subjects, exam types, syllabus topics, and exam syllabus mappings.",
            ),
            1,
        )
        refresh_btn = make_button("Refresh", False, "refresh")
        refresh_btn.clicked.connect(self.refresh)
        top.addWidget(refresh_btn, 0, Qt.AlignTop)
        root.addLayout(top)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_curriculums_tab(), "Curriculums")
        self.tabs.addTab(self._build_subjects_tab(), "Subjects")
        self.tabs.addTab(self._build_exam_types_tab(), "Exam Types")
        self.tabs.addTab(self._build_topics_tab(), "Syllabus (Topics)")
        self.tabs.addTab(self._build_exam_syllabus_tab(), "Exam Syllabus")
        root.addWidget(self.tabs, 1)

        self.refresh()

    # ------------------------------------------------------------------
    # Tab builders
    # ------------------------------------------------------------------
    def _build_curriculums_tab(self) -> QWidget:
        panel, box = card(self)
        bar = QHBoxLayout()
        self.curr_count_label = QLabel("")
        self.curr_count_label.setObjectName("Muted")
        bar.addWidget(self.curr_count_label)
        bar.addStretch()
        add_btn = make_button("Add curriculum", True, "plus")
        add_btn.clicked.connect(self._add_curriculum)
        edit_btn = make_button("Edit", False)
        edit_btn.clicked.connect(self._edit_curriculum)
        del_btn = make_button("Delete", False)
        del_btn.clicked.connect(self._delete_curriculum)
        bar.addWidget(add_btn)
        bar.addWidget(edit_btn)
        bar.addWidget(del_btn)
        box.addLayout(bar)

        self.curr_table = _setup_table(
            ["Curriculum", "Year", "Subjects", "Exams", "Topics", "Syllabus"]
        )
        self.curr_table.doubleClicked.connect(self._edit_curriculum)
        bind_row_context_menu(
            self.curr_table,
            lambda _row: [
                ("Edit curriculum", self._edit_curriculum),
                ("Delete curriculum", self._delete_curriculum),
            ],
        )
        box.addWidget(self.curr_table, 1)
        return panel

    def _build_subjects_tab(self) -> QWidget:
        panel, box = card(self)
        bar = QHBoxLayout()
        self.subj_curr_filter = SymbolComboBox()
        self.subj_curr_filter.currentIndexChanged.connect(self._refresh_subjects)
        self.subj_sem_filter = SymbolComboBox()
        self.subj_sem_filter.addItem("All semesters", None)
        for sem in range(1, 7):
            self.subj_sem_filter.addItem(f"Semester {sem}", sem)
        self.subj_sem_filter.currentIndexChanged.connect(self._refresh_subjects)
        self.subj_search = QLineEdit()
        self.subj_search.setPlaceholderText("Search code, name, course, language…")
        self.subj_search.textChanged.connect(self._refresh_subjects)

        bar.addWidget(self.subj_curr_filter)
        bar.addWidget(self.subj_sem_filter)
        bar.addWidget(self.subj_search, 1)
        add_btn = make_button("Add subject", True, "plus")
        add_btn.clicked.connect(self._add_subject)
        edit_btn = make_button("Edit", False)
        edit_btn.clicked.connect(self._edit_subject)
        del_btn = make_button("Delete", False)
        del_btn.clicked.connect(self._delete_subject)
        bar.addWidget(add_btn)
        bar.addWidget(edit_btn)
        bar.addWidget(del_btn)
        box.addLayout(bar)

        self.subj_table = _setup_table(
            ["Curr", "Code", "Subject", "Sem", "Course", "Lang", "Periods"]
        )
        self.subj_table.doubleClicked.connect(self._edit_subject)
        bind_row_context_menu(
            self.subj_table,
            lambda _row: [
                ("Edit subject", self._edit_subject),
                ("Delete subject", self._delete_subject),
            ],
        )
        box.addWidget(self.subj_table, 1)
        return panel

    def _build_exam_types_tab(self) -> QWidget:
        panel, box = card(self)
        bar = QHBoxLayout()
        self.exam_curr_filter = SymbolComboBox()
        self.exam_curr_filter.currentIndexChanged.connect(self._refresh_exam_types)
        self.exam_sem_filter = SymbolComboBox()
        self.exam_sem_filter.addItem("All semesters", None)
        for sem in range(1, 7):
            self.exam_sem_filter.addItem(f"Semester {sem}", sem)
        self.exam_sem_filter.currentIndexChanged.connect(self._refresh_exam_types)

        bar.addWidget(self.exam_curr_filter)
        bar.addWidget(self.exam_sem_filter)
        bar.addStretch()
        add_btn = make_button("Add exam type", True, "plus")
        add_btn.clicked.connect(self._add_exam_type)
        edit_btn = make_button("Edit", False)
        edit_btn.clicked.connect(self._edit_exam_type)
        del_btn = make_button("Delete", False)
        del_btn.clicked.connect(self._delete_exam_type)
        bar.addWidget(add_btn)
        bar.addWidget(edit_btn)
        bar.addWidget(del_btn)
        box.addLayout(bar)

        self.exam_table = _setup_table(
            ["ID", "Curr", "Sem", "Exam", "Marks"]
        )
        self.exam_table.doubleClicked.connect(self._edit_exam_type)
        bind_row_context_menu(
            self.exam_table,
            lambda _row: [
                ("Edit exam type", self._edit_exam_type),
                ("Delete exam type", self._delete_exam_type),
            ],
        )
        box.addWidget(self.exam_table, 1)
        return panel

    def _build_topics_tab(self) -> QWidget:
        panel, box = card(self)
        bar = QHBoxLayout()
        self.topic_curr_filter = SymbolComboBox()
        self.topic_curr_filter.currentIndexChanged.connect(self._on_topic_curriculum_changed)
        self.topic_subj_filter = SymbolComboBox()
        self.topic_subj_filter.currentIndexChanged.connect(self._refresh_topics)
        self.topic_type_filter = SymbolComboBox()
        self.topic_type_filter.addItem("All types", None)
        self.topic_type_filter.addItem("theory", "theory")
        self.topic_type_filter.addItem("lab", "lab")
        self.topic_type_filter.currentIndexChanged.connect(self._refresh_topics)
        self.topic_search = QLineEdit()
        self.topic_search.setPlaceholderText("Search index, code, CO, title…")
        self.topic_search.textChanged.connect(self._refresh_topics)

        bar.addWidget(self.topic_curr_filter)
        bar.addWidget(self.topic_subj_filter)
        bar.addWidget(self.topic_type_filter)
        bar.addWidget(self.topic_search, 1)
        add_btn = make_button("Add topic", True, "plus")
        add_btn.clicked.connect(self._add_topic)
        edit_btn = make_button("Edit", False)
        edit_btn.clicked.connect(self._edit_topic)
        del_btn = make_button("Delete", False)
        del_btn.clicked.connect(self._delete_topic)
        bar.addWidget(add_btn)
        bar.addWidget(edit_btn)
        bar.addWidget(del_btn)
        box.addLayout(bar)

        self.topic_table = _setup_table(
            ["ID", "Index", "Code", "Type", "CO", "Parent", "P.ID", "Title", "Order", "Pg"]
        )
        self.topic_table.doubleClicked.connect(self._edit_topic)
        bind_row_context_menu(
            self.topic_table,
            lambda _row: [
                ("Edit topic", self._edit_topic),
                ("Delete topic", self._delete_topic),
            ],
        )
        box.addWidget(self.topic_table, 1)
        return panel

    def _build_exam_syllabus_tab(self) -> QWidget:
        panel, box = card(self)
        bar = QHBoxLayout()
        self.es_curr_filter = SymbolComboBox()
        self.es_curr_filter.currentIndexChanged.connect(self._on_es_curriculum_changed)
        self.es_subj_filter = SymbolComboBox()
        self.es_subj_filter.currentIndexChanged.connect(self._refresh_exam_syllabus)

        bar.addWidget(self.es_curr_filter)
        bar.addWidget(self.es_subj_filter, 1)
        add_btn = make_button("Add exam syllabus", True, "plus")
        add_btn.clicked.connect(self._add_exam_syllabus)
        edit_btn = make_button("Edit", False)
        edit_btn.clicked.connect(self._edit_exam_syllabus)
        del_btn = make_button("Delete", False)
        del_btn.clicked.connect(self._delete_exam_syllabus)
        bar.addWidget(add_btn)
        bar.addWidget(edit_btn)
        bar.addWidget(del_btn)
        box.addLayout(bar)

        self.es_table = _setup_table(
            ["Curr", "Subject", "Sem", "Exam", "Scope", "LO From", "LO To", "Ch.", "Summary", "Pg"]
        )
        self.es_table.doubleClicked.connect(self._edit_exam_syllabus)
        bind_row_context_menu(
            self.es_table,
            lambda _row: [
                ("Edit exam syllabus", self._edit_exam_syllabus),
                ("Delete exam syllabus", self._delete_exam_syllabus),
            ],
        )
        box.addWidget(self.es_table, 1)
        return panel

    # ------------------------------------------------------------------
    # Refreshers
    # ------------------------------------------------------------------
    def _curriculum_names(self) -> list[str]:
        return [c.curriculum for c in self._curriculums]

    def _sync_curriculum_combo(self, combo: SymbolComboBox, include_all: bool) -> None:
        current = combo.currentData()
        names = self._curriculum_names()
        with QSignalBlocker(combo):
            combo.clear()
            if include_all:
                combo.addItem("All curriculums", None)
            for name in names:
                combo.addItem(name, name)
            if current is not None:
                idx = combo.findData(current)
                if idx >= 0:
                    combo.setCurrentIndex(idx)
            elif not include_all and names:
                combo.setCurrentIndex(0)

    def refresh(self) -> None:
        self._curriculums = self.store.list_curriculums()
        self.curr_count_label.setText(f"{len(self._curriculums)} curriculum version(s)")
        self.curr_table.setRowCount(len(self._curriculums))
        for row, rec in enumerate(self._curriculums):
            self.curr_table.setItem(row, 0, _cell(rec.curriculum))
            self.curr_table.setItem(row, 1, _cell(rec.start_year, Qt.AlignCenter))
            self.curr_table.setItem(row, 2, _cell(rec.subject_count, Qt.AlignCenter))
            self.curr_table.setItem(row, 3, _cell(rec.exam_type_count, Qt.AlignCenter))
            self.curr_table.setItem(row, 4, _cell(rec.topic_count, Qt.AlignCenter))
            self.curr_table.setItem(row, 5, _cell(rec.exam_syllabus_count, Qt.AlignCenter))

        self._sync_curriculum_combo(self.subj_curr_filter, True)
        self._sync_curriculum_combo(self.exam_curr_filter, True)
        self._sync_curriculum_combo(self.topic_curr_filter, False)
        self._sync_curriculum_combo(self.es_curr_filter, True)

        self._refresh_subjects()
        self._refresh_exam_types()
        self._on_topic_curriculum_changed()
        self._on_es_curriculum_changed()

    def _refresh_subjects(self) -> None:
        self._subjects = self.store.list_subjects(
            curriculum=self.subj_curr_filter.currentData(),
            semester=self.subj_sem_filter.currentData(),
            search=self.subj_search.text(),
        )
        self.subj_table.setRowCount(len(self._subjects))
        for row, s in enumerate(self._subjects):
            self.subj_table.setItem(row, 0, _cell(s.curriculum, Qt.AlignCenter))
            self.subj_table.setItem(row, 1, _cell(s.subject_code))
            self.subj_table.setItem(row, 2, _cell(s.subject_name))
            self.subj_table.setItem(row, 3, _cell(s.semester, Qt.AlignCenter))
            self.subj_table.setItem(row, 4, _cell(s.course_name))
            self.subj_table.setItem(row, 5, _cell(s.programming_language))
            self.subj_table.setItem(row, 6, _cell(s.weekly_periods, Qt.AlignCenter))

    def _refresh_exam_types(self) -> None:
        self._exam_types = self.store.list_exam_types(
            curriculum=self.exam_curr_filter.currentData(),
            semester=self.exam_sem_filter.currentData(),
        )
        self.exam_table.setRowCount(len(self._exam_types))
        for row, e in enumerate(self._exam_types):
            self.exam_table.setItem(row, 0, _cell(e.id, Qt.AlignCenter))
            self.exam_table.setItem(row, 1, _cell(e.curriculum, Qt.AlignCenter))
            self.exam_table.setItem(row, 2, _cell(e.semester, Qt.AlignCenter))
            self.exam_table.setItem(row, 3, _cell(e.exam_name))
            self.exam_table.setItem(row, 4, _cell(f"{e.max_marks:g}", Qt.AlignCenter))

    def _on_topic_curriculum_changed(self) -> None:
        curr = self.topic_curr_filter.currentData()
        previous = self.topic_subj_filter.currentData()
        subjects = self.store.list_subjects(curriculum=curr) if curr else []
        with QSignalBlocker(self.topic_subj_filter):
            self.topic_subj_filter.clear()
            for s in subjects:
                self.topic_subj_filter.addItem(f"{s.subject_code} — {s.subject_name}", s.subject_code)
            if previous:
                idx = self.topic_subj_filter.findData(previous)
                if idx >= 0:
                    self.topic_subj_filter.setCurrentIndex(idx)
        self._refresh_topics()

    def _refresh_topics(self) -> None:
        curr = self.topic_curr_filter.currentData()
        subj = self.topic_subj_filter.currentData()
        if not curr or not subj:
            self._topics = []
            self.topic_table.setRowCount(0)
            return
        self._topics = self.store.list_topics(
            curriculum=curr,
            subject_code=subj,
            topic_type=self.topic_type_filter.currentData(),
            search=self.topic_search.text(),
        )
        self.topic_table.setRowCount(len(self._topics))
        for row, t in enumerate(self._topics):
            self.topic_table.setItem(row, 0, _cell(t.id, Qt.AlignCenter))
            self.topic_table.setItem(row, 1, _cell(t.topic_index))
            self.topic_table.setItem(row, 2, _cell(t.topic_code or ""))
            self.topic_table.setItem(row, 3, _cell(t.topic_type, Qt.AlignCenter))
            self.topic_table.setItem(row, 4, _cell(t.course_outcome or "", Qt.AlignCenter))
            self.topic_table.setItem(row, 5, _cell(t.parent_topic_code or ""))
            self.topic_table.setItem(row, 6, _cell(t.parent_topic_id or "", Qt.AlignCenter))
            self.topic_table.setItem(row, 7, _cell(t.title))
            self.topic_table.setItem(row, 8, _cell(t.sort_order, Qt.AlignCenter))
            self.topic_table.setItem(row, 9, _cell(t.source_page, Qt.AlignCenter))

    def _on_es_curriculum_changed(self) -> None:
        curr = self.es_curr_filter.currentData()
        previous = self.es_subj_filter.currentData()
        subjects = self.store.list_subjects(curriculum=curr) if curr else []
        with QSignalBlocker(self.es_subj_filter):
            self.es_subj_filter.clear()
            self.es_subj_filter.addItem("All subjects", None)
            for s in subjects:
                self.es_subj_filter.addItem(f"{s.subject_code} — {s.subject_name}", s.subject_code)
            if previous:
                idx = self.es_subj_filter.findData(previous)
                if idx >= 0:
                    self.es_subj_filter.setCurrentIndex(idx)
        self._refresh_exam_syllabus()

    def _refresh_exam_syllabus(self) -> None:
        self._exam_syllabus = self.store.list_exam_syllabus(
            curriculum=self.es_curr_filter.currentData(),
            subject_code=self.es_subj_filter.currentData(),
        )
        self.es_table.setRowCount(len(self._exam_syllabus))
        for row, es in enumerate(self._exam_syllabus):
            self.es_table.setItem(row, 0, _cell(es.curriculum, Qt.AlignCenter))
            self.es_table.setItem(row, 1, _cell(es.subject_code))
            self.es_table.setItem(row, 2, _cell(es.semester, Qt.AlignCenter))
            self.es_table.setItem(row, 3, _cell(es.exam_name))
            self.es_table.setItem(row, 4, _cell(es.syllabus_scope))
            self.es_table.setItem(row, 5, _cell(es.lo_start, Qt.AlignCenter))
            self.es_table.setItem(row, 6, _cell(es.lo_end, Qt.AlignCenter))
            self.es_table.setItem(row, 7, _cell(es.chapter_numbers, Qt.AlignCenter))
            self.es_table.setItem(row, 8, _cell(es.topics_summary))
            self.es_table.setItem(row, 9, _cell(es.source_page, Qt.AlignCenter))

    # ------------------------------------------------------------------
    # CRUD Actions
    # ------------------------------------------------------------------
    def _selected(self, table: QTableWidget, items: list):
        row = table.currentRow()
        if 0 <= row < len(items):
            return items[row]
        return None

    def _notify_changed(self) -> None:
        self.refresh()
        self.data_changed.emit()

    def _add_curriculum(self) -> None:
        if _CurriculumDialog(self, self.store).exec() == QDialog.Accepted:
            self._notify_changed()

    def _edit_curriculum(self) -> None:
        rec = self._selected(self.curr_table, self._curriculums)
        if not rec:
            return
        if _CurriculumDialog(self, self.store, rec).exec() == QDialog.Accepted:
            self._notify_changed()

    def _delete_curriculum(self) -> None:
        rec = self._selected(self.curr_table, self._curriculums)
        if not rec:
            return
        reply = QMessageBox.question(
            self, "Delete curriculum", f"Delete curriculum '{rec.curriculum}'?"
        )
        if reply != QMessageBox.Yes:
            return
        try:
            self.store.delete_curriculum(rec.curriculum)
        except ValueError as exc:
            QMessageBox.warning(self, "Could not delete curriculum", str(exc))
            return
        self._notify_changed()

    def _add_subject(self) -> None:
        if not self._curriculums:
            QMessageBox.information(self, "Add curriculum first", "Create a curriculum before adding subjects.")
            return
        default_curr = self.subj_curr_filter.currentData() or self._curriculums[0].curriculum
        if _SubjectDialog(self, self.store, self._curriculum_names(), default_curr).exec() == QDialog.Accepted:
            self._notify_changed()

    def _edit_subject(self) -> None:
        rec = self._selected(self.subj_table, self._subjects)
        if not rec:
            return
        if _SubjectDialog(self, self.store, self._curriculum_names(), rec.curriculum, rec).exec() == QDialog.Accepted:
            self._notify_changed()

    def _delete_subject(self) -> None:
        rec = self._selected(self.subj_table, self._subjects)
        if not rec:
            return
        reply = QMessageBox.question(
            self, "Delete subject", f"Delete subject '{rec.subject_code}' ({rec.curriculum})?"
        )
        if reply != QMessageBox.Yes:
            return
        try:
            self.store.delete_subject(rec.curriculum, rec.subject_code)
        except ValueError as exc:
            QMessageBox.warning(self, "Could not delete subject", str(exc))
            return
        self._notify_changed()

    def _add_exam_type(self) -> None:
        if not self._curriculums:
            QMessageBox.information(self, "Add curriculum first", "Create a curriculum before adding exam types.")
            return
        default_curr = self.exam_curr_filter.currentData() or self._curriculums[0].curriculum
        if _ExamTypeDialog(self, self.store, self._curriculum_names(), default_curr).exec() == QDialog.Accepted:
            self._notify_changed()

    def _edit_exam_type(self) -> None:
        rec = self._selected(self.exam_table, self._exam_types)
        if not rec:
            return
        if _ExamTypeDialog(self, self.store, self._curriculum_names(), rec.curriculum, rec).exec() == QDialog.Accepted:
            self._notify_changed()

    def _delete_exam_type(self) -> None:
        rec = self._selected(self.exam_table, self._exam_types)
        if not rec:
            return
        reply = QMessageBox.question(
            self, "Delete exam type", f"Delete '{rec.exam_name}' (Sem {rec.semester}, {rec.curriculum})?"
        )
        if reply != QMessageBox.Yes:
            return
        try:
            self.store.delete_exam_type(rec.id)
        except ValueError as exc:
            QMessageBox.warning(self, "Could not delete exam type", str(exc))
            return
        self._notify_changed()

    def _add_topic(self) -> None:
        if not self._curriculums:
            QMessageBox.information(self, "Add curriculum first", "Create a curriculum before adding topics.")
            return
        default_curr = self.topic_curr_filter.currentData() or self._curriculums[0].curriculum
        default_subj = self.topic_subj_filter.currentData() or ""
        if _TopicDialog(self, self.store, self._curriculum_names(), default_curr, default_subj).exec() == QDialog.Accepted:
            self._notify_changed()

    def _edit_topic(self) -> None:
        rec = self._selected(self.topic_table, self._topics)
        if not rec:
            return
        if _TopicDialog(self, self.store, self._curriculum_names(), rec.curriculum, rec.subject_code, rec).exec() == QDialog.Accepted:
            self._notify_changed()

    def _delete_topic(self) -> None:
        rec = self._selected(self.topic_table, self._topics)
        if not rec:
            return
        reply = QMessageBox.question(
            self, "Delete topic", f"Delete topic '{rec.topic_index} — {rec.title[:50]}'?"
        )
        if reply != QMessageBox.Yes:
            return
        try:
            self.store.delete_topic(rec.id)
        except ValueError as exc:
            QMessageBox.warning(self, "Could not delete topic", str(exc))
            return
        self._notify_changed()

    def _add_exam_syllabus(self) -> None:
        if not self._curriculums:
            QMessageBox.information(self, "Add curriculum first", "Create a curriculum before adding exam syllabus.")
            return
        default_curr = self.es_curr_filter.currentData() or self._curriculums[0].curriculum
        default_subj = self.es_subj_filter.currentData() or ""
        if _ExamSyllabusDialog(self, self.store, self._curriculum_names(), default_curr, default_subj).exec() == QDialog.Accepted:
            self._notify_changed()

    def _edit_exam_syllabus(self) -> None:
        rec = self._selected(self.es_table, self._exam_syllabus)
        if not rec:
            return
        if _ExamSyllabusDialog(self, self.store, self._curriculum_names(), rec.curriculum, rec.subject_code, rec).exec() == QDialog.Accepted:
            self._notify_changed()

    def _delete_exam_syllabus(self) -> None:
        rec = self._selected(self.es_table, self._exam_syllabus)
        if not rec:
            return
        reply = QMessageBox.question(
            self, "Delete exam syllabus", f"Delete exam syllabus for '{rec.subject_code} — {rec.exam_name}'?"
        )
        if reply != QMessageBox.Yes:
            return
        try:
            self.store.delete_exam_syllabus(rec.id)
        except ValueError as exc:
            QMessageBox.warning(self, "Could not delete exam syllabus", str(exc))
            return
        self._notify_changed()
