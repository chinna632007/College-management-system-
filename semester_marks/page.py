"""Semester results import page for the Girls CMS branch."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
    QWidget, QHeaderView,
)

from question_paper import list_master_subjects
from .store import collect_pdf_files, export_results_xlsx, map_student_marks, parse_results_paths


class SemesterMarksPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.selected_paths: list[str] = []
        self.result_rows: list[dict[str, object]] = []
        self.subjects = []
        self._build_ui()
        self._load_catalog()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(30, 24, 30, 24)
        root.setSpacing(14)
        title = QLabel("Semester results")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "Upload SBTET result PDFs, extract subject-wise marks and export a curriculum-based Excel sheet."
        )
        subtitle.setObjectName("PageSubtitle")
        subtitle.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(subtitle)

        panel = QFrame()
        panel.setObjectName("Card")
        form = QGridLayout(panel)
        form.setContentsMargins(18, 16, 18, 16)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)
        self.curriculum_combo = QComboBox()
        self.semester_combo = QComboBox()
        self.shift_combo = QComboBox()
        self.exam_type_combo = QComboBox()
        for label, widget, row, col in [
            ("Curriculum", self.curriculum_combo, 0, 0),
            ("Semester", self.semester_combo, 0, 1),
            ("Shift", self.shift_combo, 0, 2),
            ("Exam Type", self.exam_type_combo, 0, 3),
        ]:
            caption = QLabel(label)
            caption.setObjectName("FieldLabel")
            form.addWidget(caption, row, col)
            form.addWidget(widget, row + 1, col)
        self.shift_combo.addItems(["Shift 1", "Shift 2"])
        self.exam_type_combo.addItems(["Regular", "Supplementary"])
        self.curriculum_combo.currentIndexChanged.connect(self._curriculum_changed)
        self.semester_combo.currentIndexChanged.connect(self._semester_changed)
        root.addWidget(panel)

        file_panel = QFrame()
        file_panel.setObjectName("Card")
        file_box = QVBoxLayout(file_panel)
        file_box.setContentsMargins(18, 16, 18, 16)
        file_box.setSpacing(10)
        file_heading = QLabel("Result PDF files")
        file_heading.setObjectName("CardTitle")
        file_box.addWidget(file_heading)
        actions = QHBoxLayout()
        self.pdf_button = QPushButton("Select PDF(s)")
        self.folder_button = QPushButton("Select folder")
        self.process_button = QPushButton("Extract marks")
        self.process_button.setProperty("primary", True)
        self.pdf_button.clicked.connect(self._select_pdfs)
        self.folder_button.clicked.connect(self._select_folder)
        self.process_button.clicked.connect(self._process_files)
        actions.addWidget(self.pdf_button)
        actions.addWidget(self.folder_button)
        actions.addWidget(self.process_button)
        actions.addStretch()
        file_box.addLayout(actions)
        self.files_label = QLabel("No PDF files selected.")
        self.files_label.setObjectName("Muted")
        self.files_label.setWordWrap(True)
        file_box.addWidget(self.files_label)
        root.addWidget(file_panel)

        result_panel = QFrame()
        result_panel.setObjectName("Card")
        result_box = QVBoxLayout(result_panel)
        result_box.setContentsMargins(18, 16, 18, 16)
        result_box.setSpacing(10)
        top = QHBoxLayout()
        result_title = QLabel("Extracted student marks")
        result_title.setObjectName("CardTitle")
        self.export_button = QPushButton("Export Excel (.xlsx)")
        self.export_button.setProperty("primary", True)
        self.export_button.setEnabled(False)
        self.export_button.clicked.connect(self._export_excel)
        top.addWidget(result_title)
        top.addStretch()
        top.addWidget(self.export_button)
        result_box.addLayout(top)
        self.status_label = QLabel("Select curriculum and semester, then choose result PDFs.")
        self.status_label.setObjectName("Muted")
        self.status_label.setWordWrap(True)
        result_box.addWidget(self.status_label)
        self.table = QTableWidget(0, 0)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        result_box.addWidget(self.table)
        root.addWidget(result_panel, 1)

    def _load_catalog(self):
        try:
            catalog = list_master_subjects()
        except Exception as exc:
            QMessageBox.critical(self, "Subject catalogue", f"Could not load curriculum subjects:\n{exc}")
            return
        self.catalog = tuple(catalog)
        curriculums = sorted({subject.curriculum for subject in catalog})
        self.curriculum_combo.clear()
        self.curriculum_combo.addItems(curriculums)
        self._curriculum_changed()

    def _curriculum_changed(self, *_):
        curriculum = self.curriculum_combo.currentText()
        semesters = sorted({
            subject.semester for subject in getattr(self, "catalog", ())
            if subject.curriculum == curriculum
        })
        self.semester_combo.blockSignals(True)
        self.semester_combo.clear()
        self.semester_combo.addItems([str(value) for value in semesters])
        self.semester_combo.blockSignals(False)
        self._semester_changed()

    def _clear_results(self):
        self.result_rows = []
        self.table.setRowCount(0)
        self.table.setColumnCount(0)
        self.export_button.setEnabled(False)
        self.status_label.clear()

    def _semester_changed(self, *_):
        self._clear_results()
        curriculum = self.curriculum_combo.currentText()
        try:
            semester = int(self.semester_combo.currentText())
        except ValueError:
            semester = 0
        self.subjects = [
            subject for subject in getattr(self, "catalog", ())
            if subject.curriculum == curriculum and subject.semester == semester
        ]
        self.status_label.setText(
            f"{len(self.subjects)} curriculum subjects selected. PDF marks will be matched using subject-code suffixes."
        )

    def _select_pdfs(self):
        files, _ = QFileDialog.getOpenFileNames(
            self, "Select student result PDFs", "", "PDF files (*.pdf *.PDF)"
        )
        if files:
            self.selected_paths = files
            self._update_file_label()

    def _select_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select folder containing result PDFs")
        if folder:
            self.selected_paths = [folder]
            self._update_file_label()

    def _update_file_label(self):
        count = len(collect_pdf_files(self.selected_paths))
        self.files_label.setText(
            f"{count} PDF file(s) selected:\n" + "\n".join(self.selected_paths)
        )
        self._clear_results()

    def _process_files(self):
        if not self.curriculum_combo.currentText() or not self.subjects:
            QMessageBox.warning(self, "Missing selection", "Select a curriculum and semester first.")
            return
        if not self.selected_paths:
            QMessageBox.warning(self, "No PDFs", "Select one or more PDFs or a folder first.")
            return
        self._clear_results()
        results, errors = parse_results_paths(self.selected_paths)
        if not results:
            detail = "\n".join(errors[:10]) or "No student result records were found."
            QMessageBox.warning(self, "No results extracted", detail)
            return
        selected_curriculum = self.curriculum_combo.currentText().upper().replace("-", "")
        mismatch = [
            result.pin for result in results
            if result.curriculum and result.curriculum.upper().replace("-", "") != selected_curriculum
        ]
        if mismatch:
            QMessageBox.warning(
                self, "Curriculum mismatch",
                "Some PDFs identify a different curriculum. Please check the selected curriculum. "
                "Example PINs: " + ", ".join(mismatch[:5]),
            )
            return
        self.result_rows, warnings = map_student_marks(results, self.subjects)
        headers = ["PIN", "Student Name"]
        for subject in self.subjects:
            headers.extend([
                f"{subject.code} External",
                f"{subject.code} Internal",
                f"{subject.code} Total",
            ])
        self.table.clear()
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setRowCount(len(self.result_rows))
        for row_index, row in enumerate(self.result_rows):
            values = [row["pin"], row["name"]]
            details = row.get("mark_details", {})
            for subject in self.subjects:
                detail = details.get(subject.code, {})
                values.extend([
                    detail.get("external", ""),
                    detail.get("internal", ""),
                    row["marks"].get(subject.code, ""),
                ])
            for column_index, value in enumerate(values):
                self.table.setItem(row_index, column_index, QTableWidgetItem("" if value is None else str(value)))
        self.export_button.setEnabled(bool(self.result_rows))
        summary = f"Extracted {len(self.result_rows)} student result(s), {len(self.subjects)} curriculum subject(s)."
        if errors:
            summary += f" {len(errors)} PDF(s) could not be parsed."
        if warnings:
            summary += f" {len(warnings)} subject-code match warning(s); unmatched marks are not placed in Excel."
        self.status_label.setText(summary)
        if errors or warnings:
            QMessageBox.warning(
                self, "Import completed with warnings",
                "\n".join((errors + warnings)[:12]),
            )

    def _export_excel(self):
        if not self.result_rows:
            QMessageBox.information(self, "Export Excel", "Extract results before exporting.")
            return
        default_name = (
            f"semester_{self.semester_combo.currentText()}_results.xlsx"
        )
        output, _ = QFileDialog.getSaveFileName(
            self, "Export semester results", default_name, "Excel workbook (*.xlsx)"
        )
        if not output:
            return
        if not output.lower().endswith(".xlsx"):
            output += ".xlsx"
        try:
            saved = export_results_xlsx(
                output,
                self.result_rows,
                self.subjects,
                self.curriculum_combo.currentText(),
                int(self.semester_combo.currentText()),
                self.shift_combo.currentText(),
                self.exam_type_combo.currentText(),
            )
        except Exception as exc:
            QMessageBox.critical(self, "Excel export failed", str(exc))
            return
        QMessageBox.information(self, "Excel exported", f"Saved results to:\n{saved}")
