"""Smoke tests for the PySide6 application shell."""

import os
import tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import unittest
from unittest.mock import patch
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QFrame,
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

    def test_dashboard_is_initial_page(self):
        self.assertEqual(self.window.stack.currentIndex(), 0)
        self.assertIn("dashboard", self.window.pages)

    def test_navigation_switches_to_timetable_and_question_paper(self):
        self.window.navigate("timetable")
        self.assertEqual(self.window.stack.currentIndex(), 1)
        self.window.navigate("question_paper")
        self.assertEqual(self.window.stack.currentIndex(), 2)

    def test_all_modules_have_pages(self):
        self.assertEqual(len(self.window.pages), 8)

    def test_reports_page_shows_database_counts(self):
        reports = self.window.pages["reports"]
        self.assertEqual(len(reports._metric_labels), 8)
        self.assertTrue(reports.note.text().startswith("Student totals count distinct PINs"))

    def test_every_navigation_route_matches_its_stack_page(self):
        for expected_index, (key, _label, _icon_name) in enumerate(MODULES):
            with self.subTest(route=key):
                self.window.navigate(key)
                self.assertEqual(self.window.stack.currentIndex(), expected_index)
                self.assertTrue(self.window.nav_buttons[key].isChecked())

    def test_navigation_is_repositioned_above_the_workspace(self):
        layout = self.window.centralWidget().layout()
        self.assertEqual(layout.itemAt(0).widget().objectName(), "Sidebar")
        right_layout = layout.itemAt(1).widget().layout()
        self.assertEqual(
            [right_layout.itemAt(index).widget().objectName() for index in range(2)],
            ["Topbar", "WorkspaceStack"],
        )
        self.assertIsNotNone(self.window.findChild(QFrame, "Sidebar"))

    def test_navigation_and_primary_actions_have_icons(self):
        for key, label, _icon_name in MODULES:
            button = self.window.nav_buttons[key]
            self.assertEqual(button.text(), label)
            self.assertEqual(button.accessibleName(), label)
            self.assertFalse(button.icon().isNull())

        timetable_buttons = self.window.pages["timetable"].findChildren(QPushButton)
        self.assertTrue(
            any(
                button.accessibleName() == "Add faculty" and not button.icon().isNull()
                for button in timetable_buttons
            )
        )

    def test_timetable_keeps_faculty_and_subject_assignments_only(self):
        timetable = self.window.pages["timetable"]
        self.assertEqual(timetable.tabs.count(), 3)
        self.assertEqual(timetable.tabs.tabBar().minimumHeight(), 54)
        self.assertEqual(timetable.tabs.tabText(2), "Weekly Timetable")
        self.assertFalse(hasattr(timetable, "staff_email"))
        self.assertFalse(hasattr(timetable, "subject_periods"))
        self.assertIsInstance(timetable.staff_max, SymbolSpinBox)
        self.assertEqual(
            timetable.staff_max.buttonSymbols(),
            QAbstractSpinBox.ButtonSymbols.PlusMinus,
        )
        for combo in (
            timetable.assign_curriculum,
            timetable.assign_semester,
            timetable.assign_faculty,
        ):
            self.assertIsInstance(combo, SymbolComboBox)
        self.assertIn("QComboBox::down-arrow", self.app.styleSheet())
        self.assertIn("#28745e", self.app.styleSheet())
        self.assertEqual(
            timetable.palette().color(timetable.backgroundRole()).name(),
            "#f7f8f4",
        )

    def test_question_paper_filters_semesters_subjects_and_chapters(self):
        page = self.window.pages["question_paper"]
        curriculums = [page.curriculum.itemData(i) for i in range(page.curriculum.count())]
        self.assertEqual(curriculums, ["C20", "C23", "C26"])
        self.assertEqual(page.curriculum.currentData(), "C23")
        semesters = [page.semester.itemData(i) for i in range(1, page.semester.count())]
        self.assertEqual(semesters, [1, 3, 4, 5])
        self.assertEqual(page.semester.currentData(), 1)
        self.assertEqual(page.FIXED_DURATION, "1h 45 min")
        self.assertFalse(hasattr(page, "duration"))
        self.assertFalse(hasattr(page, "topic_choice"))
        self.assertFalse(hasattr(page, "added_topics"))
        self.assertFalse(hasattr(page, "add_custom_topic_button"))
        self.assertFalse(hasattr(page, "custom_topic_input"))

        first_semester_subjects = [
            page.subject.itemData(index)
            for index in range(1, page.subject.count())
        ]
        self.assertEqual(
            first_semester_subjects,
            [f"CM-{code}" for code in range(101, 112)],
        )
        page.subject.setCurrentIndex(page.subject.findData("CM-106"))
        self.assertEqual(page._selected_language, "C")
        self.assertIn("LANGUAGE: C", page.language_badge.text())
        page.subject.setCurrentIndex(page.subject.findData("CM-102"))
        sem1_exams = [page.exam.itemText(i) for i in range(page.exam.count())]
        self.assertEqual(sem1_exams, ["Mid 1", "Mid 2", "Mid 3"])
        page.exam.setCurrentText("Mid 3")
        self.assertIn("From L.O. 4.1 to L.O. 5.7", page.selected_syllabus.text())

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
        self.assertEqual(page._selected_language, "Java")
        self.assertIn("LANGUAGE: JAVA", page.language_badge.text())
        sem4_exams = [page.exam.itemText(i) for i in range(page.exam.count())]
        self.assertEqual(sem4_exams, ["Mid 1", "Mid 2"])
        page.exam.setCurrentText("Mid 1")
        self.assertIn("From 1.1 to 3.6", page.selected_syllabus.text())
        self.assertTrue(len(page._selected_topic_ids) > 0)

        self.assertIsInstance(page.preview, QTextBrowser)
        sample_paper = (
            "MID-TERM EXAMINATION\n"
            "Subject: OOP through Java\n"
            "Course / Class: DCME (C23) — 4th Semester — Mid 1\n"
            "Duration: 1h 45 min    Maximum Marks: 40\n"
            "Difficulty Level: Medium\n"
            "SECTION A (16 MARKS)\n"
            "1. Example question [1 mark]"
        )
        page._generated(sample_paper)
        self.assertEqual(page._paper_text, sample_paper)
        self.assertIn("SECTION A (16 MARKS)", page.preview.toPlainText())
        self.assertIn("#28745e", page.preview.toHtml())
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
        self.assertEqual(page._selected_language, "Python")
        self.assertIn("LANGUAGE: PYTHON", page.language_badge.text())

    def test_timetable_regenerate_preserves_selection(self):
        from qt_app import TimetablePage, _restore_combo_data

        page = TimetablePage()
        target_tuple = next(
            (page.tt_target.itemData(i) for i in range(page.tt_target.count())
             if page.tt_target.itemData(i) and page.tt_target.itemData(i)[1] == 5),
            None,
        )
        self.assertIsNotNone(target_tuple)
        self.assertTrue(_restore_combo_data(page.tt_target, tuple(target_tuple)))
        selected_text = page.tt_target.currentText()
        selected_data = page.tt_target.currentData()

        page._reload_tt_targets()
        self.assertEqual(page.tt_target.currentText(), selected_text)
        self.assertEqual(page.tt_target.currentData(), selected_data)

        with patch("qt_app.rebuild_and_save_auto_timetable") as mock_rebuild:
            mock_rebuild.return_value = type("R", (), {"entries": page._schedule_entries, "conflicts": []})()
            page._regenerate_timetable()
        self.assertEqual(page.tt_target.currentText(), selected_text)
        self.assertEqual(page.tt_target.currentData(), selected_data)

        page.refresh()
        self.assertEqual(page.tt_target.currentText(), selected_text)
        self.assertEqual(page.tt_target.currentData(), selected_data)

        # Also verify Faculty mode preserves selected faculty
        page.tt_view_mode.setCurrentText("Faculty")
        if page.tt_target.count() > 1:
            page.tt_target.setCurrentIndex(page.tt_target.count() - 1)
            fac_data = page.tt_target.currentData()
            page._reload_tt_targets()
            self.assertEqual(page.tt_target.currentData(), fac_data)


if __name__ == "__main__":
    unittest.main()
