"""Deterministic, explainable constraint-satisfaction timetable scheduler."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time
import random
import time as time_mod

from cms_timetable.models import (
    AcademicTerm,
    Cohort,
    CohortSubjectRequirement,
    Faculty,
    FixedEvent,
    Room,
    ScheduleResult,
    ScheduledSession,
    SoftPreferences,
    Subject,
    TimeSlot,
    ValidationIssue,
)
from cms_timetable.validator import (
    effective_requirements,
    is_faculty_available,
    room_matches_subject,
    times_overlap,
    validate_inputs,
    validate_schedule,
)


DEFAULT_MAX_ATTEMPTS = 50000
DEFAULT_TIME_LIMIT_SECONDS = 6.0


@dataclass(frozen=True)
class _MeetingTask:
    task_id: int
    cohort_id: int
    subject_id: int
    session_index: int
    session_length: int
    preferred_room_id: int | None
    label: str


@dataclass(frozen=True)
class _Candidate:
    day: str
    day_index: int
    slot_ids: tuple[int, ...]
    slot_orders: tuple[int, ...]
    start_time: time
    end_time: time
    faculty_id: int
    room_id: int


def _consecutive_teachable_blocks(
    all_slots: list[TimeSlot],
    session_length: int,
) -> list[tuple[TimeSlot, ...]]:
    """Return contiguous blocks of `session_length` teachable slots with no breaks in between."""
    ordered = sorted(all_slots, key=lambda s: s.slot_order)
    blocks: list[tuple[TimeSlot, ...]] = []
    for idx in range(len(ordered) - session_length + 1):
        window = tuple(ordered[idx : idx + session_length])
        if all(slot.is_teachable for slot in window):
            blocks.append(window)
    return blocks


def _overlaps_any(
    occupied: list[tuple[str, time, time]],
    day: str,
    start: time,
    end: time,
) -> bool:
    day_key = day.casefold()
    for occ_day, occ_start, occ_end in occupied:
        if occ_day == day_key and times_overlap(start, end, occ_start, occ_end):
            return True
    return False


def generate_timetable(
    term: AcademicTerm | None,
    time_slots: tuple[TimeSlot, ...] | list[TimeSlot],
    rooms: tuple[Room, ...] | list[Room],
    cohorts: tuple[Cohort, ...] | list[Cohort],
    subjects: tuple[Subject, ...] | list[Subject],
    faculty: tuple[Faculty, ...] | list[Faculty],
    cohort_requirements: tuple[CohortSubjectRequirement, ...] | list[CohortSubjectRequirement] = (),
    fixed_events: tuple[FixedEvent, ...] | list[FixedEvent] = (),
    locked_sessions: tuple[ScheduledSession, ...] | list[ScheduledSession] = (),
    preferences: SoftPreferences | None = None,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    time_limit_seconds: float = DEFAULT_TIME_LIMIT_SECONDS,
    random_seed: int | None = None,
) -> ScheduleResult:
    """Generate a complete, conflict-free timetable or return an explainable failure."""
    start_clock = time_mod.perf_counter()
    prefs = preferences or SoftPreferences()

    input_issues = validate_inputs(
        term=term,
        time_slots=time_slots,
        rooms=rooms,
        cohorts=cohorts,
        subjects=subjects,
        faculty=faculty,
        cohort_requirements=cohort_requirements,
        fixed_events=fixed_events,
    )
    errors = [issue for issue in input_issues if issue.severity == "error"]
    if errors:
        return ScheduleResult(
            status="validation_error",
            issues=tuple(input_issues),
            suggestions=tuple(dict.fromkeys(i.suggestion for i in errors if i.suggestion)),
            elapsed_seconds=round(time_mod.perf_counter() - start_clock, 4),
        )

    assert term is not None
    days = [d.strip() for d in term.working_days if d.strip()]
    all_slots = sorted(time_slots, key=lambda s: s.slot_order)
    teachable_slots = [s for s in all_slots if s.is_teachable]
    slot_order_to_idx = {s.id: idx for idx, s in enumerate(teachable_slots)}

    active_rooms = sorted([r for r in rooms if r.is_active], key=lambda r: r.id)
    active_cohorts = sorted([c for c in cohorts if c.is_active], key=lambda c: c.id)
    active_subjects = sorted([s for s in subjects if s.is_active], key=lambda s: s.id)
    active_faculty = sorted([f for f in faculty if f.is_active], key=lambda f: f.id)

    cohort_by_id = {c.id: c for c in active_cohorts}
    subject_by_id = {s.id: s for s in active_subjects}
    faculty_by_id = {f.id: f for f in active_faculty}
    reqs = effective_requirements(active_cohorts, active_subjects, cohort_requirements)

    # Track already-locked sessions
    locked_periods_by_pair: dict[tuple[int, int], int] = {}
    cohort_busy: dict[int, list[tuple[str, time, time]]] = {c.id: [] for c in active_cohorts}
    faculty_busy: dict[int, list[tuple[str, time, time]]] = {f.id: [] for f in active_faculty}
    room_busy: dict[int, list[tuple[str, time, time]]] = {r.id: [] for r in active_rooms}
    faculty_day_load: dict[tuple[int, str], int] = {}
    faculty_week_load: dict[int, int] = {}
    cohort_day_load: dict[tuple[int, str], int] = {}
    subject_used_days: dict[tuple[int, int], dict[str, int]] = {}

    for ev in fixed_events:
        dkey = ev.day.casefold()
        if ev.cohort_id is not None and ev.cohort_id in cohort_busy:
            cohort_busy[ev.cohort_id].append((dkey, ev.start_time, ev.end_time))
        if ev.faculty_id is not None and ev.faculty_id in faculty_busy:
            faculty_busy[ev.faculty_id].append((dkey, ev.start_time, ev.end_time))
        if ev.room_id is not None and ev.room_id in room_busy:
            room_busy[ev.room_id].append((dkey, ev.start_time, ev.end_time))

    for ls in locked_sessions:
        dkey = ls.day.casefold()
        p_len = max(1, len(ls.slot_ids))
        if ls.cohort_id in cohort_busy:
            cohort_busy[ls.cohort_id].append((dkey, ls.start_time, ls.end_time))
            cohort_day_load[(ls.cohort_id, dkey)] = cohort_day_load.get((ls.cohort_id, dkey), 0) + p_len
        if ls.faculty_id is not None and ls.faculty_id in faculty_busy:
            faculty_busy[ls.faculty_id].append((dkey, ls.start_time, ls.end_time))
            faculty_day_load[(ls.faculty_id, dkey)] = faculty_day_load.get((ls.faculty_id, dkey), 0) + p_len
            faculty_week_load[ls.faculty_id] = faculty_week_load.get(ls.faculty_id, 0) + p_len
        if ls.room_id is not None and ls.room_id in room_busy:
            room_busy[ls.room_id].append((dkey, ls.start_time, ls.end_time))
        if ls.subject_id is not None:
            pair = (ls.cohort_id, ls.subject_id)
            locked_periods_by_pair[pair] = locked_periods_by_pair.get(pair, 0) + p_len
            subject_used_days.setdefault(pair, {})[dkey] = subject_used_days.get(pair, {}).get(dkey, 0) + 1

    # Build tasks
    tasks: list[_MeetingTask] = []
    task_id = 0
    for cohort in active_cohorts:
        for subject in active_subjects:
            required_total, pref_room_id = reqs[(cohort.id, subject.id)]
            already_locked = locked_periods_by_pair.get((cohort.id, subject.id), 0)
            remaining_periods = max(0, required_total - already_locked)
            if remaining_periods == 0:
                continue
            num_sessions = remaining_periods // subject.session_length
            if remaining_periods % subject.session_length != 0:
                return ScheduleResult(
                    status="proven_infeasible",
                    issues=(
                        ValidationIssue(
                            "error",
                            "demand",
                            f"Remaining periods ({remaining_periods}) for {cohort.name} / {subject.name} is not divisible by session length {subject.session_length}.",
                        ),
                    ),
                    unscheduled_requirements=(f"{cohort.name} - {subject.name}",),
                    suggestions=("Adjust locked sessions or subject weekly periods/session length.",),
                    elapsed_seconds=round(time_mod.perf_counter() - start_clock, 4),
                )
            for idx in range(num_sessions):
                tasks.append(
                    _MeetingTask(
                        task_id=task_id,
                        cohort_id=cohort.id,
                        subject_id=subject.id,
                        session_index=idx,
                        session_length=subject.session_length,
                        preferred_room_id=pref_room_id,
                        label=f"{cohort.name} - {subject.code} (session {idx + 1}/{num_sessions})",
                    )
                )
                task_id += 1

    if not tasks:
        # All requirements already satisfied by locked sessions
        all_sessions = tuple(locked_sessions)
        v_issues, soft_score, breakdown = validate_schedule(
            all_sessions, term, time_slots, rooms, cohorts, subjects, faculty, cohort_requirements, fixed_events, prefs
        )
        return ScheduleResult(
            status="success" if not v_issues else "validation_error",
            sessions=all_sessions,
            soft_score=soft_score,
            soft_breakdown=breakdown,
            issues=tuple(v_issues),
            elapsed_seconds=round(time_mod.perf_counter() - start_clock, 4),
        )

    # Precompute blocks per session_length
    blocks_by_len: dict[int, list[tuple[TimeSlot, ...]]] = {}
    for s_len in {t.session_length for t in tasks}:
        blocks_by_len[s_len] = _consecutive_teachable_blocks(all_slots, s_len)

    # Precompute static valid candidates for each task
    candidates_by_task: dict[int, list[_Candidate]] = {}
    for task in tasks:
        cohort = cohort_by_id[task.cohort_id]
        subject = subject_by_id[task.subject_id]
        qual_faculty = [f for f in active_faculty if subject.id in f.subject_ids]
        compat_rooms = [r for r in active_rooms if room_matches_subject(r, cohort, subject)]
        blocks = blocks_by_len[task.session_length]

        cands: list[_Candidate] = []
        for day_idx, day in enumerate(days):
            dkey = day.casefold()
            for block in blocks:
                b_start = block[0].start_time
                b_end = block[-1].end_time
                if _overlaps_any(cohort_busy[cohort.id], dkey, b_start, b_end):
                    continue
                slot_ids = tuple(s.id for s in block)
                slot_orders = tuple(s.slot_order for s in block)
                for fac in qual_faculty:
                    if not is_faculty_available(fac, day, b_start, b_end):
                        continue
                    if _overlaps_any(faculty_busy[fac.id], dkey, b_start, b_end):
                        continue
                    for room in compat_rooms:
                        if _overlaps_any(room_busy[room.id], dkey, b_start, b_end):
                            continue
                        cands.append(
                            _Candidate(
                                day=day,
                                day_index=day_idx,
                                slot_ids=slot_ids,
                                slot_orders=slot_orders,
                                start_time=b_start,
                                end_time=b_end,
                                faculty_id=fac.id,
                                room_id=room.id,
                            )
                        )
        if not cands:
            return ScheduleResult(
                status="proven_infeasible",
                issues=(
                    ValidationIssue(
                        "error",
                        "infeasible",
                        f"No valid slot/faculty/room combination exists for {task.label}.",
                        entity=task.label,
                    ),
                ),
                unscheduled_requirements=(task.label,),
                suggestions=(
                    "Check faculty availability windows, room capacity/type/equipment, break times, and fixed events.",
                ),
                elapsed_seconds=round(time_mod.perf_counter() - start_clock, 4),
            )
        candidates_by_task[task.task_id] = cands

    pref_slot_set = {(c, s, d.casefold(), sl) for c, s, d, sl in prefs.preferred_slots}
    rng = random.Random(random_seed) if random_seed is not None else None
    day_jitter = (
        {d_idx: rng.random() for d_idx in range(len(days))}
        if rng is not None
        else {}
    )
    task_jitter = (
        {t.task_id: rng.random() for t in tasks}
        if rng is not None
        else {}
    )

    def is_candidate_currently_valid(task: _MeetingTask, cand: _Candidate) -> bool:
        dkey = cand.day.casefold()
        if _overlaps_any(cohort_busy[task.cohort_id], dkey, cand.start_time, cand.end_time):
            return False
        if _overlaps_any(faculty_busy[cand.faculty_id], dkey, cand.start_time, cand.end_time):
            return False
        if _overlaps_any(room_busy[cand.room_id], dkey, cand.start_time, cand.end_time):
            return False
        fac = faculty_by_id[cand.faculty_id]
        if faculty_day_load.get((fac.id, dkey), 0) + task.session_length > fac.max_periods_per_day:
            return False
        if (
            fac.max_periods_per_week is not None
            and faculty_week_load.get(fac.id, 0) + task.session_length > fac.max_periods_per_week
        ):
            return False
        return True

    def candidate_priority(task: _MeetingTask, cand: _Candidate) -> tuple:
        dkey = cand.day.casefold()
        pair = (task.cohort_id, task.subject_id)
        same_day_subj = subject_used_days.get(pair, {}).get(dkey, 0)
        cohort_load = cohort_day_load.get((task.cohort_id, dkey), 0)
        room_miss = 0 if (task.preferred_room_id is not None and cand.room_id == task.preferred_room_id) else 1
        slot_miss = 0 if any((task.cohort_id, task.subject_id, dkey, sl) in pref_slot_set for sl in cand.slot_ids) else 1
        early_late = 0
        if teachable_slots:
            max_idx = len(teachable_slots) - 1
            for sl in cand.slot_ids:
                idx = slot_order_to_idx.get(sl, -1)
                if idx == 0 or idx == max_idx:
                    early_late += 1
        return (
            same_day_subj,
            slot_miss,
            room_miss,
            cohort_load,
            cand.slot_orders,
            day_jitter.get(cand.day_index, 0.0),
            early_late,
            cand.day_index,
            cand.faculty_id,
            cand.room_id,
        )

    unassigned = set(t.task_id for t in tasks)
    task_by_id = {t.task_id: t for t in tasks}
    placed: dict[int, _Candidate] = {}
    attempts = 0
    limit_reached = False
    deepest_unscheduled: set[int] = set(unassigned)

    def backtrack() -> bool:
        nonlocal attempts, limit_reached, deepest_unscheduled
        if not unassigned:
            return True
        if len(unassigned) < len(deepest_unscheduled):
            deepest_unscheduled = set(unassigned)
        if attempts >= max_attempts or (time_mod.perf_counter() - start_clock) >= time_limit_seconds:
            limit_reached = True
            return False

        # MRV: pick task with longest session_length first, then fewest valid candidates
        best_tid = -1
        best_cands: list[_Candidate] = []
        best_key: tuple | None = None

        for tid in sorted(unassigned):
            t = task_by_id[tid]
            valid = [c for c in candidates_by_task[tid] if is_candidate_currently_valid(t, c)]
            if not valid:
                return False
            key = (len(valid), -t.session_length, task_jitter.get(tid, 0.0), tid)
            if best_key is None or key < best_key:
                best_key = key
                best_tid = tid
                best_cands = valid

        task = task_by_id[best_tid]
        ordered_cands = sorted(best_cands, key=lambda c: candidate_priority(task, c))
        unassigned.remove(best_tid)

        for cand in ordered_cands:
            if attempts >= max_attempts or (time_mod.perf_counter() - start_clock) >= time_limit_seconds:
                limit_reached = True
                break
            attempts += 1
            dkey = cand.day.casefold()
            pair = (task.cohort_id, task.subject_id)

            # Place
            cohort_busy[task.cohort_id].append((dkey, cand.start_time, cand.end_time))
            faculty_busy[cand.faculty_id].append((dkey, cand.start_time, cand.end_time))
            room_busy[cand.room_id].append((dkey, cand.start_time, cand.end_time))
            faculty_day_load[(cand.faculty_id, dkey)] = faculty_day_load.get((cand.faculty_id, dkey), 0) + task.session_length
            faculty_week_load[cand.faculty_id] = faculty_week_load.get(cand.faculty_id, 0) + task.session_length
            cohort_day_load[(task.cohort_id, dkey)] = cohort_day_load.get((task.cohort_id, dkey), 0) + task.session_length
            subject_used_days.setdefault(pair, {})[dkey] = subject_used_days.get(pair, {}).get(dkey, 0) + 1
            placed[best_tid] = cand

            if backtrack():
                return True

            # Undo
            del placed[best_tid]
            subject_used_days[pair][dkey] -= 1
            cohort_day_load[(task.cohort_id, dkey)] -= task.session_length
            faculty_week_load[cand.faculty_id] -= task.session_length
            faculty_day_load[(cand.faculty_id, dkey)] -= task.session_length
            room_busy[cand.room_id].pop()
            faculty_busy[cand.faculty_id].pop()
            cohort_busy[task.cohort_id].pop()

            if limit_reached:
                break

        unassigned.add(best_tid)
        return False

    solved = backtrack()
    elapsed = round(time_mod.perf_counter() - start_clock, 4)

    if not solved:
        unsched_labels = tuple(task_by_id[tid].label for tid in sorted(deepest_unscheduled))
        status = "search_limit_reached" if limit_reached else "proven_infeasible"
        msg = (
            f"Search limit reached ({attempts} attempts, {elapsed:.2f}s) before finding a complete schedule."
            if limit_reached
            else "No complete schedule satisfies all hard constraints."
        )
        return ScheduleResult(
            status=status,
            issues=(ValidationIssue("error", status, msg),),
            unscheduled_requirements=unsched_labels,
            suggestions=(
                "Try relaxing faculty unavailability windows, increasing room availability, or reducing weekly periods.",
            ),
            attempts=attempts,
            elapsed_seconds=elapsed,
        )

    generated_sessions = [
        ScheduledSession(
            cohort_id=task_by_id[tid].cohort_id,
            subject_id=task_by_id[tid].subject_id,
            faculty_id=cand.faculty_id,
            room_id=cand.room_id,
            day=cand.day,
            slot_ids=cand.slot_ids,
            start_time=cand.start_time,
            end_time=cand.end_time,
            is_locked=False,
            source="generated",
            session_index=task_by_id[tid].session_index,
        )
        for tid, cand in sorted(placed.items())
    ]
    all_sessions = tuple(list(locked_sessions) + generated_sessions)

    v_issues, soft_score, breakdown = validate_schedule(
        all_sessions, term, time_slots, rooms, cohorts, subjects, faculty, cohort_requirements, fixed_events, prefs
    )
    if any(i.severity == "error" for i in v_issues):
        return ScheduleResult(
            status="validation_error",
            issues=tuple(v_issues),
            attempts=attempts,
            elapsed_seconds=elapsed,
        )

    return ScheduleResult(
        status="success",
        sessions=all_sessions,
        soft_score=soft_score,
        soft_breakdown=breakdown,
        issues=tuple(v_issues),
        attempts=attempts,
        elapsed_seconds=elapsed,
    )
