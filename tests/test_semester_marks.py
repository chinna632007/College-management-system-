"""Tests for SBTET AP semester results PDF parsing and SQLite storage."""

import os
import tempfile
import unittest

from semester_marks import SemesterMarksStore, parse_results_text

SAMPLE_TEXT = """
STATE BOARD OF TECHNICAL EDUCATION &
TRAINING
ANDHRA PRADESH - MANGALAGIRI
DIPLOMA C23 MAR/APR 2026 EXAMINATION
RESULTS
PIN 24010-CM-001
Name APPANA NAGA CHAITANYA
Branch
Name DIPLOMA IN COMPUTER ENGINEERING
Paper External Internal Total Grade Points Credits Earned Grade SUB.Result
401 73 13 86 9 3.0 A P
402 71 18 89 9 3.0 A P
403 78 16 94 10 3.0 A+ P
404 79 17 96 10 3.0 A+ P
405 66 15 81 9 3.0 A P
406 59 34 93 10 1.5 A+ P
407 60 40 100 10 1.0 A+ P
408 55 38 93 10 1.0 A+ P
409 52 36 88 9 1.0 A P
Grand
Total 820
GPA 9.49
Result PASS
Month
& Year MAR/APR 2026
"""


class TestSemesterMarks(unittest.TestCase):
    def test_parse_single_sbtet_result_block(self):
        results = parse_results_text(SAMPLE_TEXT, source_file="4thsem marks.pdf")
        self.assertEqual(len(results), 1)
        r = results[0]
        self.assertEqual(r.curriculum, "C23")
        self.assertEqual(r.semester, 4)
        self.assertEqual(r.exam_session, "MAR/APR 2026")
        self.assertEqual(r.pin, "24010-CM-001")
        self.assertEqual(r.student_name, "APPANA NAGA CHAITANYA")
        self.assertEqual(r.branch_name, "DIPLOMA IN COMPUTER ENGINEERING")
        self.assertEqual(r.grand_total, 820.0)
        self.assertEqual(r.gpa, 9.49)
        self.assertEqual(r.result, "PASS")
        self.assertEqual(len(r.subjects), 9)
        self.assertEqual(r.subjects[6].paper_code, "407")
        self.assertEqual(r.subjects[6].total, 100.0)
        self.assertEqual(r.subjects[6].grade, "A+")

    def test_parse_multi_student_and_fail_absent(self):
        multi = SAMPLE_TEXT + """
PIN 24010-CM-002
Name SAMPLE STUDENT TWO
Branch
Name DIPLOMA IN COMPUTER ENGINEERING
Paper External Internal Total Grade Points Credits Earned Grade SUB.Result
401 AB 12 12 0 0.0 F F
402 45 15 60 6 3.0 C P
Grand
Total 72
GPA 0.00
Result FAIL
Month
& Year MAR/APR 2026
"""
        results = parse_results_text(multi)
        self.assertEqual(len(results), 2)
        s2 = results[1]
        self.assertEqual(s2.pin, "24010-CM-002")
        self.assertEqual(s2.student_name, "SAMPLE STUDENT TWO")
        self.assertEqual(s2.result, "FAIL")
        self.assertIsNone(s2.subjects[0].external)
        self.assertEqual(s2.subjects[0].sub_result, "F")

    def test_parse_supplementary_with_n_and_c26_pin(self):
        supply_text = """
DIPLOMA C26 MAR/APR 2027 EXAMINATION
RESULTS
PIN 26010CS001
Name SAMPLE C26 STUDENT
Branch
Name DIPLOMA IN COMPUTER ENGINEERING
Paper External Internal Total Grade Points Credits Earned Grade SUB.Result
101 30 8 38 4 3.5 D N
102 35 9 44 5 4.0 C N
103 16 7 23 0 0.0 F F
104 35 15 50 6 3.0 C+ P
Grand
Total 155
GPA
Result PROMOTED
Month
& Year MAR/APR 2027
"""
        results = parse_results_text(supply_text)
        self.assertEqual(len(results), 1)
        r = results[0]
        self.assertEqual(r.pin, "26010CS001")
        self.assertEqual(r.curriculum, "C26")
        self.assertEqual(r.semester, 1)
        self.assertEqual(r.exam_type, "Supplementary")
        self.assertEqual(r.result, "PROMOTED")
        self.assertIsNone(r.gpa)
        self.assertEqual(r.grand_total, 155.0)
        self.assertEqual([s.sub_result for s in r.subjects], ["N", "N", "F", "P"])


    def test_store_roundtrip_idempotent_upsert_and_delete(self):
        with tempfile.TemporaryDirectory() as directory:
            prev = os.environ.get("DB_PATH")
            os.environ["DB_PATH"] = os.path.join(directory, "sem-marks.db")
            try:
                store = SemesterMarksStore()
                parsed = parse_results_text(SAMPLE_TEXT, source_file="4thsem marks.pdf")
                self.assertEqual(store.upsert_results(parsed), 1)
                # Re-importing the same student updates cleanly without duplicating.
                self.assertEqual(store.upsert_results(parsed), 1)

                loaded = store.list_results(semester=4)
                self.assertEqual(len(loaded), 1)
                self.assertEqual(loaded[0].student_name, "APPANA NAGA CHAITANYA")
                self.assertEqual(len(loaded[0].subjects), 9)

                store.delete_result("C23", 4, "MAR/APR 2026", "24010-CM-001")
                self.assertEqual(store.list_results(), [])
            finally:
                if prev is None:
                    os.environ.pop("DB_PATH", None)
                else:
                    os.environ["DB_PATH"] = prev


if __name__ == "__main__":
    unittest.main()
