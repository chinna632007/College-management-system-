import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

from semester_marks.store import (
    StudentResult,
    SubjectMark,
    export_results_xlsx,
    map_student_marks,
    parse_results_text,
    subject_suffix,
)


class Subject:
    def __init__(self, code):
        self.code = code


class TestSemesterResultParsing(unittest.TestCase):
    def test_subject_suffix_matches_curriculum_code(self):
        self.assertEqual(subject_suffix("401"), "401")
        self.assertEqual(subject_suffix("CM-401"), "401")

    def test_parse_student_and_subject_marks(self):
        text = """DIPLOMA C-23
PIN 23010-CM-001
Name STUDENT ONE
Month & Year OCTOBER 2025
401 75 25 100 10 4 A P
402 60 20 80 8 3 B P
"""
        parsed = parse_results_text(text, "sample.pdf")
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0].pin, "23010-CM-001")
        self.assertEqual(parsed[0].name, "STUDENT ONE")
        self.assertEqual(parsed[0].subjects[0].total, 100.0)
        self.assertEqual(parsed[0].subjects[0].external, 75.0)
        self.assertEqual(parsed[0].subjects[0].internal, 25.0)

    def test_parse_subject_row_wrapped_across_lines(self):
        text = """DIPLOMA C-23
PIN 23010-CM-001
Name STUDENT ONE
Month & Year OCTOBER 2025
CM-401 75 25
100 10 4 A P
"""
        parsed = parse_results_text(text, "wrapped.pdf")
        self.assertEqual(len(parsed), 1)
        self.assertEqual(len(parsed[0].subjects), 1)
        self.assertEqual(parsed[0].subjects[0].paper_code, "CM-401")
        self.assertEqual(parsed[0].subjects[0].total, 100.0)

    def test_map_marks_by_subject_code_suffix(self):
        student = StudentResult(
            curriculum="C23", pin="23010-CM-001", name="STUDENT ONE",
            exam_session="OCT 2025",
            subjects=(SubjectMark("401", 75, 25, 100, "100"),),
        )
        rows, warnings = map_student_marks(
            [student], [Subject("CM-401"), Subject("CM-402")]
        )
        self.assertFalse(warnings)
        self.assertEqual(rows[0]["marks"]["CM-401"], 100.0)
        self.assertNotIn("CM-402", rows[0]["marks"])

    def test_export_creates_subject_code_columns(self):
        student = StudentResult(
            curriculum="C23", pin="23010-CM-001", name="STUDENT ONE",
            exam_session="OCT 2025",
            subjects=(SubjectMark("401", 75, 25, 100, "100"),),
        )
        subjects = [Subject("CM-401"), Subject("CM-402")]
        rows, _ = map_student_marks([student], subjects)
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "results.xlsx"
            export_results_xlsx(
                target, rows, subjects, "C23", 4, "Shift 1", "Regular"
            )
            workbook = load_workbook(target, read_only=True)
            sheet = workbook["Semester Results"]
            headers = [cell.value for cell in sheet[1]]
            values = [cell.value for cell in sheet[2]]
            self.assertIn("CM-401", headers)
            self.assertIn("CM-402", headers)
            self.assertEqual(values[headers.index("CM-401")], 100.0)
            self.assertEqual(values[headers.index("CM-401 External")], 75.0)
            self.assertEqual(values[headers.index("CM-401 Internal")], 25.0)
            self.assertEqual(values[headers.index("CM-402")], "")
            workbook.close()


if __name__ == "__main__":
    unittest.main()
