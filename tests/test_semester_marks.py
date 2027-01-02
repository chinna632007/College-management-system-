import unittest

from semester_marks.store import (
    StudentResult, SubjectMark, map_student_marks, parse_results_text, subject_suffix,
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

    def test_map_marks_by_subject_code_suffix(self):
        student = StudentResult(
            curriculum="C23", pin="23010-CM-001", name="STUDENT ONE",
            exam_session="OCT 2025",
            subjects=(SubjectMark("401", 75, 25, 100, "100"),),
        )
        rows, warnings = map_student_marks([student], [Subject("CM-401"), Subject("CM-402")])
        self.assertFalse(warnings)
        self.assertEqual(rows[0]["marks"]["CM-401"], 100.0)
        self.assertNotIn("CM-402", rows[0]["marks"])


if __name__ == "__main__":
    unittest.main()
