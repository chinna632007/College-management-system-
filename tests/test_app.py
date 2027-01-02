"""Smoke tests for the PySide6 application shell."""

import os
import tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import unittest
from unittest.mock import patch
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QPushButton,
    QTextBrowser,
    QTableWidget,
)
from pypdf import PdfReader
from main import CMSWindow
from timetable.service import TimetableService
from qt_app import MODULES, SymbolComboBox, SymbolSpinBox, apply_theme


class TestCMSWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._db_directory = tempfile.TemporaryDirectory()
        cls._previous_db_path = os.environ.get("DB_PATH")
        os.environ["DB_PATH"] = os.path.join(
            cls._db_directory.name,
            "test-cms.db",
        )
        cls.app = QApplication.instance() or QApplication([])
        apply_theme(cls.app)

    @classmethod
    def tearDownClass(cls):
        if cls._previous_db_path is None:
            os.environ.pop("DB_PATH", None)
        else:
            os.environ["DB_PATH"] = cls._previous_db_path
        cls._db_directory.cleanup()

    def setUp(self):
        self.window = CMSWindow(TimetableService())

    def tearDown(self):
        self.window.close()

    def test_semester_change_invalidates_extracted_marks(self):
        from semester_marks.store import StudentResult, SubjectMark

        page = self.window.pages["semester_marks"]
        page.selected_paths = ["result.pdf"]
        student = StudentResult(
            page.curriculum_combo.currentText(), "23010-CM-001", "Student", "Oct",
            (SubjectMark(page.subjects[0].code, None, 0, None, "AB"),),
        )
        with patch("semester_marks.page.parse_results_paths", return_value=([student], [])):
            page._process_files()
        self.assertTrue(page.export_button.isEnabled())
        self.assertEqual(page.table.rowCount(), 1)
        self.assertEqual(page.table.item(0, 2).text(), "")
        self.assertEqual(page.table.item(0, 3).text(), "0")
        self.assertEqual(page.table.item(0, 4).text(), "AB")
        page.semester_combo.setCurrentIndex(1)
        self.assertFalse(page.export_button.isEnabled())
        self.assertEqual(page.result_rows, [])
        self.assertEqual(page.table.rowCount(), 0)

    def test_dashboard_is_initial_page(self):
        self.assertEqual(self.window.stack.currentIndex(), 0)
        self.assertIn("dashboard", self.window.pages)

    def test_navigation_switches_to_timetable_and_question_paper(self):
        self.window.navigate("timetable")
        self.assertEqual(self.window.stack.currentIndex(), 1)
        self.window.navigate("question_paper")
        self.assertEqual(self.window.stack.currentIndex(), 2)

    def test_all_modules_have_pages(self):
        self.assertEqual(len(self.window.pages), 7)

    def test_navigation_and_primary_actions_have_icons(self):
        for key, label, _icon_name in MODULES:
            button = self.window.nav_buttons[key]
            self.assertEqual(button.text(), label)
            self.assertEqual(button.accessibleName(), label)
            self.assertFalse(button.icon().isNull())

        timetable_buttons = self.window.pages["timetable"].findChildren(QPushButton)
        self.assertTrue(
            any(
                button.accessibleName() == "Add subject" and not button.icon().isNull()
                for button in timetable_buttons
            )
        )

    def test_timetable_spinboxes_show_plus_minus_and_dropdown_arrows(self):
        timetable = self.window.pages["timetable"]
        for spinbox in (
            timetable.subject_periods,
            timetable.subject_length,
            timetable.staff_max,
            timetable.periods,
            timetable.break_after,
        ):
            self.assertIsInstance(spinbox, SymbolSpinBox)
            self.assertEqual(
                spinbox.buttonSymbols(),
                QAbstractSpinBox.ButtonSymbols.PlusMinus,
            )
        self.assertIsInstance(timetable.subject_room, SymbolComboBox)
        self.assertIn("QComboBox::down-arrow", self.app.styleSheet())
        self.assertEqual(
            timetable.palette().color(timetable.backgroundRole()).name(),
            "#eef3f8",
        )

    def test_question_paper_filters_semesters_subjects_and_chapters(self):
        page = self.window.pages["question_paper"]
        self.assertEqual(page.semester.currentData(), 1)

        first_semester_subjects = [
            page.subject.itemData(index)
            for index in range(1, page.subject.count())
        ]
        self.assertEqual(
            first_semester_subjects,
            [f"CM-{code}" for code in range(101, 112)],
        )
        page.subject.setCurrentIndex(page.subject.findData("CM-106"))
        self.assertEqual(page.language.currentText(), "C")
        page.subject.setCurrentIndex(page.subject.findData("CM-102"))
        first_course_chapters = [
            page.topic_choice.itemText(index)
            for index in range(1, page.topic_choice.count())
        ]
        self.assertEqual(
            first_course_chapters,
            [
                "1. Algebra",
                "2. Trigonometry",
                "3. Co-ordinate Geometry",
                "4. Differential Calculus",
                "5. Applications of Derivatives",
            ],
        )
        self.assertNotIn(
            "Explain Relations and Functions – examples",
            first_course_chapters,
        )
        page.topic_choice.setCurrentIndex(1)
        page.add_selected_topic()
        page.topic_choice.setCurrentIndex(2)
        page.add_selected_topic()
        self.assertEqual(page.added_topics.item(0, 1).text(), "CO1")
        self.assertEqual(page.added_topics.item(1, 1).text(), "CO2")

        page.semester.setCurrentIndex(page.semester.findData(4))
        fourth_semester_subjects = [
            page.subject.itemData(index)
            for index in range(1, page.subject.count())
        ]
        self.assertEqual(
            fourth_semester_subjects,
            [f"CM-{code}" for code in range(401, 410)],
        )

        page.subject.setCurrentIndex(page.subject.findData("CM-404"))
        self.assertEqual(page.language.currentText(), "Java")
        chapter_labels = [
            page.topic_choice.itemText(index)
            for index in range(1, page.topic_choice.count())
        ]
        self.assertTrue(
            chapter_labels[0].startswith(
                "1. Object oriented programming concepts"
            )
        )
        self.assertFalse(any("| theory |" in label for label in chapter_labels))

        chapter_index = next(
            index
            for index in range(1, page.topic_choice.count())
            if page.topic_choice.itemText(index).startswith("1. ")
        )
        page.topic_choice.setCurrentIndex(chapter_index)
        page.add_selected_topic()
        selected_ids, selected_title, selected_co = page._added_topic_pairs[0]
        self.assertEqual(len(selected_ids), 1)
        self.assertEqual(selected_co, "CO1")
        self.assertIsInstance(page.added_topics, QTableWidget)
        self.assertFalse(page.added_topics.isHidden())
        self.assertEqual(page.added_topics.rowCount(), 1)
        self.assertEqual(page.added_topics.item(0, 0).text(), selected_title)
        self.assertEqual(page.added_topics.item(0, 1).text(), "CO1")
        self.assertEqual(page.added_topics.currentItem().text(), selected_title)
        self.assertTrue(page.remove_topic_button.isEnabled())
        self.assertFalse(hasattr(page, "add_custom_topic_button"))
        self.assertFalse(hasattr(page, "custom_topic_input"))

        second_chapter_index = next(
            index
            for index in range(1, page.topic_choice.count())
            if page.topic_choice.itemText(index).startswith("2. ")
        )
        page.topic_choice.setCurrentIndex(second_chapter_index)
        page.add_selected_topic()
        self.assertEqual(page.added_topics.rowCount(), 2)
        self.assertEqual(page.added_topics.item(1, 1).text(), "CO2")
        page.remove_selected_topic()
        self.assertEqual(page.added_topics.rowCount(), 1)
        self.assertEqual(page.added_topics.item(0, 0).text(), selected_title)

        self.assertIsInstance(page.preview, QTextBrowser)
        sample_paper = (
            "MID-TERM EXAMINATION\n"
            "Subject: OOP through Java\n"
            "Course / Class: DCME — 4th Semester\n"
            "Duration: 2 Hours    Maximum Marks: 40\n"
            "Difficulty Level: Medium\n"
            "SECTION A (16 MARKS)\n"
            "1. Example question [1 mark]"
        )
        page._generated(sample_paper)
        self.assertEqual(page._paper_text, sample_paper)
        self.assertIn("SECTION A (16 MARKS)", page.preview.toPlainText())
        self.assertIn("#3152d8", page.preview.toHtml())
        with tempfile.TemporaryDirectory() as directory:
            export_path = os.path.join(directory, "paper.txt")
            with (
                patch(
                    "qt_app.QFileDialog.getSaveFileName",
                    return_value=(export_path, "Text files (*.txt)"),
                ),
                patch("qt_app.QMessageBox.information"),
            ):
                page.export()
            with open(export_path, encoding="utf-8") as exported:
                self.assertEqual(exported.read(), sample_paper)

            pdf_path = os.path.join(directory, "paper.pdf")
            with (
                patch(
                    "qt_app.QFileDialog.getSaveFileName",
                    return_value=(pdf_path, "PDF files (*.pdf)"),
                ),
                patch("qt_app.QMessageBox.information"),
            ):
                page.export_pdf()
            reader = PdfReader(pdf_path)
            self.assertEqual(len(reader.pages), 1)
            pdf_page = reader.pages[0]
            self.assertGreater(float(pdf_page.mediabox.width), 590)
            self.assertGreater(float(pdf_page.mediabox.height), 830)
            self.assertGreater(len(pdf_page.get_contents().get_data()), 1000)

        page.semester.setCurrentIndex(page.semester.findData(5))
        page.subject.setCurrentIndex(page.subject.findData("CM-505"))
        self.assertEqual(page.language.currentText(), "Python")
        self.assertTrue(
            all(
                not page.topic_choice.itemText(index).startswith("1.1 — ")
                for index in range(1, page.topic_choice.count())
            )
        )


if __name__ == "__main__":
    unittest.main()
