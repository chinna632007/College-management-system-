"""Pre-generation input validator and independent post-generation schedule validator."""

from __future__ import annotations

from datetime import time

from cms_timetable.models import (
    AcademicTerm,
    Cohort,
    CohortSubjectRequirement,
    Faculty,
    FixedEvent,
    Room,
    ScheduledSession,
    SoftPreferences,
    Subject,
    TimeSlot,
    ValidationIssue,
)


def times_overlap(a_start: time, a_end: time, b_start: time, b_end: time) -> bool:
    """Return True if two half-open [start, end) time intervals overlap."""
    return a_start < b_end and b_start < a_end


def room_matches_subject(room: Room, cohort: Cohort, subject: Subject) -> bool:
    """Check capacity, room type, and equipment requirements."""
    if not room.is_active:
        return False
    if room.capacity < cohort.student_count:
        return False
    req_type = (subject.required_room_type or "lecture").strip().casefold()
    room_type = (room.room_type or "lecture").strip().casefold()
    if req_type and room_type != req_type:
        return False
    req_equip = {e.strip().casefold() for e in subject.required_equipment if e.strip()}
    if req_equip:
        has_equip = {e.strip().casefold() for e in room.equipment if e.strip()}
        if not req_equip.issubset(has_equip):
            return False
    return True


def is_faculty_available(faculty: Faculty, day: str, start: time, end: time) -> bool:
    """Check faculty availability windows for [start, end) on a given day."""
    if not faculty.is_active:
        return False
    day_key = day.casefold()
    day_windows = [w for w in faculty.availabilities if w.day.casefold() == day_key]
    for w in day_windows:
        if not w.is_available and times_overlap(start, end, w.start_time, w.end_time):
            return False
    positive_windows = [w for w in faculty.availabilities if w.is_available]
    if positive_windows:
        return any(
            w.day.casefold() == day_key and w.start_time <= start and end <= w.end_time
            for w in positive_windows
        )
    return True


def effective_requirements(
    cohorts: tuple[Cohort, ...] | list[Cohort],
    subjects: tuple[Subject, ...] | list[Subject],
    cohort_requirements: tuple[CohortSubjectRequirement, ...] | list[CohortSubjectRequirement] = (),
) -> dict[tuple[int, int], tuple[int, int | None]]:
    """Return {(cohort_id, subject_id): (weekly_periods, preferred_room_id)}."""
    override_map = {(r.cohort_id, r.subject_id): r for r in cohort_requirements}
    result: dict[tuple[int, int], tuple[int, int | None]] = {}
    for cohort in cohorts:
        if not cohort.is_active:
            continue
        for subject in subjects:
            if not subject.is_active:
                continue
            ov = override_map.get((cohort.id, subject.id))
            if ov is not None:
                result[(cohort.id, subject.id)] = (ov.weekly_periods, ov.preferred_room_id)
            else:
                result[(cohort.id, subject.id)] = (subject.weekly_periods, cohort.default_room_id)
    return result


def validate_inputs(
    term: AcademicTerm | None,
    time_slots: tuple[TimeSlot, ...] | list[TimeSlot],
    rooms: tuple[Room, ...] | list[Room],
    cohorts: tuple[Cohort, ...] | list[Cohort],
    subjects: tuple[Subject, ...] | list[Subject],
    faculty: tuple[Faculty, ...] | list[Faculty],
    cohort_requirements: tuple[CohortSubjectRequirement, ...] | list[CohortSubjectRequirement] = (),
    fixed_events: tuple[FixedEvent, ...] | list[FixedEvent] = (),
) -> list[ValidationIssue]:
    """Validate all scheduling inputs before running the solver."""
    issues: list[ValidationIssue] = []

    if term is None:
        issues.append(ValidationIssue("error", "term", "No active academic term is configured.", suggestion="Create or activate an academic term."))
        return issues

    days = [d.strip() for d in term.working_days if d.strip()]
    if not days:
        issues.append(ValidationIssue("error", "term", "Academic term has no working days configured.", entity=term.name))
    elif len({d.casefold() for d in days}) != len(days):
        issues.append(ValidationIssue("error", "term", "Working days must be unique.", entity=term.name))

    sorted_slots = sorted(time_slots, key=lambda s: s.slot_order)
    if not sorted_slots:
        issues.append(ValidationIssue("error", "slots", "No time slots are configured for this term."))
    else:
        seen_orders: set[int] = set()
        for idx, slot in enumerate(sorted_slots):
            if slot.start_time >= slot.end_time:
                issues.append(ValidationIssue("error", "slots", f"Slot '{slot.label}' must have end time after start time.", entity=slot.label))
            if slot.slot_order in seen_orders:
                issues.append(ValidationIssue("error", "slots", f"Duplicate slot order {slot.slot_order}.", entity=slot.label))
            seen_orders.add(slot.slot_order)
            for other in sorted_slots[idx + 1 :]:
                if times_overlap(slot.start_time, slot.end_time, other.start_time, other.end_time):
                    issues.append(
                        ValidationIssue(
                            "error",
                            "slots",
                            f"Time slots '{slot.label}' and '{other.label}' overlap in time.",
                            entity=f"{slot.label} / {other.label}",
                        )
                    )

    teachable_slots = [s for s in sorted_slots if s.is_teachable]
    if sorted_slots and not teachable_slots:
        issues.append(ValidationIssue("error", "slots", "All configured time slots are marked as break or unavailable."))

    active_rooms = [r for r in rooms if r.is_active]
    active_cohorts = [c for c in cohorts if c.is_active]
    active_subjects = [s for s in subjects if s.is_active]
    active_faculty = [f for f in faculty if f.is_active]

    if not active_rooms:
        issues.append(ValidationIssue("error", "rooms", "No active rooms found.", suggestion="Add or activate at least one room."))
    for r in active_rooms:
        if r.capacity < 1:
            issues.append(ValidationIssue("error", "rooms", f"Room '{r.name}' capacity must be at least 1.", entity=r.name))

    if not active_cohorts:
        issues.append(ValidationIssue("error", "cohorts", "No active cohorts/classes found.", suggestion="Add or activate at least one class/cohort."))
    for c in active_cohorts:
        if c.student_count < 1:
            issues.append(ValidationIssue("error", "cohorts", f"Cohort '{c.name}' student count must be at least 1.", entity=c.name))

    if not active_subjects:
        issues.append(ValidationIssue("error", "subjects", "No active subjects found.", suggestion="Add or activate at least one subject."))

    if not active_faculty:
        issues.append(ValidationIssue("error", "faculty", "No active faculty members found.", suggestion="Add or activate at least one faculty member."))

    for f in active_faculty:
        if f.max_periods_per_day < 1:
            issues.append(ValidationIssue("error", "faculty", f"Faculty '{f.name}' max periods/day must be >= 1.", entity=f.name))
        if f.max_periods_per_week is not None and f.max_periods_per_week < 1:
            issues.append(ValidationIssue("error", "faculty", f"Faculty '{f.name}' max periods/week must be >= 1.", entity=f.name))

    reqs = effective_requirements(active_cohorts, active_subjects, cohort_requirements)
    faculty_by_subject: dict[int, list[Faculty]] = {s.id: [] for s in active_subjects}
    for f in active_faculty:
        for sid in f.subject_ids:
            if sid in faculty_by_subject:
                faculty_by_subject[sid].append(f)

    for s in active_subjects:
        if s.weekly_periods < 1:
            issues.append(ValidationIssue("error", "subjects", f"Subject '{s.name}' weekly periods must be >= 1.", entity=s.code))
        if s.session_length < 1:
            issues.append(ValidationIssue("error", "subjects", f"Subject '{s.name}' session length must be >= 1.", entity=s.code))
        elif s.weekly_periods % s.session_length != 0:
            issues.append(
                ValidationIssue(
                    "error",
                    "subjects",
                    f"Subject '{s.name}' weekly periods ({s.weekly_periods}) must be divisible by session length ({s.session_length}).",
                    entity=s.code,
                )
            )
        if not faculty_by_subject.get(s.id):
            issues.append(
                ValidationIssue(
                    "error",
                    "subjects",
                    f"Subject '{s.name}' ({s.code}) has no qualified active faculty assigned.",
                    entity=s.code,
                    suggestion=f"Assign at least one active faculty member to {s.code}.",
                )
            )

    for c in active_cohorts:
        cohort_demand = sum(reqs[(c.id, s.id)][0] for s in active_subjects)
        if teachable_slots and days and cohort_demand > len(teachable_slots) * len(days):
            issues.append(
                ValidationIssue(
                    "error",
                    "capacity",
                    f"Cohort '{c.name}' requires {cohort_demand} periods/week, exceeding {len(teachable_slots) * len(days)} available slots.",
                    entity=c.name,
                    suggestion="Reduce weekly subject periods or add working days/time slots.",
                )
            )
        for s in active_subjects:
            if active_rooms and not any(room_matches_subject(r, c, s) for r in active_rooms):
                issues.append(
                    ValidationIssue(
                        "error",
                        "rooms",
                        f"No active room satisfies '{c.name}' ({c.student_count} students) and '{s.name}' (type={s.required_room_type}).",
                        entity=f"{c.name} / {s.code}",
                        suggestion="Add a compatible room or adjust room capacity/type/equipment.",
                    )
                )

    # Validate fixed events and mutual conflicts among locked events
    day_set = {d.casefold() for d in days}
    for idx, ev in enumerate(fixed_events):
        if ev.start_time >= ev.end_time:
            issues.append(ValidationIssue("error", "fixed_events", f"Fixed event '{ev.title}' must end after it starts.", entity=ev.title))
        if day_set and ev.day.casefold() not in day_set:
            issues.append(ValidationIssue("error", "fixed_events", f"Fixed event '{ev.title}' day '{ev.day}' is not in working days.", entity=ev.title))
        for other in fixed_events[idx + 1 :]:
            if ev.day.casefold() != other.day.casefold():
                continue
            if not times_overlap(ev.start_time, ev.end_time, other.start_time, other.end_time):
                continue
            if ev.cohort_id is not None and ev.cohort_id == other.cohort_id:
                issues.append(ValidationIssue("error", "fixed_events", f"Fixed events '{ev.title}' and '{other.title}' overlap for the same cohort.", entity=ev.title))
            if ev.faculty_id is not None and ev.faculty_id == other.faculty_id:
                issues.append(ValidationIssue("error", "fixed_events", f"Fixed events '{ev.title}' and '{other.title}' overlap for the same faculty.", entity=ev.title))
            if ev.room_id is not None and ev.room_id == other.room_id:
                issues.append(ValidationIssue("error", "fixed_events", f"Fixed events '{ev.title}' and '{other.title}' overlap for the same room.", entity=ev.title))

    return issues


def score_soft_preferences(
    sessions: tuple[ScheduledSession, ...] | list[ScheduledSession],
    days: tuple[str, ...] | list[str],
    teachable_slots: list[TimeSlot],
    cohort_requirements: dict[tuple[int, int], tuple[int, int | None]],
    preferences: SoftPreferences,
) -> tuple[float, dict[str, float]]:
    """Compute a deterministic soft-preference score (higher is better)."""
    if not sessions:
        return 0.0, {}

    slot_index = {s.id: idx for idx, s in enumerate(teachable_slots)}
    day_order = {d.casefold(): idx for idx, d in enumerate(days)}

    # 1. Spread subjects across distinct days
    subj_days: dict[tuple[int, int], set[str]] = {}
    subj_counts: dict[tuple[int, int], int] = {}
    cohort_day_slots: dict[tuple[int, str], list[int]] = {}
    faculty_day_slots: dict[tuple[int, str], list[int]] = {}

    room_matches = 0
    pref_slot_matches = 0
    early_late_penalties = 0
    pref_slot_set = {(c, s, d.casefold(), sl) for c, s, d, sl in preferences.preferred_slots}

    for sess in sessions:
        if sess.source == "fixed":
            continue
        if sess.subject_id is not None:
            key = (sess.cohort_id, sess.subject_id)
            subj_days.setdefault(key, set()).add(sess.day.casefold())
            subj_counts[key] = subj_counts.get(key, 0) + 1
            req = cohort_requirements.get(key)
            if req and req[1] is not None and sess.room_id == req[1]:
                room_matches += 1
            if any((sess.cohort_id, sess.subject_id, sess.day.casefold(), sl) in pref_slot_set for sl in sess.slot_ids):
                pref_slot_matches += 1

        indices = [slot_index[sl] for sl in sess.slot_ids if sl in slot_index]
        cohort_day_slots.setdefault((sess.cohort_id, sess.day.casefold()), []).extend(indices)
        if sess.faculty_id is not None:
            faculty_day_slots.setdefault((sess.faculty_id, sess.day.casefold()), []).extend(indices)

        if teachable_slots:
            max_idx = len(teachable_slots) - 1
            for idx in indices:
                if idx == 0 or idx == max_idx:
                    early_late_penalties += 1

    spread_score = 0.0
    for key, cnt in subj_counts.items():
        distinct_days = len(subj_days.get(key, set()))
        ideal = min(cnt, len(days)) if days else cnt
        if ideal > 0:
            spread_score += (distinct_days / ideal) * preferences.spread_across_week

    # 2. Gaps & consecutive periods
    gap_count = 0
    consecutive_excess = 0
    for slots in list(cohort_day_slots.values()) + list(faculty_day_slots.values()):
        ordered = sorted(set(slots))
        if len(ordered) <= 1:
            continue
        span = ordered[-1] - ordered[0] + 1
        gap_count += max(0, span - len(ordered))
        run = 1
        for a, b in zip(ordered, ordered[1:]):
            if b == a + 1:
                run += 1
                if run > preferences.avoid_consecutive_limit:
                    consecutive_excess += 1
            else:
                run = 1

    # 3. Daily load balance across cohorts
    balance_penalty = 0.0
    if days:
        cohort_ids = {s.cohort_id for s in sessions if s.source != "fixed"}
        for cid in cohort_ids:
            counts = [len(cohort_day_slots.get((cid, d.casefold()), [])) for d in days]
            if counts:
                balance_penalty += (max(counts) - min(counts))

    breakdown = {
        "spread": round(spread_score, 2),
        "room_preference": round(room_matches * preferences.prefer_assigned_rooms, 2),
        "slot_preference": round(pref_slot_matches * preferences.prefer_assigned_rooms, 2),
        "gap_penalty": round(-gap_count * preferences.minimize_gaps, 2),
        "balance_penalty": round(-balance_penalty * preferences.balance_daily_load, 2),
        "consecutive_penalty": round(-consecutive_excess * preferences.avoid_consecutive_weight, 2),
        "early_late_penalty": round(-early_late_penalties * preferences.avoid_early_late_slots, 2),
    }
    total = round(sum(breakdown.values()), 2)
    return total, breakdown


def validate_schedule(
    sessions: tuple[ScheduledSession, ...] | list[ScheduledSession],
    term: AcademicTerm,
    time_slots: tuple[TimeSlot, ...] | list[TimeSlot],
    rooms: tuple[Room, ...] | list[Room],
    cohorts: tuple[Cohort, ...] | list[Cohort],
    subjects: tuple[Subject, ...] | list[Subject],
    faculty: tuple[Faculty, ...] | list[Faculty],
    cohort_requirements: tuple[CohortSubjectRequirement, ...] | list[CohortSubjectRequirement] = (),
    fixed_events: tuple[FixedEvent, ...] | list[FixedEvent] = (),
    preferences: SoftPreferences | None = None,
) -> tuple[list[ValidationIssue], float, dict[str, float]]:
    """Independently verify all hard constraints on a proposed or saved schedule."""
    issues: list[ValidationIssue] = []
    days = [d.strip() for d in term.working_days if d.strip()]
    day_set = {d.casefold() for d in days}

    slot_by_id = {s.id: s for s in time_slots}
    room_by_id = {r.id: r for r in rooms}
    cohort_by_id = {c.id: c for c in cohorts}
    subject_by_id = {s.id: s for s in subjects}
    faculty_by_id = {f.id: f for f in faculty}
    reqs = effective_requirements(
        [c for c in cohorts if c.is_active],
        [s for s in subjects if s.is_active],
        cohort_requirements,
    )

    break_slots = [s for s in time_slots if not s.is_teachable]
    placed_counts: dict[tuple[int, int], int] = {}
    faculty_day_periods: dict[tuple[int, str], int] = {}
    faculty_week_periods: dict[int, int] = {}

    non_fixed = list(sessions)
    for idx, sess in enumerate(non_fixed):
        if sess.day.casefold() not in day_set:
            issues.append(ValidationIssue("error", "day", f"Session on '{sess.day}' is outside working days."))
        if sess.start_time >= sess.end_time:
            issues.append(ValidationIssue("error", "time", "Session end time must be after start time."))

        cohort = cohort_by_id.get(sess.cohort_id)
        if cohort is None or not cohort.is_active:
            issues.append(ValidationIssue("error", "cohort", f"Unknown or inactive cohort {sess.cohort_id}."))

        # Check break/unavailable overlap for non-fixed sessions
        if sess.source != "fixed":
            for bslot in break_slots:
                if times_overlap(sess.start_time, sess.end_time, bslot.start_time, bslot.end_time):
                    issues.append(
                        ValidationIssue(
                            "error",
                            "break",
                            f"Session on {sess.day} overlaps break/unavailable slot '{bslot.label}'.",
                        )
                    )
            for sl_id in sess.slot_ids:
                sl = slot_by_id.get(sl_id)
                if sl is None or not sl.is_teachable:
                    issues.append(ValidationIssue("error", "slot", f"Session uses invalid or break slot ID {sl_id}."))

        if sess.subject_id is not None and sess.source != "fixed":
            subj = subject_by_id.get(sess.subject_id)
            if subj is None or not subj.is_active:
                issues.append(ValidationIssue("error", "subject", f"Unknown or inactive subject {sess.subject_id}."))
            else:
                key = (sess.cohort_id, sess.subject_id)
                placed_counts[key] = placed_counts.get(key, 0) + max(1, len(sess.slot_ids))

                fac = faculty_by_id.get(sess.faculty_id) if sess.faculty_id is not None else None
                if fac is None or not fac.is_active:
                    issues.append(ValidationIssue("error", "faculty", f"Session for '{subj.name}' has no active faculty."))
                else:
                    if subj.id not in fac.subject_ids:
                        issues.append(
                            ValidationIssue(
                                "error",
                                "qualification",
                                f"Faculty '{fac.name}' is not qualified to teach '{subj.name}'.",
                                entity=fac.name,
                            )
                        )
                    if not is_faculty_available(fac, sess.day, sess.start_time, sess.end_time):
                        issues.append(
                            ValidationIssue(
                                "error",
                                "availability",
                                f"Faculty '{fac.name}' is unavailable on {sess.day} {sess.start_time}-{sess.end_time}.",
                                entity=fac.name,
                            )
                        )
                    p_len = max(1, len(sess.slot_ids))
                    dkey = (fac.id, sess.day.casefold())
                    faculty_day_periods[dkey] = faculty_day_periods.get(dkey, 0) + p_len
                    faculty_week_periods[fac.id] = faculty_week_periods.get(fac.id, 0) + p_len

                room = room_by_id.get(sess.room_id) if sess.room_id is not None else None
                if room is None or not room.is_active:
                    issues.append(ValidationIssue("error", "room", f"Session for '{subj.name}' has no active room."))
                elif cohort is not None and not room_matches_subject(room, cohort, subj):
                    issues.append(
                        ValidationIssue(
                            "error",
                            "room",
                            f"Room '{room.name}' does not meet capacity/type/equipment for '{cohort.name}' / '{subj.name}'.",
                            entity=room.name,
                        )
                    )

        # Pairwise time overlap checks (cohort, faculty, room)
        for other in non_fixed[idx + 1 :]:
            if sess.day.casefold() != other.day.casefold():
                continue
            if not times_overlap(sess.start_time, sess.end_time, other.start_time, other.end_time):
                continue
            if sess.cohort_id == other.cohort_id:
                issues.append(ValidationIssue("error", "overlap", f"Cohort {sess.cohort_id} has overlapping sessions on {sess.day}."))
            if sess.faculty_id is not None and sess.faculty_id == other.faculty_id:
                issues.append(ValidationIssue("error", "overlap", f"Faculty {sess.faculty_id} has overlapping sessions on {sess.day}."))
            if sess.room_id is not None and sess.room_id == other.room_id:
                issues.append(ValidationIssue("error", "overlap", f"Room {sess.room_id} has overlapping sessions on {sess.day}."))

        # Fixed event overlap checks (if session is not itself that fixed event)
        if sess.source != "fixed":
            for ev in fixed_events:
                if ev.day.casefold() != sess.day.casefold():
                    continue
                if not times_overlap(sess.start_time, sess.end_time, ev.start_time, ev.end_time):
                    continue
                if ev.cohort_id is not None and ev.cohort_id == sess.cohort_id:
                    issues.append(ValidationIssue("error", "fixed_event", f"Session overlaps fixed event '{ev.title}' for cohort."))
                if ev.faculty_id is not None and ev.faculty_id == sess.faculty_id:
                    issues.append(ValidationIssue("error", "fixed_event", f"Session overlaps fixed event '{ev.title}' for faculty."))
                if ev.room_id is not None and ev.room_id == sess.room_id:
                    issues.append(ValidationIssue("error", "fixed_event", f"Session overlaps fixed event '{ev.title}' for room."))

    for (fac_id, day_key), cnt in faculty_day_periods.items():
        fac = faculty_by_id.get(fac_id)
        if fac and cnt > fac.max_periods_per_day:
            issues.append(
                ValidationIssue(
                    "error",
                    "load",
                    f"Faculty '{fac.name}' has {cnt} periods on {day_key}, exceeding daily limit {fac.max_periods_per_day}.",
                    entity=fac.name,
                )
            )
    for fac_id, cnt in faculty_week_periods.items():
        fac = faculty_by_id.get(fac_id)
        if fac and fac.max_periods_per_week is not None and cnt > fac.max_periods_per_week:
            issues.append(
                ValidationIssue(
                    "error",
                    "load",
                    f"Faculty '{fac.name}' has {cnt} periods/week, exceeding weekly limit {fac.max_periods_per_week}.",
                    entity=fac.name,
                )
            )

    for (cid, sid), (required_periods, _) in reqs.items():
        actual = placed_counts.get((cid, sid), 0)
        if actual != required_periods:
            cname = cohort_by_id[cid].name if cid in cohort_by_id else str(cid)
            sname = subject_by_id[sid].name if sid in subject_by_id else str(sid)
            issues.append(
                ValidationIssue(
                    "error",
                    "demand",
                    f"{cname} requires {required_periods} periods of '{sname}', but {actual} were scheduled.",
                    entity=f"{cname} / {sname}",
                )
            )

    teachable_slots = sorted([s for s in time_slots if s.is_teachable], key=lambda s: s.slot_order)
    soft_score, breakdown = score_soft_preferences(
        sessions, days, teachable_slots, reqs, preferences or SoftPreferences()
    )
    return issues, soft_score, breakdown
