"""Python service for timetable validation, generation, and session storage.

By default everything lives in memory. Pass a store (see `cms_timetable.storage`)
to keep the setup data and saved schedules across restarts.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, time
import logging
from typing import Any, Protocol

from cms_timetable.models import (
    AcademicTerm,
    Cohort,
    CohortSubjectRequirement,
    Department,
    Faculty,
    FacultyAvailability,
    FixedEvent,
    Room,
    ScheduleResult,
    ScheduledSession,
    SavedScheduleSummary,
    SoftPreferences,
    Subject,
    TimeSlot,
    ValidationIssue,
)
from cms_timetable.scheduler import (
    DEFAULT_MAX_ATTEMPTS,
    DEFAULT_TIME_LIMIT_SECONDS,
    generate_timetable,
)
from cms_timetable.validator import validate_inputs, validate_schedule


logger = logging.getLogger(__name__)

# The generated timetable currently shown in the app is kept as a draft with this name.
CURRENT_TIMETABLE_NAME = "Current timetable"


@dataclass
class WorkspaceDataset:
    terms: tuple[AcademicTerm, ...]
    departments: tuple[Department, ...]
    time_slots: tuple[TimeSlot, ...]
    rooms: tuple[Room, ...]
    cohorts: tuple[Cohort, ...]
    subjects: tuple[Subject, ...]
    faculty: tuple[Faculty, ...]
    cohort_requirements: tuple[CohortSubjectRequirement, ...]
    fixed_events: tuple[FixedEvent, ...]
    schedules: tuple[SavedScheduleSummary, ...]


class TimetableStore(Protocol):
    """Where timetable data is saved. Writes must not block the caller."""

    def load_dataset(self) -> WorkspaceDataset | None: ...

    def save_dataset(self, dataset: WorkspaceDataset) -> None: ...

    def load_schedules(
        self,
    ) -> dict[int, tuple[SavedScheduleSummary, tuple[ScheduledSession, ...]]]: ...

    def save_schedule(
        self,
        summary: SavedScheduleSummary,
        sessions: tuple[ScheduledSession, ...],
    ) -> None: ...

    def flush(self, timeout: float = 10.0) -> bool: ...


def _current_academic_year(today: date | None = None) -> str:
    """Academic year label such as '2026-27' (the year is assumed to start in June)."""
    today = today or date.today()
    start_year = today.year if today.month >= 6 else today.year - 1
    return f"{start_year}-{str(start_year + 1)[-2:]}"


def _default_dataset() -> WorkspaceDataset:
    term = AcademicTerm(
        id=1,
        name="5TH SEMESTER",
        academic_year=_current_academic_year(),
        semester="5TH SEMESTER",
        program="DIPLOMA \u2022 CSE",
        shift="I SHIFT",
        working_days=("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"),
        is_active=True,
    )
    slots = (
        TimeSlot(1, 1, 1, "P1", time(9, 0), time(9, 50)),
        TimeSlot(2, 1, 2, "P2", time(9, 50), time(10, 40)),
        TimeSlot(3, 1, 3, "P3", time(10, 40), time(11, 30)),
        TimeSlot(4, 1, 4, "P4", time(11, 30), time(12, 20)),
        TimeSlot(5, 1, 5, "BRK", time(12, 20), time(13, 0), is_break=True),
        TimeSlot(6, 1, 6, "P5", time(13, 0), time(13, 50)),
        TimeSlot(7, 1, 7, "P6", time(13, 50), time(14, 40)),
        TimeSlot(8, 1, 8, "P7", time(14, 40), time(15, 30)),
    )
    rooms = (
        Room(1, "101", "Lecture Hall 101", capacity=60, room_type="lecture"),
        Room(2, "LAB1", "Computer Lab 1", capacity=60, room_type="lab", equipment=("computers",)),
    )
    cohorts = (
        Cohort(1, "CSE - 5th Sem", grade_or_year="5th Semester", section="A", student_count=50, default_room_id=1),
    )
    subjects = (
        Subject(1, "IOT", "IoT", weekly_periods=4, session_length=2, required_room_type="lecture"),
        Subject(2, "BDC", "Big Data & Cloud", weekly_periods=4, session_length=1, required_room_type="lecture"),
        Subject(3, "PYT", "Python", weekly_periods=4, session_length=1, required_room_type="lecture"),
        Subject(4, "AND", "Android", weekly_periods=4, session_length=2, required_room_type="lecture"),
        Subject(5, "IND", "Industrial Management", weekly_periods=4, session_length=2, required_room_type="lecture"),
        Subject(6, "LSK", "Life Skills", weekly_periods=3, session_length=1, required_room_type="lecture"),
        Subject(7, "ANL", "Android Lab", weekly_periods=3, session_length=3, required_room_type="lab", required_equipment=("computers",)),
        Subject(8, "PYL", "Python Lab", weekly_periods=3, session_length=3, required_room_type="lab", required_equipment=("computers",)),
        Subject(9, "PRJ", "Project Work", weekly_periods=3, session_length=3, required_room_type="lab", required_equipment=("computers",)),
    )
    faculty = (
        Faculty(1, "F001", "Prof. Pravallika", max_periods_per_day=5, subject_ids=(1, 5)),
        Faculty(2, "F002", "Prof. Swami", max_periods_per_day=5, subject_ids=(4, 7)),
        Faculty(3, "F003", "Prof. Anasuya", max_periods_per_day=5, subject_ids=(3, 8)),
        Faculty(4, "F004", "Prof. Veera Babu", max_periods_per_day=5, subject_ids=(2, 6, 9)),
    )
    return WorkspaceDataset(
        terms=(term,),
        departments=(Department(1, "CSE", "Computer Science & Engineering"),),
        time_slots=slots,
        rooms=rooms,
        cohorts=cohorts,
        subjects=subjects,
        faculty=faculty,
        cohort_requirements=(),
        fixed_events=(),
        schedules=(),
    )


class TimetableService:
    """Service boundary for validation, generation, and draft/published schedules."""

    def __init__(
        self,
        initial_dataset: WorkspaceDataset | None = None,
        store: TimetableStore | None = None,
    ) -> None:
        self._store = store
        self._ds = initial_dataset or _default_dataset()
        self._saved_schedules: dict[int, tuple[SavedScheduleSummary, tuple[ScheduledSession, ...]]] = {}
        self._next_schedule_id = 1
        if store is not None:
            self._restore_from_store(restore_dataset=initial_dataset is None)

    def _restore_from_store(self, restore_dataset: bool) -> None:
        """Load saved data once at startup.

        If the store cannot be read, run in memory only. Keeping the store on would
        let the first edit overwrite whatever is saved with the sample data.
        """
        assert self._store is not None
        try:
            saved_dataset = self._store.load_dataset() if restore_dataset else None
            schedules = self._store.load_schedules()
        except Exception:
            logger.exception(
                "Could not load timetable data from the store; changes will not be saved."
            )
            self._store = None
            return
        if saved_dataset is not None:
            self._ds = saved_dataset
        self._saved_schedules = dict(schedules)
        self._next_schedule_id = max(self._saved_schedules, default=0) + 1

    @property
    def _dataset(self) -> WorkspaceDataset:
        return self._ds

    @_dataset.setter
    def _dataset(self, value: WorkspaceDataset) -> None:
        # Every change to the setup data goes through here, so it is saved in one place.
        self._ds = value
        if self._store is not None:
            self._store.save_dataset(value)

    def _persist_schedule(self, schedule_id: int) -> None:
        if self._store is not None and schedule_id in self._saved_schedules:
            summary, sessions = self._saved_schedules[schedule_id]
            self._store.save_schedule(summary, sessions)

    def flush(self) -> None:
        """Wait for pending saves to finish (call before the app exits)."""
        if self._store is not None:
            self._store.flush()

    def load_workspace(self, term_id: int | None = None) -> WorkspaceDataset:
        summaries = tuple(
            summary
            for summary, _ in sorted(self._saved_schedules.values(), key=lambda item: item[0].id, reverse=True)
        )
        # Assign _ds directly: reloading the view must not trigger a save.
        self._ds = WorkspaceDataset(
            terms=self._ds.terms,
            departments=self._ds.departments,
            time_slots=self._ds.time_slots,
            rooms=self._ds.rooms,
            cohorts=self._ds.cohorts,
            subjects=self._ds.subjects,
            faculty=self._ds.faculty,
            cohort_requirements=self._ds.cohort_requirements,
            fixed_events=self._ds.fixed_events,
            schedules=summaries,
        )
        return self._ds

    def _select_term(self, dataset: WorkspaceDataset, term_id: int | None) -> AcademicTerm | None:
        if term_id is not None:
            for t in dataset.terms:
                if t.id == term_id:
                    return t
        return next((t for t in dataset.terms if t.is_active), dataset.terms[0] if dataset.terms else None)

    def validate_workspace(self, dataset: WorkspaceDataset, term_id: int | None = None) -> list[ValidationIssue]:
        term = self._select_term(dataset, term_id)
        term_slots = tuple(s for s in dataset.time_slots if term is None or s.term_id == term.id)
        term_events = tuple(e for e in dataset.fixed_events if term is None or e.term_id == term.id)
        return validate_inputs(
            term=term,
            time_slots=term_slots,
            rooms=dataset.rooms,
            cohorts=dataset.cohorts,
            subjects=dataset.subjects,
            faculty=dataset.faculty,
            cohort_requirements=dataset.cohort_requirements,
            fixed_events=term_events,
        )

    def generate_draft(
        self,
        dataset: WorkspaceDataset,
        term_id: int | None = None,
        locked_sessions: tuple[ScheduledSession, ...] = (),
        preferences: SoftPreferences | None = None,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
        time_limit_seconds: float = DEFAULT_TIME_LIMIT_SECONDS,
        random_seed: int | None = None,
    ) -> ScheduleResult:
        term = self._select_term(dataset, term_id)
        term_slots = tuple(s for s in dataset.time_slots if term is None or s.term_id == term.id)
        term_events = tuple(e for e in dataset.fixed_events if term is None or e.term_id == term.id)
        return generate_timetable(
            term=term,
            time_slots=term_slots,
            rooms=dataset.rooms,
            cohorts=dataset.cohorts,
            subjects=dataset.subjects,
            faculty=dataset.faculty,
            cohort_requirements=dataset.cohort_requirements,
            fixed_events=term_events,
            locked_sessions=locked_sessions,
            preferences=preferences,
            max_attempts=max_attempts,
            time_limit_seconds=time_limit_seconds,
            random_seed=random_seed,
        )

    def revalidate(
        self,
        dataset: WorkspaceDataset,
        sessions: tuple[ScheduledSession, ...] | list[ScheduledSession],
        term_id: int | None = None,
        preferences: SoftPreferences | None = None,
    ) -> tuple[list[ValidationIssue], float, dict[str, float]]:
        term = self._select_term(dataset, term_id)
        if term is None:
            return [ValidationIssue("error", "term", "No active academic term.")], 0.0, {}
        term_slots = tuple(s for s in dataset.time_slots if s.term_id == term.id)
        term_events = tuple(e for e in dataset.fixed_events if e.term_id == term.id)
        return validate_schedule(
            sessions=sessions,
            term=term,
            time_slots=term_slots,
            rooms=dataset.rooms,
            cohorts=dataset.cohorts,
            subjects=dataset.subjects,
            faculty=dataset.faculty,
            cohort_requirements=dataset.cohort_requirements,
            fixed_events=term_events,
            preferences=preferences,
        )

    def save_draft(
        self,
        term_id: int,
        name: str,
        sessions: tuple[ScheduledSession, ...],
        soft_score: float,
        settings: dict[str, Any] | None = None,
        schedule_id: int | None = None,
        overwrite_published: bool = False,
    ) -> int:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if schedule_id is not None and schedule_id in self._saved_schedules:
            existing, _ = self._saved_schedules[schedule_id]
            if existing.status == "published" and not overwrite_published:
                raise ValueError("Cannot overwrite a published schedule without explicit confirmation.")
            target_id = schedule_id
            created_at = existing.created_at
        else:
            target_id = self._next_schedule_id
            self._next_schedule_id += 1
            created_at = now

        summary = SavedScheduleSummary(
            id=target_id,
            term_id=term_id,
            name=name.strip(),
            status="draft",
            soft_score=soft_score,
            entry_count=len(sessions),
            created_at=created_at,
            updated_at=now,
            published_at=None,
        )
        self._saved_schedules[target_id] = (summary, tuple(sessions))
        self._persist_schedule(target_id)
        return target_id

    def publish_schedule(self, schedule_id: int) -> None:
        if schedule_id not in self._saved_schedules:
            raise ValueError(f"Schedule {schedule_id} not found.")
        summary, sessions = self._saved_schedules[schedule_id]
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        updated = SavedScheduleSummary(
            id=summary.id,
            term_id=summary.term_id,
            name=summary.name,
            status="published",
            soft_score=summary.soft_score,
            entry_count=summary.entry_count,
            created_at=summary.created_at,
            updated_at=now,
            published_at=now,
        )
        self._saved_schedules[schedule_id] = (updated, sessions)
        self._persist_schedule(schedule_id)

    def load_schedule(self, schedule_id: int) -> tuple[SavedScheduleSummary, tuple[ScheduledSession, ...]]:
        if schedule_id not in self._saved_schedules:
            raise ValueError(f"Schedule {schedule_id} not found.")
        return self._saved_schedules[schedule_id]

    # ------------------------------------------------------------------
    # The generated timetable that is currently shown in the app
    # ------------------------------------------------------------------
    def _current_timetable_id(self) -> int | None:
        for schedule_id, (summary, _) in self._saved_schedules.items():
            if summary.name == CURRENT_TIMETABLE_NAME:
                return schedule_id
        return None

    def save_current_timetable(self, sessions: list[ScheduledSession] | tuple[ScheduledSession, ...]) -> None:
        """Remember the timetable on screen (an empty list clears it)."""
        term_id = self._dataset.terms[0].id if self._dataset.terms else 1
        self.save_draft(
            term_id,
            CURRENT_TIMETABLE_NAME,
            tuple(sessions),
            0.0,
            schedule_id=self._current_timetable_id(),
        )

    def load_current_timetable(self) -> list[ScheduledSession]:
        schedule_id = self._current_timetable_id()
        if schedule_id is None:
            return []
        return list(self._saved_schedules[schedule_id][1])

    def create_standard_slots_for_term(self, term_id: int) -> None:
        """Replace only this term's slots with the standard P1-P7 + break layout."""
        other_slots = tuple(s for s in self._dataset.time_slots if s.term_id != term_id)
        base_id = max((s.id for s in other_slots), default=0)
        layout = (
            ("P1", time(9, 0), time(9, 50), False),
            ("P2", time(9, 50), time(10, 40), False),
            ("P3", time(10, 40), time(11, 30), False),
            ("P4", time(11, 30), time(12, 20), False),
            ("BRK", time(12, 20), time(13, 0), True),
            ("P5", time(13, 0), time(13, 50), False),
            ("P6", time(13, 50), time(14, 40), False),
            ("P7", time(14, 40), time(15, 30), False),
        )
        new_slots = tuple(
            TimeSlot(base_id + order, term_id, order, label, start, end, is_break=is_break)
            for order, (label, start, end, is_break) in enumerate(layout, start=1)
        )
        self._dataset = replace(
            self._dataset,
            time_slots=tuple(sorted(other_slots + new_slots, key=lambda s: (s.term_id, s.slot_order))),
        )

    # ------------------------------------------------------------------
    # Interactive CRUD for setup inputs
    # ------------------------------------------------------------------
    def _next_id(self, items: tuple[Any, ...]) -> int:
        return max((item.id for item in items), default=0) + 1

    def _detach_from_fixed_events(
        self,
        *,
        cohort_id: int | None = None,
        faculty_id: int | None = None,
        room_id: int | None = None,
        subject_id: int | None = None,
    ) -> tuple[FixedEvent, ...]:
        """Remove references to a deleted item from fixed events.

        An event that no longer targets any cohort, teacher or room would block
        nothing, so it is dropped instead of being left behind as a dead entry.
        """
        kept: list[FixedEvent] = []
        for event in self._dataset.fixed_events:
            changes: dict[str, None] = {}
            if cohort_id is not None and event.cohort_id == cohort_id:
                changes["cohort_id"] = None
            if faculty_id is not None and event.faculty_id == faculty_id:
                changes["faculty_id"] = None
            if room_id is not None and event.room_id == room_id:
                changes["room_id"] = None
            if subject_id is not None and event.subject_id == subject_id:
                changes["subject_id"] = None
            if changes:
                event = replace(event, **changes)
                touched_target = any(key != "subject_id" for key in changes)
                has_target = (
                    event.cohort_id is not None
                    or event.faculty_id is not None
                    or event.room_id is not None
                )
                if touched_target and not has_target:
                    continue
            kept.append(event)
        return tuple(kept)

    def update_term(
        self,
        name: str,
        academic_year: str,
        semester: str,
        working_days: tuple[str, ...],
        program: str = "DIPLOMA \u2022 CSE",
        shift: str = "I SHIFT",
    ) -> AcademicTerm:
        if self._dataset.terms:
            old = self._dataset.terms[0]
            updated = replace(
                old,
                name=name.strip() or old.name,
                academic_year=academic_year.strip(),
                semester=semester.strip() or old.semester,
                program=program.strip() or old.program,
                shift=shift.strip() or old.shift,
                working_days=working_days,
            )
            self._dataset = replace(self._dataset, terms=(updated,) + self._dataset.terms[1:])
            return updated
        term = AcademicTerm(
            id=1,
            name=name.strip() or "5TH SEMESTER",
            academic_year=academic_year.strip(),
            semester=semester.strip() or "5TH SEMESTER",
            program=program.strip() or "DIPLOMA \u2022 CSE",
            shift=shift.strip() or "I SHIFT",
            working_days=working_days,
        )
        self._dataset = replace(self._dataset, terms=(term,))
        return term

    def add_time_slot(self, term_id: int, label: str, start_time: time, end_time: time, is_break: bool = False) -> TimeSlot:
        if end_time <= start_time:
            raise ValueError("End time must be after start time.")
        new_id = self._next_id(self._dataset.time_slots)
        next_order = max((s.slot_order for s in self._dataset.time_slots if s.term_id == term_id), default=0) + 1
        slot = TimeSlot(
            id=new_id,
            term_id=term_id,
            slot_order=next_order,
            label=label.strip(),
            start_time=start_time,
            end_time=end_time,
            is_break=is_break,
        )
        slots = tuple(sorted(self._dataset.time_slots + (slot,), key=lambda s: s.slot_order))
        self._dataset = replace(self._dataset, time_slots=slots)
        return slot

    def delete_time_slot(self, slot_id: int) -> None:
        self._dataset = replace(
            self._dataset,
            time_slots=tuple(s for s in self._dataset.time_slots if s.id != slot_id),
        )

    def update_time_slot_by_id(
        self,
        slot_id: int,
        label: str,
        start_time: time,
        end_time: time,
        is_break: bool = False,
    ) -> TimeSlot:
        if end_time <= start_time:
            raise ValueError("End time must be after start time.")
        updated_slot: TimeSlot | None = None
        new_slots = []
        for s in self._dataset.time_slots:
            if s.id == slot_id:
                updated_slot = replace(
                    s,
                    label=label.strip() or s.label,
                    start_time=start_time,
                    end_time=end_time,
                    is_break=is_break,
                )
                new_slots.append(updated_slot)
            else:
                new_slots.append(s)
        if updated_slot is None:
            raise ValueError(f"Time slot {slot_id} not found.")
        self._dataset = replace(self._dataset, time_slots=tuple(sorted(new_slots, key=lambda x: x.slot_order)))
        return updated_slot

    def upsert_room(
        self,
        room_number: str,
        name: str,
        capacity: int,
        room_type: str = "lecture",
        equipment: tuple[str, ...] = (),
    ) -> Room:
        num = room_number.strip()
        if not num:
            raise ValueError("Room number is required.")
        if capacity < 1:
            raise ValueError("Room capacity must be at least 1.")
        existing = next((r for r in self._dataset.rooms if r.room_number.casefold() == num.casefold()), None)
        if existing:
            updated = replace(existing, name=name.strip() or num, capacity=capacity, room_type=room_type.strip() or "lecture", equipment=equipment)
            self._dataset = replace(self._dataset, rooms=tuple(updated if r.id == existing.id else r for r in self._dataset.rooms))
            return updated
        room = Room(id=self._next_id(self._dataset.rooms), room_number=num, name=name.strip() or num, capacity=capacity, room_type=room_type.strip() or "lecture", equipment=equipment)
        self._dataset = replace(self._dataset, rooms=self._dataset.rooms + (room,))
        return room

    def delete_room(self, room_id: int) -> None:
        self._dataset = replace(
            self._dataset,
            rooms=tuple(r for r in self._dataset.rooms if r.id != room_id),
            cohorts=tuple(
                replace(c, default_room_id=None) if c.default_room_id == room_id else c
                for c in self._dataset.cohorts
            ),
            cohort_requirements=tuple(
                replace(req, preferred_room_id=None) if req.preferred_room_id == room_id else req
                for req in self._dataset.cohort_requirements
            ),
            fixed_events=self._detach_from_fixed_events(room_id=room_id),
        )

    def upsert_cohort(
        self,
        name: str,
        grade_or_year: str = "",
        section: str = "",
        student_count: int = 40,
        default_room_id: int | None = None,
    ) -> Cohort:
        cname = name.strip()
        if not cname:
            raise ValueError("Class/Cohort name is required.")
        if student_count < 1:
            raise ValueError("Student count must be at least 1.")
        existing = next((c for c in self._dataset.cohorts if c.name.casefold() == cname.casefold()), None)
        if existing:
            updated = replace(existing, grade_or_year=grade_or_year.strip(), section=section.strip(), student_count=student_count, default_room_id=default_room_id)
            self._dataset = replace(self._dataset, cohorts=tuple(updated if c.id == existing.id else c for c in self._dataset.cohorts))
            return updated
        cohort = Cohort(id=self._next_id(self._dataset.cohorts), name=cname, grade_or_year=grade_or_year.strip(), section=section.strip(), student_count=student_count, default_room_id=default_room_id)
        self._dataset = replace(self._dataset, cohorts=self._dataset.cohorts + (cohort,))
        return cohort

    def delete_cohort(self, cohort_id: int) -> None:
        self._dataset = replace(
            self._dataset,
            cohorts=tuple(c for c in self._dataset.cohorts if c.id != cohort_id),
            cohort_requirements=tuple(
                req for req in self._dataset.cohort_requirements if req.cohort_id != cohort_id
            ),
            fixed_events=self._detach_from_fixed_events(cohort_id=cohort_id),
        )

    def upsert_subject(
        self,
        code: str,
        name: str,
        weekly_periods: int,
        session_length: int = 1,
        required_room_type: str = "lecture",
        required_equipment: tuple[str, ...] = (),
    ) -> Subject:
        scode = code.strip()
        sname = name.strip()
        if not scode or not sname:
            raise ValueError("Subject code and name are required.")
        if weekly_periods < 1 or session_length < 1:
            raise ValueError("Weekly periods and session length must be >= 1.")
        if weekly_periods % session_length != 0:
            raise ValueError("Weekly periods must be divisible by session length.")
        existing = next((s for s in self._dataset.subjects if s.code.casefold() == scode.casefold()), None)
        if existing:
            updated = replace(
                existing,
                name=sname,
                weekly_periods=weekly_periods,
                session_length=session_length,
                required_room_type=required_room_type.strip() or "lecture",
                required_equipment=required_equipment,
            )
            self._dataset = replace(self._dataset, subjects=tuple(updated if s.id == existing.id else s for s in self._dataset.subjects))
            return updated
        subj = Subject(
            id=self._next_id(self._dataset.subjects),
            code=scode,
            name=sname,
            weekly_periods=weekly_periods,
            session_length=session_length,
            required_room_type=required_room_type.strip() or "lecture",
            required_equipment=required_equipment,
        )
        self._dataset = replace(self._dataset, subjects=self._dataset.subjects + (subj,))
        return subj

    def delete_subject(self, subject_id: int) -> None:
        self._dataset = replace(
            self._dataset,
            subjects=tuple(s for s in self._dataset.subjects if s.id != subject_id),
            faculty=tuple(
                replace(f, subject_ids=tuple(sid for sid in f.subject_ids if sid != subject_id))
                for f in self._dataset.faculty
            ),
            cohort_requirements=tuple(
                req for req in self._dataset.cohort_requirements if req.subject_id != subject_id
            ),
            fixed_events=self._detach_from_fixed_events(subject_id=subject_id),
        )

    def update_subject_by_id(
        self,
        subject_id: int,
        name: str,
        weekly_periods: int,
        session_length: int = 1,
        required_room_type: str = "lecture",
        required_equipment: tuple[str, ...] = (),
    ) -> Subject:
        sname = name.strip()
        if not sname:
            raise ValueError("Subject name is required.")
        if weekly_periods < 1 or session_length < 1:
            raise ValueError("Weekly periods and session length must be >= 1.")
        if weekly_periods % session_length != 0:
            raise ValueError("Weekly periods must be divisible by session length.")
        updated_subj: Subject | None = None
        new_subjects = []
        for s in self._dataset.subjects:
            if s.id == subject_id:
                updated_subj = replace(
                    s,
                    name=sname,
                    weekly_periods=weekly_periods,
                    session_length=session_length,
                    required_room_type=required_room_type.strip() or "lecture",
                    required_equipment=required_equipment,
                )
                new_subjects.append(updated_subj)
            else:
                new_subjects.append(s)
        if updated_subj is None:
            raise ValueError(f"Subject {subject_id} not found.")
        self._dataset = replace(self._dataset, subjects=tuple(new_subjects))
        return updated_subj

    def upsert_faculty(
        self,
        employee_id: str,
        name: str,
        max_periods_per_day: int,
        max_periods_per_week: int | None,
        subject_ids: tuple[int, ...],
        email: str = "",
    ) -> Faculty:
        eid = employee_id.strip()
        fname = name.strip()
        if not eid or not fname:
            raise ValueError("Staff ID and name are required.")
        if max_periods_per_day < 1:
            raise ValueError("Max periods/day must be >= 1.")
        existing = next((f for f in self._dataset.faculty if f.employee_id.casefold() == eid.casefold()), None)
        if existing:
            updated = replace(
                existing,
                name=fname,
                email=email.strip(),
                max_periods_per_day=max_periods_per_day,
                max_periods_per_week=max_periods_per_week,
                subject_ids=tuple(sorted(set(subject_ids))),
            )
            self._dataset = replace(self._dataset, faculty=tuple(updated if f.id == existing.id else f for f in self._dataset.faculty))
            return updated
        fac = Faculty(
            id=self._next_id(self._dataset.faculty),
            employee_id=eid,
            name=fname,
            email=email.strip(),
            max_periods_per_day=max_periods_per_day,
            max_periods_per_week=max_periods_per_week,
            subject_ids=tuple(sorted(set(subject_ids))),
        )
        self._dataset = replace(self._dataset, faculty=self._dataset.faculty + (fac,))
        return fac

    def delete_faculty(self, faculty_id: int) -> None:
        self._dataset = replace(
            self._dataset,
            faculty=tuple(f for f in self._dataset.faculty if f.id != faculty_id),
            fixed_events=self._detach_from_fixed_events(faculty_id=faculty_id),
        )

    def update_faculty_by_id(
        self,
        faculty_id: int,
        name: str,
        max_periods_per_day: int,
        subject_ids: tuple[int, ...],
    ) -> Faculty:
        fname = name.strip()
        if not fname:
            raise ValueError("Teacher name is required.")
        if max_periods_per_day < 1:
            raise ValueError("Max periods/day must be >= 1.")
        updated_fac: Faculty | None = None
        new_faculty = []
        for f in self._dataset.faculty:
            if f.id == faculty_id:
                updated_fac = replace(
                    f,
                    name=fname,
                    max_periods_per_day=max_periods_per_day,
                    subject_ids=tuple(sorted(set(subject_ids))),
                )
                new_faculty.append(updated_fac)
            else:
                new_faculty.append(f)
        if updated_fac is None:
            raise ValueError(f"Teacher {faculty_id} not found.")
        self._dataset = replace(self._dataset, faculty=tuple(new_faculty))
        return updated_fac

    def add_faculty_unavailability(self, faculty_id: int, day: str, start_time: time, end_time: time) -> None:
        if end_time <= start_time:
            raise ValueError("End time must be after start time.")
        if not any(f.id == faculty_id for f in self._dataset.faculty):
            raise ValueError(f"Teacher {faculty_id} not found.")
        next_availability_id = max(
            (a.id for f in self._dataset.faculty for a in f.availabilities),
            default=0,
        ) + 1
        new_av = FacultyAvailability(
            id=next_availability_id,
            faculty_id=faculty_id,
            day=day.strip(),
            start_time=start_time,
            end_time=end_time,
            is_available=False,
        )
        self._dataset = replace(
            self._dataset,
            faculty=tuple(
                replace(f, availabilities=f.availabilities + (new_av,)) if f.id == faculty_id else f
                for f in self._dataset.faculty
            ),
        )

    def add_fixed_event(
        self,
        term_id: int,
        title: str,
        day: str,
        start_time: time,
        end_time: time,
        cohort_id: int | None = None,
        faculty_id: int | None = None,
        room_id: int | None = None,
    ) -> FixedEvent:
        if not title.strip():
            raise ValueError("Event title is required.")
        if end_time <= start_time:
            raise ValueError("End time must be after start time.")
        ev = FixedEvent(
            id=self._next_id(self._dataset.fixed_events),
            term_id=term_id,
            title=title.strip(),
            day=day.strip(),
            start_time=start_time,
            end_time=end_time,
            cohort_id=cohort_id,
            faculty_id=faculty_id,
            room_id=room_id,
            is_locked=True,
        )
        self._dataset = replace(self._dataset, fixed_events=self._dataset.fixed_events + (ev,))
        return ev

    def delete_fixed_event(self, event_id: int) -> None:
        self._dataset = replace(
            self._dataset,
            fixed_events=tuple(e for e in self._dataset.fixed_events if e.id != event_id),
        )

    def reset_sample_data(self) -> WorkspaceDataset:
        self._dataset = _default_dataset()
        return self.load_workspace()

    def clear_all_inputs(self) -> WorkspaceDataset:
        term = AcademicTerm(
            id=1,
            name="5TH SEMESTER",
            academic_year=_current_academic_year(),
            semester="5TH SEMESTER",
            program="DIPLOMA \u2022 CSE",
            shift="I SHIFT",
        )
        self._dataset = WorkspaceDataset(
            terms=(term,),
            departments=(),
            time_slots=(),
            rooms=(),
            cohorts=(),
            subjects=(),
            faculty=(),
            cohort_requirements=(),
            fixed_events=(),
            schedules=(),
        )
        return self.load_workspace()

    def configure_simple_setup(
        self,
        program: str,
        semester: str,
        class_name: str,
        working_days: tuple[str, ...],
        periods_per_day: int,
        break_after: int,
        academic_year: str | None = None,
    ) -> WorkspaceDataset:
        """Configure term, slots (P1..PN + BRK), default class, and rooms in one step.

        `academic_year` defaults to the existing term's year, or the current
        academic year when there is no term yet.
        """
        if periods_per_day < 1:
            raise ValueError("Periods per day must be at least 1.")

        existing_term = self._dataset.terms[0] if self._dataset.terms else None
        term_id = existing_term.id if existing_term else 1
        year = (
            (academic_year or "").strip()
            or (existing_term.academic_year if existing_term and existing_term.academic_year else "")
            or _current_academic_year()
        )
        term = AcademicTerm(
            id=term_id,
            name=semester.strip() or "Semester 1",
            academic_year=year,
            semester=semester.strip() or "Semester 1",
            program=program.strip() or "COLLEGE",
            shift="",
            working_days=working_days,
        )
        slots: list[TimeSlot] = []
        order = 1
        hour = 9
        minute = 0
        for p in range(1, periods_per_day + 1):
            st = time(hour, minute)
            total_min = hour * 60 + minute + 50
            if total_min >= 24 * 60:
                raise ValueError(
                    f"{periods_per_day} periods do not fit in one day starting at 09:00. "
                    "Use fewer periods per day."
                )
            et = time(total_min // 60, total_min % 60)
            slots.append(TimeSlot(order, term_id, order, f"P{p}", st, et, is_break=False))
            order += 1
            hour, minute = total_min // 60, total_min % 60
            if break_after > 0 and p == break_after and p < periods_per_day:
                bst = time(hour, minute)
                btotal = hour * 60 + minute + 40
                if btotal >= 24 * 60:
                    raise ValueError(
                        f"{periods_per_day} periods do not fit in one day starting at 09:00. "
                        "Use fewer periods per day."
                    )
                bet = time(btotal // 60, btotal % 60)
                slots.append(TimeSlot(order, term_id, order, "BRK", bst, bet, is_break=True))
                order += 1
                hour, minute = btotal // 60, btotal % 60

        rooms = self._dataset.rooms or (
            Room(1, "101", "Classroom 101", capacity=60, room_type="lecture"),
            Room(2, "LAB1", "Lab 1", capacity=60, room_type="lab", equipment=("computers",)),
        )
        cname = class_name.strip() or "Class A"
        cohorts = (Cohort(1, cname, grade_or_year=semester.strip(), section="A", student_count=50, default_room_id=rooms[0].id),)
        self._dataset = replace(
            self._dataset,
            terms=(term,),
            time_slots=tuple(slots),
            rooms=rooms,
            cohorts=cohorts,
        )
        return self.load_workspace()
