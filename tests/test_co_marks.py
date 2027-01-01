"""Tests for CO Marks Entry storage, calculations, and UI."""

import os
import tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import unittest
from unittest.mock import patch
from PySide6.QtWidgets import QApplication

from co_marks import (
    COMarksStore,
    assignment_count_for_exam,
    co_options_for_exam,
    compute_student_totals,
    default_question_cos,
    parse_mark,
)
from main import CMSWindow
from qt_app import _COFormatDialog, _StudentMarksDialog, apply_theme, next_pin_number
from timetable.service import TimetableService


class TestCOMarksLogicAndStore(unittest.TestCase):
    def test_compute_student_totals_respects_or_pairs_and_cos(self):
        q_cos = default_question_cos()
        q_cos["1a"] = "CO1"
        q_cos["1b"] = "CO1"
        q_cos["2"] = "CO2"
        q_cos["6a"] = "CO3"
        q_cos["6b"] = "CO4"
        q_cos["7a"] = "CO5"
        q_cos["7b"] = "CO5"

        marks = {
            "1a": 1.0,
            "1b": 0.5,
            "2": 3.0,
            "6a": 6.0,
            "6b": 7.5,  # higher OR option -> CO4 gets 7.5, CO3 gets 0
            "7a": 8.0,
        }
        total, co_totals = compute_student_totals(q_cos, marks)
        self.assertEqual(total, 20.0)
        self.assertEqual(co_totals, {"CO1": 1.5, "CO2": 3.0, "CO4": 7.5, "CO5": 8.0})

    def test_next_pin_number_follows_pattern(self):
        self.assertEqual(next_pin_number("24010-CM-001"), "24010-CM-002")
        self.assertEqual(next_pin_number("24010-CM-009"), "24010-CM-010")
        self.assertEqual(next_pin_number("26010CS001"), "26010CS002")
        self.assertEqual(next_pin_number("26010CS099"), "26010CS100")
        self.assertEqual(next_pin_number("NO-DIGITS"), "")

    def test_parse_mark_validates_bounds(self):
        self.assertIsNone(parse_mark("", 3.0))
        self.assertEqual(parse_mark("2.5", 3.0), 2.5)
        with self.assertRaises(ValueError):
            parse_mark("4", 3.0)
        with self.assertRaises(ValueError):
            parse_mark("-1", 1.0)

    def test_store_roundtrip_per_exam_context(self):
        with tempfile.TemporaryDirectory() as directory:
            previous = os.environ.get("DB_PATH")
            os.environ["DB_PATH"] = os.path.join(directory, "co-test.db")
            try:
                store = COMarksStore()
                q_cos = default_question_cos()
                q_cos["1a"] = "CO2"
                q_cos["8b"] = "CO5"
                store.save_question_cos("2026-27", 4, "1st Shift", "CM-404", "Mid 1", q_cos)
                # CO format is shared across shifts for the same mid paper.
                self.assertTrue(store.has_co_format("2026-27", 4, "1st Shift", "CM-404", "Mid 1"))
                self.assertTrue(store.has_co_format("2026-27", 4, "2nd Shift", "CM-404", "Mid 1"))
                # A different mid paper still requires its own CO format.
                self.assertFalse(store.has_co_format("2026-27", 4, "1st Shift", "CM-404", "Mid 2"))
                self.assertFalse(store.has_co_format("2026-27", 4, "2nd Shift", "CM-404", "Mid 2"))
                store.upsert_student_marks(
                    "2026-27", 4, "1st Shift", "CM-404", "Mid 1",
                    "23001-CM-001", {"1a": 1.0, "8b": 7.0},
                    {"A1": 5.0, "A2": 4.0, "A3": 4.5},
                    ec1=4.0, ec2=5.0, update_ec=True,
                )

                loaded_cos, students = store.load_exam("2026-27", 4, "1st Shift", "CM-404", "Mid 1")
                self.assertEqual(loaded_cos["1a"], "CO2")
                self.assertEqual(loaded_cos["8b"], "CO5")
                self.assertEqual(len(students), 1)
                self.assertEqual(students[0].pin, "23001-CM-001")
                self.assertEqual(students[0].marks["8b"], 7.0)
                self.assertEqual(students[0].assignments["A1"], 5.0)
                self.assertEqual(students[0].ec1, 4.0)
                self.assertEqual(students[0].ec2, 5.0)

                recorded = store.list_recorded_exams()
                self.assertEqual(len(recorded), 1)
                self.assertEqual(recorded[0].student_count, 1)

                # EC1/EC2 are stored per exam and per student (not shared across papers).
                store.upsert_student_marks(
                    "2026-27", 4, "1st Shift", "CM-404", "Mid 2",
                    "23001-CM-001", {"1a": 1.0},
                )
                _, mid2_students = store.load_exam("2026-27", 4, "1st Shift", "CM-404", "Mid 2")
                self.assertIsNone(mid2_students[0].ec1)
                self.assertIsNone(mid2_students[0].ec2)

                # Deleting Mid 1 keeps Mid 2 intact.
                store.delete_student_marks("2026-27", 4, "1st Shift", "CM-404", "Mid 1", "23001-CM-001")
                _, remaining = store.load_exam("2026-27", 4, "1st Shift", "CM-404", "Mid 1")
                self.assertEqual(remaining, [])
            finally:
                if previous is None:
                    os.environ.pop("DB_PATH", None)
                else:
                    os.environ["DB_PATH"] = previous


class TestCOMarksEntryPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._db_directory = tempfile.TemporaryDirectory()
        cls._previous_db_path = os.environ.get("DB_PATH")
        os.environ["DB_PATH"] = os.path.join(cls._db_directory.name, "co-ui.db")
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

    def test_mid_exam_options_follow_subject_syllabus(self):
        self.window.navigate("co_entry")
        page = self.window.pages["co_entry"]

        page.semester.setCurrentIndex(page.semester.findData(1))
        page.subject.setCurrentIndex(page.subject.findData("CM-102"))
        sem1_mids = [page.mid_exam.itemText(i) for i in range(page.mid_exam.count())]
        self.assertEqual(sem1_mids, ["Mid 1", "Mid 2", "Mid 3"])
        page.mid_exam.setCurrentText("Mid 3")
        self.assertIn("From L.O. 4.1 to L.O. 5.7", page.syllabus_hint.text())

        page.semester.setCurrentIndex(page.semester.findData(4))
        page.subject.setCurrentIndex(page.subject.findData("CM-404"))
        sem4_mids = [page.mid_exam.itemText(i) for i in range(page.mid_exam.count())]
        self.assertEqual(sem4_mids, ["Mid 1", "Mid 2"])
        self.assertIn("From 1.1 to 3.6", page.syllabus_hint.text())

    def test_co_mapping_applies_to_all_students_and_persists(self):
        self.assertEqual(assignment_count_for_exam("CM-404", "Mid 1"), 3)
        self.assertEqual(assignment_count_for_exam("CM-102", "Mid 1"), 2)
        self.assertEqual(co_options_for_exam("CM-404", "Mid 1"), ("CO1", "CO2", "CO3"))
        self.assertEqual(co_options_for_exam("CM-404", "Mid 2"), ("CO3", "CO4", "CO5"))
        self.assertEqual(co_options_for_exam("CM-102", "Mid 1"), ("CO1", "CO2"))
        self.assertEqual(co_options_for_exam("CM-102", "Mid 3"), ("CO4", "CO5"))
        # Chapters above 6 (e.g. CM-101 Mid 3: 8, 9, 10) must never produce CO8/CO9/CO10.
        cm101_mid3 = co_options_for_exam("CM-101", "Mid 3")
        self.assertNotIn("CO10", cm101_mid3)
        self.assertNotIn("CO9", cm101_mid3)
        self.assertNotIn("CO8", cm101_mid3)
        self.assertTrue(all(co in ("CO1", "CO2", "CO3", "CO4", "CO5", "CO6") for co in cm101_mid3))
        # _COFormatDialog only shows the allowed COs passed in.
        restricted_dialog = _COFormatDialog(
            "CM-404 · Mid 1",
            default_question_cos(),
            None,
            allowed_cos=co_options_for_exam("CM-404", "Mid 1"),
        )
        items_1a = [
            restricted_dialog.selectors["1a"].itemText(i)
            for i in range(restricted_dialog.selectors["1a"].count())
        ]
        self.assertEqual(items_1a, ["CO1", "CO2", "CO3"])
        restricted_dialog.close()

        self.window.navigate("co_entry")
        page = self.window.pages["co_entry"]
        # Starts on the recorded mid papers list view.
        self.assertIs(page.view_stack.currentWidget(), page.list_view)

        page.open_add_co_entry()
        self.assertIs(page.view_stack.currentWidget(), page.entry_view)

        page.year.setCurrentText("2026-27")
        page.semester.setCurrentIndex(page.semester.findData(4))
        page.shift.setCurrentText("2nd Shift")
        page.subject.setCurrentIndex(page.subject.findData("CM-404"))
        page.mid_exam.setCurrentText("Mid 2")

        # Cannot add student before CO format is explicitly set.
        self.assertFalse(page._co_format_set)
        self.assertIn("not set yet", page.co_summary.text())
        with patch("qt_app.QMessageBox.warning") as mock_warn:
            page.add_student()
            mock_warn.assert_called_once()
        self.assertEqual(page.marks_table.rowCount(), 0)

        co_dialog = _COFormatDialog("CM-404 · Mid 2", page.current_question_cos(), page)
        co_dialog.selectors["1a"].setCurrentText("CO1")
        co_dialog.selectors["2"].setCurrentText("CO2")
        co_dialog.selectors["6a"].setCurrentText("CO3")
        page.apply_question_cos(co_dialog.question_cos())
        self.assertTrue(page._co_format_set)

        # Headers reflect the user's CO format for every student, with no Name column.
        self.assertEqual(page.marks_table.horizontalHeaderItem(0).text(), "PIN")
        self.assertIn("CO1", page.marks_table.horizontalHeaderItem(1).text())
        self.assertIn("CO2", page.marks_table.horizontalHeaderItem(5).text())
        self.assertIn("CO3", page.marks_table.horizontalHeaderItem(9).text())

        dialog = _StudentMarksDialog(
            "23001-CM-001",
            "CM-404 · Mid 2",
            page.current_question_cos(),
            page,
            assignment_count=3,
        )
        dialog.inputs["1a"].setText("1")
        dialog.inputs["2"].setText("3")
        dialog.inputs["6a"].setText("7")
        dialog.assignment_inputs["A1"].setText("5")
        dialog.assignment_inputs["A2"].setText("4")
        dialog.assignment_inputs["A3"].setText("4.5")
        dialog.ec1_input.setText("4")
        dialog.ec2_input.setText("5")
        # Submitting with missing questions must warn and keep dialog open.
        with patch("qt_app.QMessageBox.warning") as mock_warn:
            dialog._submit()
            mock_warn.assert_called_once()
        self.assertEqual(dialog.parsed_marks, {})
        for key in dialog.inputs:
            if not dialog.inputs[key].text().strip():
                dialog.inputs[key].setText("0")
        dialog._submit()
        self.assertEqual(dialog.parsed_marks["1a"], 1.0)
        self.assertEqual(dialog.parsed_marks["2"], 3.0)
        self.assertEqual(dialog.parsed_marks["6a"], 7.0)
        self.assertEqual(dialog.parsed_assignments, {"A1": 5.0, "A2": 4.0, "A3": 4.5})
        self.assertEqual(dialog.parsed_ec1, 4.0)
        self.assertEqual(dialog.parsed_ec2, 5.0)

        with (
            patch(
                "qt_app.QInputDialog.getText",
                return_value=("23001-CM-001", True),
            ),
            patch.object(
                page,
                "_prompt_student_marks",
                return_value=(
                    dialog.parsed_marks,
                    dialog.parsed_assignments,
                    dialog.parsed_ec1,
                    dialog.parsed_ec2,
                ),
            ),
        ):
            page.add_student()
        self.assertFalse(hasattr(page, "pin_input"))
        self.assertFalse(hasattr(page, "name_input"))
        self.assertEqual(page.marks_table.rowCount(), 1)

        self.assertEqual(page.marks_table.item(0, page._TOTAL_COL).text(), "11")
        all_headers = [
            page.marks_table.horizontalHeaderItem(c).text()
            for c in range(page._TOTAL_COL + 1, page.marks_table.columnCount())
        ]
        self.assertEqual(
            all_headers,
            ["A1\n/5", "A2\n/5", "A3\n/5", "EC1", "EC2"],
        )
        self.assertEqual(page.marks_table.item(0, page._assign_start_col()).text(), "5")
        self.assertEqual(page.marks_table.item(0, page._ec_start_col()).text(), "4")
        self.assertEqual(page.marks_table.item(0, page._ec_start_col() + 1).text(), "5")

        # Return to recorded list, verify paper appears, and re-open it.
        page.show_recorded_list()
        self.assertIs(page.view_stack.currentWidget(), page.list_view)
        self.assertEqual(page.recorded_table.rowCount(), 1)
        self.assertIn("CM-404", page.recorded_table.item(0, 3).text())
        self.assertEqual(page.recorded_table.item(0, 5).text(), "1")

        page.open_recorded_exam(0)
        self.assertIs(page.view_stack.currentWidget(), page.entry_view)
        self.assertEqual(page.marks_table.rowCount(), 1)
        self.assertIn("Existing record loaded", page.exam_status.text())

        # Switch to Mid 1 and back to Mid 2 to confirm persistence.
        page.mid_exam.setCurrentText("Mid 1")
        self.assertEqual(page.marks_table.rowCount(), 0)
        page.mid_exam.setCurrentText("Mid 2")
        self.assertEqual(page.marks_table.rowCount(), 1)
        self.assertEqual(page.marks_table.item(0, 0).text(), "23001-CM-001")
        self.assertEqual(page.marks_table.item(0, page._TOTAL_COL).text(), "11")


if __name__ == "__main__":
    unittest.main()
