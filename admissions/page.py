"""Qt workspace for counselling, enrollment and later student movements."""
from datetime import date
import sqlite3

from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QFileDialog, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QTabBar, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)
from qt_app import _icon_badge, bind_row_context_menu, card, heading, make_button, SymbolComboBox
from . import excel
from .register import (FIRST, SECOND, SLIDE, TRANSFER, DETAINED, OUTCOMES, OCCUPIED,
                       PERSON, active_rows, database, records, save)

ALL = "All entries"
ACTIVE = "Enrolled"
COLUMNS = ("name", "origin", "stage", "outcome", "branch", "pin", "admitted", "ticket", "year",
           "semester", "rank", "category", "college", "notes")


def current_year():
    today = date.today()
    start = today.year - int(today.month < 6)
    return f"{start}-{str(start+1)[-2:]}"


def combo(items, title):
    box = SymbolComboBox()
    box.setAccessibleName(title)
    box.addItems(list(items))
    return box


def action(layout, title, callback, primary=False, icon_name=None):
    button = make_button(title, primary, icon_name=icon_name)
    button.clicked.connect(lambda checked=False: callback())
    layout.addWidget(button)
    return button


class EntryDialog(QDialog):
    def __init__(self, parent, stage, year, source=None, editing=False):
        super().__init__(parent)
        self.setWindowTitle("Edit admission" if editing else "Add step" if source else "Manual entry")
        self.resize(640, 510)
        self.entry = source["id"] if editing else None
        self.student = source["student"] if source else None
        self.saved_id = None
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.addWidget(heading(self.windowTitle(), "Student details are shared across the history. Each step keeps its own branch and outcome."))
        grid = QGridLayout()
        root.addLayout(grid)
        self.fields = {}
        stage_label = "Admission type" if not source else "Admission step"
        self.stage = combo(OUTCOMES, stage_label)
        self.stage.setCurrentText(stage)
        self.stage.setEnabled(not editing)
        self.outcome = combo([], "Status")
        self.fields.update(stage=self.stage, outcome=self.outcome)
        for i, key in enumerate(("stage", "outcome", "name", "ticket", "pin", "rank", "category",
                                 "year", "branch", "semester", "admitted", "college", "notes")):
            label = QLabel((stage_label if key == "stage" else excel.FIELDS[key]) + (" *" if key in ("name", "branch", "year") else ""))
            label.setObjectName("FieldLabel")
            if key not in self.fields:
                field = QLineEdit()
                field.setAccessibleName(excel.FIELDS[key])
                field.setPlaceholderText({"pin": "Add when issued", "admitted": "DD-MM-YYYY",
                    "branch": "e.g. EEE", "semester": "1 to 8", "ticket": "POLYCET hall ticket",
                    "rank": "POLYCET rank", "college": "Transfer college", "notes": "Order number or remarks"}.get(key, ""))
                self.fields[key] = field
            r, c = divmod(i, 2)
            grid.addWidget(label, r*2, c)
            grid.addWidget(self.fields[key], r*2+1, c, 1, 2 if key == "notes" else 1)
            label.setBuddy(self.fields[key])
        self.fields["year"].setText(year)
        self.stage.currentTextChanged.connect(self.change_stage)
        self.change_stage(stage)
        if source:
            for key, field in self.fields.items():
                if isinstance(field, QLineEdit) and (editing or key in PERSON + ("branch", "semester")):
                    field.setText(source[key])
            if editing:
                self.outcome.setCurrentText(source["outcome"])
        buttons = QHBoxLayout()
        buttons.addStretch()
        action(buttons, "Cancel", self.reject).setAutoDefault(False)
        action(buttons, "Save entry", self.submit, True).setDefault(True)
        root.addLayout(buttons)

    def change_stage(self, stage):
        self.outcome.clear()
        self.outcome.addItems(OUTCOMES[stage])
        self.fields["college"].setEnabled(stage == TRANSFER)
        self.fields["branch"].setToolTip("Destination branch" if stage == SLIDE else "Branch at this step")

    def submit(self):
        values = {key: field.text() if isinstance(field, QLineEdit) else field.currentText()
                  for key, field in self.fields.items()}
        if values["stage"] != TRANSFER:
            values["college"] = ""
        try:
            with database() as db:
                self.saved_id = save(db, values, student=self.student, entry=self.entry)
        except (ValueError, sqlite3.Error, OSError) as exc:
            QMessageBox.warning(self, "Check this entry", str(exc))
            return
        self.accept()


class AdmissionsPage(QWidget):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.visible = []
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 24, 32, 24)
        root.setSpacing(14)

        top = QHBoxLayout()
        top.addWidget(heading("Admissions", "Track reporting, branch changes and enrollment by academic year."), 1)
        self.manual = action(top, "Manual entry", self.new_student, True, "plus")
        self.manual.setToolTip("Add a student and choose their admission type")
        self.importer = action(top, "Import Excel", self.import_excel, False, "pdf")
        top.setAlignment(self.manual, Qt.AlignTop)
        top.setAlignment(self.importer, Qt.AlignTop)
        root.addLayout(top)

        metrics = QHBoxLayout()
        metrics.setSpacing(12)
        self.metrics = []
        for title, icon_name in (
            ("ENROLLED", "user-plus"),
            ("REPORTED", "check"),
            ("NOT REPORTED", "clock"),
            ("PENDING", "refresh"),
        ):
            stat_card, stat_box = card(self)
            stat_box.setContentsMargins(16, 12, 16, 12)
            row = QHBoxLayout()
            row.setSpacing(12)
            row.addWidget(_icon_badge(icon_name))
            text_col = QVBoxLayout()
            text_col.setSpacing(2)
            cap = QLabel(title)
            cap.setObjectName("Breadcrumb")
            val = QLabel("0")
            val.setObjectName("ModuleTitle")
            text_col.addWidget(cap)
            text_col.addWidget(val)
            row.addLayout(text_col, 1)
            stat_box.addLayout(row)
            metrics.addWidget(stat_card, 1)
            self.metrics.append(val)
        root.addLayout(metrics)

        panel, box = card(self)
        root.addWidget(panel, 1)
        self.tabs = QTabBar()
        self.tabs.setObjectName("AdmissionsTabs")
        self.tabs.setExpanding(False)
        self.tabs.setUsesScrollButtons(True)
        for title in (ALL, ACTIVE, *OUTCOMES):
            self.tabs.addTab(title)
        box.addWidget(self.tabs)
        filters = QHBoxLayout()
        filters.setSpacing(10)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search name, PIN, ticket or route…")
        filters.addWidget(self.search, 1)
        self.year = combo(["All years"], "Academic year")
        self.branch = combo(["All branches"], "Branch")
        self.status = combo(["All statuses"], "Outcome")
        for widget in (self.year, self.branch, self.status):
            widget.setMinimumWidth(130)
            filters.addWidget(widget)
            widget.currentTextChanged.connect(self.render)
        box.addLayout(filters)
        tools = QHBoxLayout()
        tools.setSpacing(8)
        row_hint = QLabel("Double-click to edit · Right-click a row for options")
        row_hint.setObjectName("Muted")
        tools.addWidget(row_hint, 0, Qt.AlignVCenter)
        tools.addStretch()
        self.template = action(tools, "Template", lambda: self.export(True), False, "document")
        action(tools, "Export Excel", self.export, False, "export")
        box.addLayout(tools)
        self.help = QLabel()
        self.help.setObjectName("EmptyHint")
        self.help.setWordWrap(True)
        box.addWidget(self.help)
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(["Step" if k == "stage" else excel.EXPORT_FIELDS[k] for k in COLUMNS])
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.horizontalHeader().setMinimumHeight(38)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setMinimumHeight(230)
        for i, width in enumerate((175, 158, 158, 148, 85, 145, 145, 130, 135, 96, 85, 110, 155, 230)):
            self.table.setColumnWidth(i, width)
        box.addWidget(self.table, 1)
        self.footer = QLabel()
        self.footer.setObjectName("Muted")
        box.addWidget(self.footer)
        self.search.textChanged.connect(self.render)
        self.tabs.currentChanged.connect(self.change_list)
        self.table.itemSelectionChanged.connect(self.selection)
        self.table.cellDoubleClicked.connect(lambda *_: self.edit_entry())
        bind_row_context_menu(self.table, self._row_menu_actions)
        self.change_list()

    @property
    def stage(self):
        return self.tabs.tabText(self.tabs.currentIndex())

    def change_list(self):
        statuses = OUTCOMES.get(self.stage, dict.fromkeys(v for group in OUTCOMES.values() for v in group))
        with QSignalBlocker(self.status):
            self.status.clear()
            self.status.addItems(["All statuses", *statuses])
        for button in (self.template, self.importer):
            button.setEnabled(self.stage in OUTCOMES)
        self.help.setText({
            ALL: "Use Manual entry for a new student. For a returning student, select their row and add a step.",
            ACTIVE: "One current seat per student. Joining second counselling alone does not release a seat.",
            FIRST: "Mark Reported or Not reported. Either student can continue to second counselling.",
            SECOND: "Use Add step from the first list for returning candidates. Participating keeps the earlier seat pending a decision.",
            SLIDE: "For a registered student, use Add step from Enrolled. Use Manual entry for a slide with no earlier record.",
            TRANSFER: "Record the direction and the other college. Outgoing students leave the enrolled list.",
            DETAINED: "Record detention and readmission separately to retain the original batch.",
        }.get(self.stage, "Enter a spot admission or import the list from Excel."))
        self.render()

    def refresh(self, focus=None):
        try:
            with database() as db:
                self.rows = records(db)
        except (sqlite3.Error, OSError) as exc:
            QMessageBox.warning(self, "Cannot load admissions", str(exc))
            return
        for key, field, label in (("year", self.year, "All years"), ("branch", self.branch, "All branches")):
            old = field.currentText()
            with QSignalBlocker(field):
                field.clear()
                field.addItems([label, *sorted({r[key] for r in self.rows}, reverse=key=="year")])
                field.setCurrentText(old)
        if focus:
            row = next(r for r in self.rows if r["id"] == focus)
            self.tabs.setCurrentIndex(list(OUTCOMES).index(row["stage"]) + 2)
            self.reset_filters()
        self.render()
        if focus:
            self.table.selectRow(self.visible.index(row))

    def reset_filters(self):
        for field in (self.year, self.branch, self.status):
            with QSignalBlocker(field):
                field.setCurrentIndex(0)
        self.search.clear()

    def render(self, *_):
        def scope(row):
            return all(not box.currentIndex() or row[key] == box.currentText()
                       for box, key in ((self.year, "year"), (self.branch, "branch")))
        entries = [r for r in self.rows if scope(r)]
        seats = [r for r in active_rows(self.rows) if scope(r)]
        counts = [("Enrolled", len(seats))] + [(s, sum(r["outcome"] == s for r in entries))
                                               for s in ("Reported", "Not reported", "Pending")]
        for widget, (title, count) in zip(self.metrics, counts):
            widget.setText(str(count))
            widget.setToolTip(f"{title}: Enrolled counts unique students. Reporting totals count entries across rounds for the selected year and branch.")
        term = self.search.text().strip().casefold()
        self.visible = [r for r in reversed(seats if self.stage == ACTIVE else entries)
                        if self.stage in (ALL, ACTIVE, r["stage"])
                        and (not self.status.currentIndex() or self.status.currentText() == r["outcome"])
                        and any(term in r[key].casefold() for key in ("name", "ticket", "pin", "origin", "stage"))]
        self.table.clearSelection()
        self.table.setRowCount(len(self.visible))
        for i, row in enumerate(self.visible):
            for j, key in enumerate(COLUMNS):
                text = row[key]
                if key == "admitted" and text:
                    text = date.fromisoformat(text).strftime("%d-%m-%Y")
                item = QTableWidgetItem(text or "—")
                if key == "outcome":
                    color = "#0E7C6B" if text in OCCUPIED else "#9A6700" if text in ("Pending", "Participating") else "#475569"
                    item.setForeground(QColor(color))
                self.table.setItem(i, j, item)
        self.footer.setText(f"{len(self.visible)} entries   ·   Double-click a row to edit" if self.visible
                            else "No matching entries. Clear filters, add a student or import a list.")
        self.selection()

    def selected(self):
        indexes = self.table.selectionModel().selectedRows()
        return self.visible[indexes[0].row()] if indexes else None

    def selection(self):
        return

    def _row_menu_actions(self, _row):
        row = self.selected()
        if not row:
            return []
        next_label = "Add 2nd counselling" if row["stage"] == FIRST else "Add step"
        return [
            ("Edit entry", "document", self.edit_entry),
            (next_label, "plus", self.add_step),
            ("History", "clock", self.show_history),
        ]

    def new_student(self):
        self.open_editor(self.stage if self.stage in OUTCOMES else FIRST)

    def edit_entry(self):
        row = self.selected()
        self.open_editor(row["stage"], row, True)

    def add_step(self):
        row = self.selected()
        stage = {FIRST: SECOND, DETAINED: DETAINED}.get(row["stage"], SLIDE)
        self.open_editor(stage, row)

    def open_editor(self, stage, source=None, editing=False):
        year = self.year.currentText() if self.year.currentIndex() else current_year()
        dialog = EntryDialog(self, stage, source["year"] if source else year, source, editing)
        if source and not editing and source["outcome"] == "Detained":
            dialog.outcome.setCurrentText("Readmitted")
        if dialog.exec():
            self.refresh(dialog.saved_id)

    def show_history(self):
        row = self.selected()
        lines = ["   ·   ".join(filter(None, (r["year"], r["stage"], r["branch"], r["outcome"],
                                               r["admitted"], r["college"], r["notes"])))
                 for r in self.rows if r["student"] == row["student"]]
        latest = next(r for r in reversed(self.rows) if r["student"] == row["student"])
        origin = latest["origin"] or "No confirmed admission recorded"
        QMessageBox.information(self, row["name"], "\n\n".join([f"Joined via · {origin}", *lines]))

    def export(self, template=False):
        title = self.stage + (" template" if template else "")
        path, _ = QFileDialog.getSaveFileName(self, title, title + ".xlsx", "Excel (*.xlsx)")
        if path:
            try:
                excel.write(path, [] if template else self.visible, self.stage if template else None)
            except Exception as exc:
                QMessageBox.warning(self, "Export failed", str(exc))
                return
            self.footer.setText(f"Saved {path}")

    def import_excel(self):
        path, _ = QFileDialog.getOpenFileName(self, self.stage, "", "Excel (*.xlsx)")
        if not path:
            return
        try:
            year = self.year.currentText() if self.year.currentIndex() else current_year()
            rows = excel.read(path, self.stage, year)
            with database() as db:
                counts = excel.import_rows(db, rows, preview=True)
            new, linked, skipped = counts
            message = (f"{self.stage}  ·  {len(rows)} rows\n\n{new} new students\n{linked} new steps for existing students"
                       f"\n{skipped} repeat entries skipped\n\nBlank academic years use {year}. Continue?")
            if QMessageBox.question(self, "Review import", message) != QMessageBox.Yes:
                return
            with database() as db:
                if excel.import_rows(db, rows) != counts:
                    raise ValueError("Records changed during preview. Please review the file again.")
        except Exception as exc:
            QMessageBox.warning(self, "Import cancelled", str(exc))
            return
        self.reset_filters()
        self.refresh()
        self.footer.setText(f"Saved {new + linked} entries   ·   {skipped} repeats skipped")
