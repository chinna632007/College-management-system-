"""Comprehensive unit tests for timetable validation and deterministic scheduling."""

from datetime import time
import unittest

from cms_timetable.models import (
    AcademicTerm,
    Cohort,
    Faculty,
    FacultyAvailability,
    FixedEvent,
    Room,
    ScheduledSession,
    SoftPreferences,
    Subject,
    TimeSlot,
)
from cms_timetable.scheduler import generate_timetable
from cms_timetable.validator import validate_inputs, validate_schedule


def _make_standard_slots(term_id: int = 1) -> tuple[TimeSlot, ...]:
    return (
        TimeSlot(1, term_id, 1, "P1", time(9, 0), time(10, 0)),
        TimeSlot(2, term_id, 2, "P2", time(10, 0), time(11, 0)),
        TimeSlot(3, term_id, 3, "Break", time(11, 0), time(11, 30), is_break=True),
        TimeSlot(4, term_id, 4, "P3", time(11, 30), time(12, 30)),
        TimeSlot(5, term_id, 5, "P4", time(12, 30), time(13, 30)),
    )


class TestTimetableScheduler(unittest.TestCase):
    def setUp(self) -> None:
        self.term = AcademicTerm(
            id=1,
            name="Fall 2026",
            academic_year="2026-27",
            semester="Fall",
            working_days=("Monday", "Tuesday", "Wednesday"),
        )
        self.slots = _make_standard_slots()
        self.rooms = (
            Room(1, "101", "Lecture 101", capacity=50, room_type="lecture"),
            Room(2, "LAB1", "CS Lab", capacity=40, room_type="lab", equipment=("computers",)),
        )
        self.cohorts = (
            Cohort(1, "CS-A", student_count=35, default_room_id=1),
            Cohort(2, "CS-B", student_count=35, default_room_id=1),
        )
        self.subjects = (
            Subject(1, "MATH101", "Mathematics", weekly_periods=3, session_length=1, required_room_type="lecture"),
            Subject(2, "CS101L", "CS Lab", weekly_periods=2, session_length=2, required_room_type="lab", required_equipment=("computers",)),
        )
        self.faculty = (
            Faculty(1, "F1", "Dr. Rao", max_periods_per_day=4, subject_ids=(1,)),
            Faculty(2, "F2", "Prof. Nair", max_periods_per_day=4, subject_ids=(2,)),
        )

    def test_valid_schedule_meets_exact_demand_and_lab_blocks(self) -> None:
        result = generate_timetable(
            self.term, self.slots, self.rooms, self.cohorts, self.subjects, self.faculty
        )
        self.assertEqual(result.status, "success")
        self.assertEqual(result.issues, ())

        # 2 cohorts * (3 math sessions + 1 two-period lab session) = 8 sessions
        self.assertEqual(len(result.sessions), 8)
        lab_sessions = [s for s in result.sessions if s.subject_id == 2]
        self.assertEqual(len(lab_sessions), 2)
        for ls in lab_sessions:
            self.assertEqual(len(ls.slot_ids), 2)
            # Must never span across the 11:00-11:30 break (slot 3)
            self.assertIn(ls.slot_ids, ((1, 2), (4, 5)))
            self.assertEqual(ls.room_id, 2)

    def test_determinism_for_identical_inputs(self) -> None:
        r1 = generate_timetable(self.term, self.slots, self.rooms, self.cohorts, self.subjects, self.faculty)
        r2 = generate_timetable(self.term, self.slots, self.rooms, self.cohorts, self.subjects, self.faculty)
        self.assertEqual(r1.status, "success")
        self.assertEqual(r1.sessions, r2.sessions)
        self.assertEqual(r1.soft_score, r2.soft_score)

    def test_respects_faculty_unavailability_and_load_limits(self) -> None:
        fac_with_unavail = (
            Faculty(
                1, "F1", "Dr. Rao", max_periods_per_day=3, max_periods_per_week=6, subject_ids=(1,),
                availabilities=(
                    FacultyAvailability(1, 1, "Monday", time(9, 0), time(12, 30), is_available=False),
                ),
            ),
            self.faculty[1],
        )
        result = generate_timetable(
            self.term, self.slots, self.rooms, self.cohorts, self.subjects, fac_with_unavail
        )
        self.assertEqual(result.status, "success")
        for s in result.sessions:
            if s.faculty_id == 1 and s.day == "Monday":
                self.assertGreaterEqual(s.start_time, time(12, 30))

    def test_respects_fixed_events_and_locked_sessions(self) -> None:
        fixed = (
            FixedEvent(1, 1, "Assembly", "Monday", time(9, 0), time(10, 0), cohort_id=1, is_locked=True),
        )
        locked = (
            ScheduledSession(
                cohort_id=1, subject_id=1, faculty_id=1, room_id=1,
                day="Tuesday", slot_ids=(1,), start_time=time(9, 0), end_time=time(10, 0),
                is_locked=True, source="manual",
            ),
        )
        result = generate_timetable(
            self.term, self.slots, self.rooms, self.cohorts, self.subjects, self.faculty,
            fixed_events=fixed, locked_sessions=locked,
        )
        self.assertEqual(result.status, "success")
        for s in result.sessions:
            if s.cohort_id == 1 and s.day == "Monday":
                self.assertNotEqual(s.start_time, time(9, 0))
        self.assertTrue(any(s.is_locked and s.day == "Tuesday" and s.cohort_id == 1 for s in result.sessions))

    def test_room_capacity_and_equipment_failure(self) -> None:
        small_rooms = (
            Room(1, "101", "Small Room", capacity=20, room_type="lecture"),
            Room(2, "LAB1", "CS Lab", capacity=40, room_type="lab", equipment=("computers",)),
        )
        issues = validate_inputs(self.term, self.slots, small_rooms, self.cohorts, self.subjects, self.faculty)
        self.assertTrue(any(i.category == "rooms" for i in issues))

    def test_proven_infeasible_when_faculty_load_too_tight(self) -> None:
        tight_faculty = (
            Faculty(1, "F1", "Dr. Rao", max_periods_per_day=1, max_periods_per_week=3, subject_ids=(1,)),
            self.faculty[1],
        )
        result = generate_timetable(
            self.term, self.slots, self.rooms, self.cohorts, self.subjects, tight_faculty
        )
        self.assertEqual(result.status, "proven_infeasible")
        self.assertTrue(len(result.unscheduled_requirements) > 0)

    def test_search_limit_reached(self) -> None:
        result = generate_timetable(
            self.term, self.slots, self.rooms, self.cohorts, self.subjects, self.faculty,
            max_attempts=1,
        )
        self.assertEqual(result.status, "search_limit_reached")

    def test_independent_validator_catches_corrupted_schedule(self) -> None:
        result = generate_timetable(
            self.term, self.slots, self.rooms, self.cohorts, self.subjects, self.faculty
        )
        self.assertEqual(result.status, "success")
        corrupted = list(result.sessions)
        # Corrupt first session to overlap second session's faculty/time
        s0 = corrupted[0]
        s1 = corrupted[1]
        corrupted[0] = ScheduledSession(
            cohort_id=s0.cohort_id,
            subject_id=s0.subject_id,
            faculty_id=s1.faculty_id,
            room_id=s1.room_id,
            day=s1.day,
            slot_ids=s1.slot_ids,
            start_time=s1.start_time,
            end_time=s1.end_time,
        )
        issues, _, _ = validate_schedule(
            corrupted, self.term, self.slots, self.rooms, self.cohorts, self.subjects, self.faculty
        )
        self.assertTrue(any(i.severity == "error" for i in issues))


if __name__ == "__main__":
    unittest.main()
