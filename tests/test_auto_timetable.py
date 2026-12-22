"""Tests for conflict-free automatic timetable generation."""

import unittest

from timetable.auto_timetable import AssignedSubject, LUNCH_AFTER_PERIOD, generate_auto_schedule


class TestAutoTimetable(unittest.TestCase):
    def test_same_faculty_never_overlaps_across_semesters(self):
        # Teacher teaches Java in 4th sem AND Python in 5th sem + both labs.
        assignments = [
            AssignedSubject("C23", 4, "CM-404", "OOP through Java", False, "S001", "Anasuya"),
            AssignedSubject("C23", 5, "CM-505", "Python Programming", False, "S001", "Anasuya"),
            AssignedSubject("C23", 4, "CM-407", "Java Lab", True, "S001", "Anasuya"),
            AssignedSubject("C23", 5, "CM-507", "Python Lab", True, "S001", "Anasuya"),
        ]
        result = generate_auto_schedule(assignments)
        self.assertEqual(result.conflicts, [])

        # Verify zero faculty overlaps across different semesters.
        seen_faculty = set()
        seen_sem = set()
        for e in result.entries:
            fkey = (e.staff_id, e.day, e.period)
            skey = (e.curriculum, e.semester, e.day, e.period)
            self.assertNotIn(fkey, seen_faculty, f"Faculty overlap at {fkey}")
            self.assertNotIn(skey, seen_sem, f"Semester overlap at {skey}")
            seen_faculty.add(fkey)
            seen_sem.add(skey)

    def test_labs_are_three_consecutive_periods_not_crossing_lunch(self):
        assignments = [
            AssignedSubject("C23", 4, "CM-407", "Java Lab", True, "S001", "Anasuya"),
            AssignedSubject("C23", 4, "CM-406", "Web Lab", True, "S002", "Veerababu"),
        ]
        result = generate_auto_schedule(assignments)
        self.assertEqual(result.conflicts, [])

        by_subject: dict[str, list[tuple[str, int]]] = {}
        for e in result.entries:
            by_subject.setdefault(e.subject_code, []).append((e.day, e.period))

        for code, slots in by_subject.items():
            self.assertEqual(len(slots), 3, f"{code} should have 3 periods")
            days = {d for d, _ in slots}
            self.assertEqual(len(days), 1, f"{code} lab must be on a single day")
            periods = sorted(p for _, p in slots)
            self.assertEqual(periods[1] - periods[0], 1)
            self.assertEqual(periods[2] - periods[1], 1)
            self.assertFalse(
                min(periods) <= LUNCH_AFTER_PERIOD < max(periods),
                f"{code} lab must not cross lunch break",
            )

    def test_theory_uses_two_period_blocks_and_respects_max_per_day(self):
        assignments = [
            AssignedSubject("C23", 4, "CM-404", "OOP through Java", False, "S001", "Anasuya", max_periods_per_day=4),
        ]
        result = generate_auto_schedule(assignments)
        self.assertEqual(result.conflicts, [])
        self.assertEqual(len(result.entries), 4)
        by_day: dict[str, list[int]] = {}
        for e in result.entries:
            by_day.setdefault(e.day, []).append(e.period)
        for day, periods in by_day.items():
            periods.sort()
            self.assertLessEqual(len(periods), 4)
            # Two 2-period blocks placed cleanly.
            self.assertEqual(len(periods), 2, f"Expected 2-period block on {day}, got {periods}")
            self.assertEqual(periods[1] - periods[0], 1)

    def test_same_faculty_across_two_shifts_never_overlaps(self):
        assignments = [
            AssignedSubject("C23", 4, "CM-404", "OOP through Java", False, "S001", "Anasuya", weekly_periods=5, shift="1st Shift"),
            AssignedSubject("C23", 4, "CM-404", "OOP through Java", False, "S001", "Anasuya", weekly_periods=5, shift="2nd Shift"),
        ]
        result = generate_auto_schedule(assignments)
        self.assertEqual(result.conflicts, [])
        self.assertEqual(len(result.entries), 10)
        s1_slots = {(e.day, e.period) for e in result.entries if e.shift == "1st Shift"}
        s2_slots = {(e.day, e.period) for e in result.entries if e.shift == "2nd Shift"}
        self.assertEqual(len(s1_slots), 5)
        self.assertEqual(len(s2_slots), 5)
        self.assertEqual(s1_slots & s2_slots, set())

    def test_no_internal_gaps_in_morning_or_afternoon_sessions(self):
        assignments = [
            AssignedSubject("C23", 4, "CM-401", "Software Engineering", False, "S001", "Anasuya", weekly_periods=5),
            AssignedSubject("C23", 4, "CM-402", "Web Technologies", False, "S002", "Veerababu", weekly_periods=5),
            AssignedSubject("C23", 4, "CM-403", "CO & Microprocessors", False, "S003", "Pravalika", weekly_periods=5),
            AssignedSubject("C23", 4, "CM-404", "OOP through Java", False, "S004", "Pratyusha", weekly_periods=5),
            AssignedSubject("C23", 4, "CM-405", "CN & Cyber Security", False, "S005", "Kiran", weekly_periods=5),
        ]
        result = generate_auto_schedule(assignments)
        self.assertEqual(result.conflicts, [])
        by_day: dict[str, set[int]] = {}
        for e in result.entries:
            by_day.setdefault(e.day, set()).add(e.period)
        for day, periods in by_day.items():
            morning = sorted(p for p in periods if p <= LUNCH_AFTER_PERIOD)
            afternoon = sorted(p for p in periods if p > LUNCH_AFTER_PERIOD)
            if morning:
                self.assertEqual(morning, list(range(1, len(morning) + 1)), f"Gap in {day} morning: {morning}")
            if afternoon:
                self.assertEqual(
                    afternoon,
                    list(range(LUNCH_AFTER_PERIOD + 1, LUNCH_AFTER_PERIOD + 1 + len(afternoon))),
                    f"Gap in {day} afternoon: {afternoon}",
                )

    def test_activities_do_not_overlap_between_shifts(self):
        from timetable.auto_timetable import ACTIVITIES_STAFF_ID
        # Full 39-period Sem 5 across 2 shifts using enough faculty to avoid overload.
        raw = [
            ("CM-501", "IME", False, 5, "S01"),
            ("CM-502", "BDC", False, 5, "S02"),
            ("CM-503", "Android", False, 4, "S03"),
            ("CM-504", "IoT", False, 4, "S04"),
            ("CM-505", "Python", False, 5, "S05"),
            ("CM-506", "Android Lab", True, 4, "S06"),
            ("CM-507", "Python Lab", True, 3, "S07"),
            ("CM-508", "Life Skills", True, 3, "S08"),
            ("CM-509", "Project Work", True, 6, "S09"),
        ]
        assignments = [
            AssignedSubject("C23", 5, code, name, is_lab, sid, sid, 6, wp, shift)
            for code, name, is_lab, wp, sid in raw
            for shift in ("1st Shift", "2nd Shift")
        ]
        result = generate_auto_schedule(assignments)
        self.assertEqual(result.conflicts, [])
        s1_act = {(e.day, e.period) for e in result.entries if e.staff_id == ACTIVITIES_STAFF_ID and e.shift == "1st Shift"}
        s2_act = {(e.day, e.period) for e in result.entries if e.staff_id == ACTIVITIES_STAFF_ID and e.shift == "2nd Shift"}
        self.assertEqual(len(s1_act), 3)
        self.assertEqual(len(s2_act), 3)
        self.assertEqual(s1_act & s2_act, set())

    def test_sem5_only_generates_active_shift_and_preserves_other_data(self):
        import os
        import tempfile
        from contextlib import closing
        from attendance import AttendanceStore
        from db import ensure_master_tables, get_connection
        from datetime import date
        from timetable.auto_timetable import (
            rebuild_and_save_auto_timetable,
            shifts_for_semester,
            third_year_half_for_date,
        )

        # May 15 - Nov 14 -> H1 (Shift 1 IT / Shift 2 Sem 5)
        self.assertEqual(third_year_half_for_date(date(2026, 5, 14)), "H2")
        self.assertEqual(third_year_half_for_date(date(2026, 5, 15)), "H1")
        self.assertEqual(third_year_half_for_date(date(2026, 8, 1)), "H1")
        self.assertEqual(third_year_half_for_date(date(2026, 11, 14)), "H1")
        # Nov 15 - May 14 -> H2 (Shift 2 IT / Shift 1 Sem 5)
        self.assertEqual(third_year_half_for_date(date(2026, 11, 15)), "H2")
        self.assertEqual(third_year_half_for_date(date(2026, 12, 23)), "H2")

        self.assertEqual(shifts_for_semester(5, "H1"), ("2nd Shift",))
        self.assertEqual(shifts_for_semester(5, "H2"), ("1st Shift",))
        self.assertEqual(shifts_for_semester(4, "H1"), ("1st Shift", "2nd Shift"))
        self.assertEqual(shifts_for_semester(6, "H1"), ())

        with tempfile.TemporaryDirectory() as directory:
            prev = os.environ.get("DB_PATH")
            os.environ["DB_PATH"] = os.path.join(directory, "tt-half.db")
            try:
                ensure_master_tables()
                with closing(get_connection()) as conn:
                    conn.execute(
                        "CREATE TABLE IF NOT EXISTS faculty_subjects (staff_id TEXT, curriculum TEXT, subject_code TEXT, PRIMARY KEY (staff_id, curriculum, subject_code))"
                    )
                    conn.execute(
                        "INSERT OR IGNORE INTO subjects (curriculum, subject_code, subject_name, semester, course_name, programming_language, weekly_periods) VALUES ('C23', 'CM-505', 'Python Programming', 5, 'DCME', 'Python', 5)"
                    )
                    conn.execute(
                        "INSERT OR IGNORE INTO faculty_subjects VALUES ('S001', 'C23', 'CM-505')"
                    )
                    conn.commit()
                att = AttendanceStore()
                att.set_status("C23", 5, "1st Shift", "2026-12", "24010-CM-001", 1, "P")

                res_h1 = rebuild_and_save_auto_timetable("H1")
                self.assertEqual({e.shift for e in res_h1.entries}, {"2nd Shift"})
                # Inactive Shift 1 attendance data must remain untouched.
                pins, data = att.load_month("C23", 5, "1st Shift", "2026-12")
                self.assertEqual(pins, ["24010-CM-001"])
                self.assertEqual(data["24010-CM-001"], {1: "P"})

                res_h2 = rebuild_and_save_auto_timetable("H2")
                self.assertEqual({e.shift for e in res_h2.entries}, {"1st Shift"})
            finally:
                if prev is None:
                    os.environ.pop("DB_PATH", None)
                else:
                    os.environ["DB_PATH"] = prev


if __name__ == "__main__":
    unittest.main()
