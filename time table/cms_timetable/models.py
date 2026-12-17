"""Pure-Python domain models for college timetable scheduling."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import time


@dataclass(frozen=True)
class AcademicTerm:
    id: int
    name: str
    academic_year: str = ""
    semester: str = ""
    program: str = "DIPLOMA • CSE"
    shift: str = "I SHIFT"
    working_days: tuple[str, ...] = (
        "Monday",
        "Tuesday",
        "Wednesday",
        "Thursday",
        "Friday",
    )
    is_active: bool = True


@dataclass(frozen=True)
class Department:
    id: int
    code: str
    name: str


@dataclass(frozen=True)
class TimeSlot:
    id: int
    term_id: int
    slot_order: int
    label: str
    start_time: time
    end_time: time
    is_break: bool = False
    is_unavailable: bool = False

    @property
    def is_teachable(self) -> bool:
        return not self.is_break and not self.is_unavailable


@dataclass(frozen=True)
class Room:
    id: int
    room_number: str
    name: str
    capacity: int
    room_type: str = "lecture"
    equipment: tuple[str, ...] = ()
    is_active: bool = True


@dataclass(frozen=True)
class Cohort:
    id: int
    name: str
    department_id: int | None = None
    term_id: int | None = None
    grade_or_year: str = ""
    section: str = ""
    student_count: int = 40
    default_room_id: int | None = None
    is_active: bool = True


@dataclass(frozen=True)
class Subject:
    id: int
    code: str
    name: str
    department_id: int | None = None
    weekly_periods: int = 3
    session_length: int = 1
    required_room_type: str = "lecture"
    required_equipment: tuple[str, ...] = ()
    is_active: bool = True


@dataclass(frozen=True)
class FacultyAvailability:
    id: int
    faculty_id: int
    day: str
    start_time: time
    end_time: time
    is_available: bool = False


@dataclass(frozen=True)
class Faculty:
    id: int
    employee_id: str
    name: str
    email: str = ""
    department_id: int | None = None
    max_periods_per_day: int = 6
    max_periods_per_week: int | None = None
    subject_ids: tuple[int, ...] = ()
    availabilities: tuple[FacultyAvailability, ...] = ()
    is_active: bool = True


@dataclass(frozen=True)
class CohortSubjectRequirement:
    cohort_id: int
    subject_id: int
    weekly_periods: int
    preferred_room_id: int | None = None


@dataclass(frozen=True)
class FixedEvent:
    id: int
    term_id: int
    title: str
    day: str
    start_time: time
    end_time: time
    cohort_id: int | None = None
    faculty_id: int | None = None
    room_id: int | None = None
    subject_id: int | None = None
    is_locked: bool = True


@dataclass(frozen=True)
class SoftPreferences:
    """Configurable preference weights (never override hard constraints)."""

    spread_across_week: float = 3.0
    balance_daily_load: float = 2.0
    minimize_gaps: float = 2.0
    avoid_consecutive_limit: int = 2
    avoid_consecutive_weight: float = 1.5
    prefer_assigned_rooms: float = 1.5
    avoid_early_late_slots: float = 0.5
    preferred_slots: tuple[tuple[int, int, str, int], ...] = ()  # (cohort_id, subject_id, day, slot_id)


@dataclass(frozen=True)
class ScheduledSession:
    cohort_id: int
    subject_id: int | None
    faculty_id: int | None
    room_id: int | None
    day: str
    slot_ids: tuple[int, ...]
    start_time: time
    end_time: time
    is_locked: bool = False
    source: str = "generated"  # 'generated' | 'manual' | 'fixed'
    session_index: int = 0
    title: str = ""


@dataclass(frozen=True)
class ValidationIssue:
    severity: str  # 'error' | 'warning'
    category: str
    message: str
    entity: str = ""
    suggestion: str = ""


@dataclass(frozen=True)
class ScheduleResult:
    status: str  # 'success' | 'validation_error' | 'proven_infeasible' | 'search_limit_reached'
    sessions: tuple[ScheduledSession, ...] = ()
    soft_score: float = 0.0
    soft_breakdown: dict[str, float] = field(default_factory=dict)
    issues: tuple[ValidationIssue, ...] = ()
    unscheduled_requirements: tuple[str, ...] = ()
    suggestions: tuple[str, ...] = ()
    attempts: int = 0
    elapsed_seconds: float = 0.0
    schedule_id: int | None = None
    schedule_status: str = "draft"


@dataclass(frozen=True)
class SavedScheduleSummary:
    id: int
    term_id: int
    name: str
    status: str  # 'draft' | 'published'
    soft_score: float
    entry_count: int
    created_at: str
    updated_at: str
    published_at: str | None = None
