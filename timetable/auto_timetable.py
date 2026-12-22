"""Conflict-free automatic timetable generator for DB-assigned faculty & subjects.

Rules:
- Each period is 50 minutes (7 periods/day, Mon-Sat, lunch break after P4).
- Morning: 09:30–12:50 (P1–P4); Lunch: 12:50–14:00; Afternoon: 14:00–16:30 (P5–P7).
- No faculty member can teach two classes at the same (day, period), across all semesters & shifts.
- No (curriculum, semester, shift) can have two subjects at the same (day, period).
- Lab subjects are scheduled in 3 consecutive periods (never crossing lunch).
- Theory subjects are scheduled in 2-period blocks (or 1-period fallback when needed).
- Respects each faculty member's max_periods_per_day.
- Uses 1-step ejection/swap repair and intra-session compaction to avoid dead-ends and gaps.
- When a class has all 39 official subject periods placed, fills the remaining 3 slots with Activities.
"""

from __future__ import annotations

from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from datetime import date
import random

from db import get_connection

DAYS: tuple[str, ...] = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
)

SHIFTS: tuple[str, ...] = ("1st Shift", "2nd Shift")

PERIOD_MINUTES = 50
PERIOD_TIMINGS: tuple[tuple[int, str], ...] = (
    (1, "09:30–10:20"),
    (2, "10:20–11:10"),
    (3, "11:10–12:00"),
    (4, "12:00–12:50"),
    (5, "14:00–14:50"),
    (6, "14:50–15:40"),
    (7, "15:40–16:30"),
)
LUNCH_LABEL = "Lunch\n12:50–14:00"
LUNCH_AFTER_PERIOD = 4
ACTIVITIES_STAFF_ID = "__ACT__"

# Contiguous period blocks that do not cross the lunch break (P4 -> P5).
_BLOCKS_BY_LEN: dict[int, tuple[tuple[int, ...], ...]] = {
    3: ((1, 2, 3), (2, 3, 4), (5, 6, 7)),
    2: ((1, 2), (2, 3), (3, 4), (5, 6), (6, 7)),
    1: ((1,), (2,), (3,), (4,), (5,), (6,), (7,)),
}

LAB_PERIODS_PER_WEEK = 3
THEORY_PERIODS_PER_WEEK = 4
OFFICIAL_SUBJECT_PERIODS_PER_WEEK = 39


@dataclass(frozen=True)
class AssignedSubject:
    curriculum: str
    semester: int
    subject_code: str
    subject_name: str
    is_lab: bool
    staff_id: str
    staff_name: str
    max_periods_per_day: int = 6
    weekly_periods: int | None = None
    shift: str = "1st Shift"


@dataclass(frozen=True)
class TimetableEntry:
    curriculum: str
    semester: int
    day: str
    period: int
    subject_code: str
    subject_name: str
    staff_id: str
    staff_name: str
    is_lab: bool
    shift: str = "1st Shift"


@dataclass(frozen=True)
class AutoScheduleResult:
    entries: list[TimetableEntry]
    conflicts: list[str]


@dataclass
class _PlacedBlock:
    item: AssignedSubject
    day: str
    periods: tuple[int, ...]


def _split_into_blocks(total: int, is_lab: bool) -> list[int]:
    """Split a subject's weekly periods into 3p lab blocks or 2p/1p theory blocks."""
    blocks: list[int] = []
    remaining = max(1, total)
    if is_lab:
        while remaining >= 3:
            blocks.append(3)
            remaining -= 3
        if remaining > 0:
            blocks.append(remaining)
        return blocks
    while remaining >= 2:
        blocks.append(2)
        remaining -= 2
    if remaining == 1:
        blocks.append(1)
    return blocks


def generate_auto_schedule(assignments: list[AssignedSubject]) -> AutoScheduleResult:
    """Assign weekly sessions across all semesters & shifts with zero overlaps."""
    if not assignments:
        return AutoScheduleResult(entries=[], conflicts=[])

    staff_load: dict[str, int] = defaultdict(int)
    staff_info: dict[str, tuple[str, int]] = {}
    class_target_periods: dict[tuple[str, int, str], int] = defaultdict(int)

    for item in assignments:
        target = item.weekly_periods or (
            LAB_PERIODS_PER_WEEK if item.is_lab else THEORY_PERIODS_PER_WEEK
        )
        staff_load[item.staff_id] += target
        staff_info[item.staff_id] = (item.staff_name, item.max_periods_per_day)
        class_target_periods[(item.curriculum, item.semester, item.shift)] += target

    tasks: list[tuple[int, AssignedSubject, int]] = []
    for item in assignments:
        target = item.weekly_periods or (
            LAB_PERIODS_PER_WEEK if item.is_lab else THEORY_PERIODS_PER_WEEK
        )
        for block_len in _split_into_blocks(target, item.is_lab):
            priority = 0 if block_len == 3 else (1 if block_len == 2 else 2)
            tasks.append((priority, item, block_len))

    # Place hardest blocks first (3p labs, then 2p theory, heaviest faculty first),
    # with a random tie-breaker so every regeneration shuffles subjects cleanly.
    tasks.sort(
        key=lambda t: (
            t[0],
            -staff_load[t[1].staff_id],
            random.random(),
        )
    )

    sem_owner: dict[tuple[str, int, str, str, int], _PlacedBlock] = {}
    staff_owner: dict[tuple[str, str, int], _PlacedBlock] = {}
    staff_day_count: dict[tuple[str, str], int] = defaultdict(int)
    sem_day_count: dict[tuple[str, int, str, str], int] = defaultdict(int)
    subj_day_count: dict[tuple[str, int, str, str, str], int] = defaultdict(int)
    placed_blocks: list[_PlacedBlock] = []

    def place_block(pb: _PlacedBlock) -> None:
        item = pb.item
        for p in pb.periods:
            sem_owner[(item.curriculum, item.semester, item.shift, pb.day, p)] = pb
            staff_owner[(item.staff_id, pb.day, p)] = pb
        staff_day_count[(item.staff_id, pb.day)] += len(pb.periods)
        sem_day_count[(item.curriculum, item.semester, item.shift, pb.day)] += len(pb.periods)
        subj_day_count[(item.curriculum, item.semester, item.shift, item.subject_code, pb.day)] += 1
        placed_blocks.append(pb)

    def unplace_block(pb: _PlacedBlock) -> None:
        item = pb.item
        for p in pb.periods:
            sem_owner.pop((item.curriculum, item.semester, item.shift, pb.day, p), None)
            staff_owner.pop((item.staff_id, pb.day, p), None)
        staff_day_count[(item.staff_id, pb.day)] -= len(pb.periods)
        sem_day_count[(item.curriculum, item.semester, item.shift, pb.day)] -= len(pb.periods)
        subj_day_count[(item.curriculum, item.semester, item.shift, item.subject_code, pb.day)] -= 1
        placed_blocks.remove(pb)

    def find_best_slot(item: AssignedSubject, block_len: int) -> tuple[str, tuple[int, ...]] | None:
        candidates: list[tuple[tuple[int, int, int, int, int, int, int], str, tuple[int, ...]]] = []
        for day_idx, day in enumerate(DAYS):
            if staff_day_count[(item.staff_id, day)] + block_len > item.max_periods_per_day:
                continue
            for block in _BLOCKS_BY_LEN[block_len]:
                if any((item.curriculum, item.semester, item.shift, day, p) in sem_owner for p in block):
                    continue
                if any((item.staff_id, day, p) in staff_owner for p in block):
                    continue
                session_start = 1 if block[0] <= LUNCH_AFTER_PERIOD else LUNCH_AFTER_PERIOD + 1
                session_end = LUNCH_AFTER_PERIOD if block[0] <= LUNCH_AFTER_PERIOD else 7
                if block[0] == session_start:
                    gap_penalty = 0
                elif (item.curriculum, item.semester, item.shift, day, block[0] - 1) in sem_owner:
                    gap_penalty = 0
                else:
                    gap_penalty = 1
                # Prefer finishing a partially filled half-day (e.g. filling P7 or P4)
                # over starting a brand-new half-day on another day while leaving holes.
                half_filled_before = sum(
                    1
                    for p in range(session_start, session_end + 1)
                    if (item.curriculum, item.semester, item.shift, day, p) in sem_owner
                )
                half_size = session_end - session_start + 1
                starts_new_half = 1 if half_filled_before == 0 else 0
                finishes_half = 0 if (half_filled_before + block_len == half_size) else 1
                same_subj_day = subj_day_count[(item.curriculum, item.semester, item.shift, item.subject_code, day)]
                score = (
                    gap_penalty,
                    same_subj_day,
                    0 if block[0] <= LUNCH_AFTER_PERIOD else 1,
                    starts_new_half,
                    finishes_half,
                    staff_day_count[(item.staff_id, day)],
                    random.random(),
                )
                candidates.append((score, day, block))
        if not candidates:
            return None
        candidates.sort(key=lambda c: c[0])
        return candidates[0][1], candidates[0][2]

    def try_place(item: AssignedSubject, block_len: int) -> bool:
        slot = find_best_slot(item, block_len)
        if slot is None:
            return False
        place_block(_PlacedBlock(item=item, day=slot[0], periods=slot[1]))
        return True

    def try_repair_place(item: AssignedSubject, block_len: int) -> bool:
        """1-step ejection/swap: evict up to 2 blocking sessions and re-place them elsewhere."""
        days_order = list(DAYS)
        random.shuffle(days_order)
        for day in days_order:
            blocks_order = list(_BLOCKS_BY_LEN[block_len])
            random.shuffle(blocks_order)
            for block in blocks_order:
                blockers: list[_PlacedBlock] = []
                seen_ids: set[int] = set()
                for p in block:
                    for owner in (
                        sem_owner.get((item.curriculum, item.semester, item.shift, day, p)),
                        staff_owner.get((item.staff_id, day, p)),
                    ):
                        if owner is not None and id(owner) not in seen_ids:
                            seen_ids.add(id(owner))
                            blockers.append(owner)
                if not blockers or len(blockers) > 2:
                    continue
                # Check faculty daily cap after removing any blocker belonging to the same teacher.
                freed_same_staff = sum(
                    len(b.periods)
                    for b in blockers
                    if b.day == day and b.item.staff_id == item.staff_id
                )
                if staff_day_count[(item.staff_id, day)] - freed_same_staff + block_len > item.max_periods_per_day:
                    continue
                for b in blockers:
                    unplace_block(b)
                new_pb = _PlacedBlock(item=item, day=day, periods=block)
                place_block(new_pb)

                re_placed: list[_PlacedBlock] = []
                ok = True
                for b in blockers:
                    slot = find_best_slot(b.item, len(b.periods))
                    if slot is None:
                        ok = False
                        break
                    moved = _PlacedBlock(item=b.item, day=slot[0], periods=slot[1])
                    place_block(moved)
                    re_placed.append(moved)
                if ok:
                    return True
                # Roll back failed swap cleanly.
                for moved in reversed(re_placed):
                    unplace_block(moved)
                unplace_block(new_pb)
                for b in blockers:
                    place_block(b)
        return False

    unplaced_by_subject: dict[tuple[str, int, str, str, str], int] = defaultdict(int)
    unplaced_classes: set[tuple[str, int, str]] = set()

    for _priority, item, block_len in tasks:
        if try_place(item, block_len) or try_repair_place(item, block_len):
            continue
        if not item.is_lab and block_len == 2:
            placed = sum(
                1 for _ in range(2)
                if try_place(item, 1) or try_repair_place(item, 1)
            )
            if placed < 2:
                missing = 2 - placed
                unplaced_by_subject[(item.curriculum, item.semester, item.shift, item.subject_code, item.staff_name)] += missing
                unplaced_classes.add((item.curriculum, item.semester, item.shift))
        else:
            unplaced_by_subject[(item.curriculum, item.semester, item.shift, item.subject_code, item.staff_name)] += block_len
            unplaced_classes.add((item.curriculum, item.semester, item.shift))

    # Compaction pass: slide blocks earlier within the same half-day to close avoidable gaps.
    changed = True
    passes = 0
    while changed and passes < 6:
        changed = False
        passes += 1
        for pb in list(placed_blocks):
            item = pb.item
            day = pb.day
            half_start = 1 if pb.periods[0] <= LUNCH_AFTER_PERIOD else LUNCH_AFTER_PERIOD + 1
            if pb.periods[0] == half_start:
                continue
            # Only slide if there is actually an empty slot before this block in the same half-day.
            has_gap_before = any(
                (item.curriculum, item.semester, item.shift, day, p) not in sem_owner
                for p in range(half_start, pb.periods[0])
            )
            if not has_gap_before:
                continue
            block_len = len(pb.periods)
            candidate_blocks = [
                b for b in _BLOCKS_BY_LEN[block_len]
                if half_start <= b[0] < pb.periods[0]
                and (b[-1] <= LUNCH_AFTER_PERIOD if half_start == 1 else b[0] > LUNCH_AFTER_PERIOD)
            ]
            unplace_block(pb)
            moved_to = None
            for cand in candidate_blocks:
                if any((item.curriculum, item.semester, item.shift, day, p) in sem_owner for p in cand):
                    continue
                if any((item.staff_id, day, p) in staff_owner for p in cand):
                    continue
                moved_to = cand
                break
            if moved_to is not None:
                place_block(_PlacedBlock(item=item, day=day, periods=moved_to))
                changed = True
            else:
                place_block(pb)

    # Afternoon pack pass: fill trailing empty P7 slots on partially filled afternoons
    # by splitting/moving an afternoon theory block so no day is left with an empty P7.
    for cls_key in list(class_target_periods.keys()):
        curr, sem, shift = cls_key
        for _ in range(len(DAYS)):
            p7_holes = [
                d for d in DAYS
                if (curr, sem, shift, d, 5) in sem_owner
                and (curr, sem, shift, d, 6) in sem_owner
                and (curr, sem, shift, d, 7) not in sem_owner
            ]
            if not p7_holes:
                break
            moved = False
            for d2 in reversed(DAYS):
                if (curr, sem, shift, d2, 7) in sem_owner:
                    continue
                pb5 = sem_owner.get((curr, sem, shift, d2, 5))
                if pb5 is None or pb5.item.is_lab:
                    continue
                if len(pb5.periods) == 2 and pb5.periods != (5, 6):
                    continue
                if len(pb5.periods) not in (1, 2):
                    continue
                # Pick any P7 holes on other days where this teacher is free.
                targets = [
                    h for h in p7_holes
                    if h != d2
                    and (pb5.item.staff_id, h, 7) not in staff_owner
                    and staff_day_count[(pb5.item.staff_id, h)] + 1 <= pb5.item.max_periods_per_day
                ][: len(pb5.periods)]
                if len(targets) < len(pb5.periods):
                    continue
                unplace_block(pb5)
                for td in targets:
                    place_block(_PlacedBlock(item=pb5.item, day=td, periods=(7,)))
                moved = True
                break
            if not moved:
                break

    class_placed_counts: dict[tuple[str, int, str], int] = defaultdict(int)
    for pb in placed_blocks:
        it = pb.item
        class_placed_counts[(it.curriculum, it.semester, it.shift)] += len(pb.periods)

    # For complete C-23 semesters (39/39 subject periods placed), fill the official 3 Activities slots.
    # Avoid putting Activities at the same (day, period) across shifts of the same semester.
    activity_entries: list[TimetableEntry] = []
    activity_used: dict[tuple[str, int], set[tuple[str, int]]] = defaultdict(set)
    for cls_key, total_target in sorted(class_target_periods.items()):
        if cls_key in unplaced_classes:
            continue
        if total_target == OFFICIAL_SUBJECT_PERIODS_PER_WEEK and class_placed_counts[cls_key] == total_target:
            curr, sem, shift = cls_key
            used_other_shifts = activity_used[(curr, sem)]
            free_slots = [
                (day, p)
                for day in reversed(DAYS)
                for p in reversed([pt[0] for pt in PERIOD_TIMINGS])
                if (curr, sem, shift, day, p) not in sem_owner
            ]
            # Randomly place Activities into ANY 3-period window (morning P1-P3 / P2-P4
            # or afternoon P5-P7) on any day Mon-Sat, swapping the occupying block(s)
            # into the trailing free slots when free of teacher conflicts.
            target_day = free_slots[0][0] if free_slots else None
            target_periods = (
                tuple(sorted(p for d, p in free_slots if d == target_day))
                if len(free_slots) == 3 and target_day is not None
                else ()
            )
            swap_options: list[tuple[str, tuple[int, ...], list[_PlacedBlock]] | None] = []
            if len(free_slots) == 3 and not any(slot in used_other_shifts for slot in free_slots):
                swap_options.append(None)  # keep trailing free slots directly
            if len(target_periods) == 3 and target_day is not None:
                for cand_day in DAYS:
                    for cand_block in _BLOCKS_BY_LEN[3]:
                        if cand_day == target_day and cand_block == target_periods:
                            continue
                        if any((cand_day, p) in used_other_shifts for p in cand_block):
                            continue
                        # Collect all placed blocks occupying this 3-period window in this shift.
                        occupying: list[_PlacedBlock] = []
                        seen: set[int] = set()
                        clean_fit = True
                        for p in cand_block:
                            pb = sem_owner.get((curr, sem, shift, cand_day, p))
                            if pb is None:
                                continue
                            if any(op not in cand_block for op in pb.periods):
                                # A block extends outside cand_block; skip this window.
                                clean_fit = False
                                break
                            if id(pb) not in seen:
                                seen.add(id(pb))
                                occupying.append(pb)
                        if not clean_fit or not occupying:
                            continue
                        # Verify every displaced block's teacher is free at its mapped trailing slot(s).
                        offset = 0
                        can_move = True
                        staff_delta: dict[str, int] = defaultdict(int)
                        for pb in occupying:
                            mapped = target_periods[offset : offset + len(pb.periods)]
                            offset += len(pb.periods)
                            if any((pb.item.staff_id, target_day, mp) in staff_owner for mp in mapped):
                                can_move = False
                                break
                            freed = len(pb.periods) if pb.day == target_day else 0
                            staff_delta[pb.item.staff_id] += len(pb.periods) - freed
                            if (
                                staff_day_count[(pb.item.staff_id, target_day)] + staff_delta[pb.item.staff_id]
                                > pb.item.max_periods_per_day
                            ):
                                can_move = False
                                break
                        if can_move:
                            swap_options.append((cand_day, cand_block, occupying))

            if swap_options:
                pick = random.choice(swap_options)
                if pick is not None:
                    cand_day, cand_block, occupying = pick
                    for pb in occupying:
                        unplace_block(pb)
                    offset = 0
                    for pb in occupying:
                        mapped = target_periods[offset : offset + len(pb.periods)]
                        offset += len(pb.periods)
                        place_block(_PlacedBlock(item=pb.item, day=target_day, periods=mapped))
                    free_slots = [(cand_day, p) for p in cand_block]
                chosen = free_slots[:3]
            else:
                non_overlapping = [slot for slot in free_slots if slot not in used_other_shifts]
                overlapping = [slot for slot in free_slots if slot in used_other_shifts]
                chosen = (non_overlapping + overlapping)[:3]
            for day, p in chosen:
                used_other_shifts.add((day, p))
                activity_entries.append(
                    TimetableEntry(
                        curriculum=curr,
                        semester=sem,
                        day=day,
                        period=p,
                        subject_code="ACT",
                        subject_name="Activities",
                        staff_id=ACTIVITIES_STAFF_ID,
                        staff_name="—",
                        is_lab=False,
                        shift=shift,
                    )
                )

    entries: list[TimetableEntry] = list(activity_entries)
    for pb in placed_blocks:
        it = pb.item
        for p in pb.periods:
            entries.append(
                TimetableEntry(
                    curriculum=it.curriculum,
                    semester=it.semester,
                    day=pb.day,
                    period=p,
                    subject_code=it.subject_code,
                    subject_name=it.subject_name,
                    staff_id=it.staff_id,
                    staff_name=it.staff_name,
                    is_lab=it.is_lab,
                    shift=it.shift,
                )
            )

    conflicts: list[str] = []
    # Summarize overloaded faculty first so the root cause is immediately obvious.
    for sid, needed in sorted(staff_load.items(), key=lambda x: -x[1]):
        sname, max_p = staff_info[sid]
        max_week = max_p * len(DAYS)
        if needed > max_week:
            conflicts.append(
                f"{sname} overloaded: {needed}p assigned across 2 shifts (max {max_week}p/wk, "
                f"{needed - max_week}p over limit)."
            )
    for (curr, sem, shift, code, sname), missing in sorted(unplaced_by_subject.items()):
        conflicts.append(f"{code} (Sem {sem} · {shift}, {sname}): {missing}p unplaced.")

    day_rank = {d: i for i, d in enumerate(DAYS)}
    entries.sort(key=lambda e: (e.curriculum, e.semester, e.shift, day_rank.get(e.day, 99), e.period))
    return AutoScheduleResult(entries=entries, conflicts=conflicts)


def third_year_half_for_date(target: date | None = None) -> str:
    """Return the 3rd-year rotation half from calendar date.

    - May 15 to Nov 14 -> 'H1' (Shift 1: Sem 6 IT, Shift 2: Sem 5 campus).
    - Nov 15 to May 14 -> 'H2' (Shift 2: Sem 6 IT, Shift 1: Sem 5 campus).
    """
    d = target or date.today()
    md = (d.month, d.day)
    return "H1" if (5, 15) <= md < (11, 15) else "H2"


def active_sem5_shift(third_year_half: str | None = None) -> str:
    """Return the active on-campus shift for 5th semester."""
    half = third_year_half if third_year_half in {"H1", "H2"} else third_year_half_for_date()
    return "2nd Shift" if half == "H1" else "1st Shift"


def shifts_for_semester(semester: int, third_year_half: str | None = None) -> tuple[str, ...]:
    if semester == 5:
        return (active_sem5_shift(third_year_half),)
    if semester == 6:
        return ()
    return SHIFTS


def load_assigned_subjects(conn, third_year_half: str = "H1") -> list[AssignedSubject]:
    """Load faculty->subject assignments and expand to active shift(s).

    Sem 1/3/4 expand to both shifts; Sem 5 expands only to the single active shift
    for the selected 3rd-year half. Never deletes or modifies any other table.
    """
    cols = {r[1] for r in conn.execute("PRAGMA table_info(subjects)")}
    has_wp = "weekly_periods" in cols
    wp_expr = "sub.weekly_periods" if has_wp else "NULL"
    rows = conn.execute(
        f"""
        SELECT DISTINCT
               fs.curriculum,
               sub.semester,
               fs.subject_code,
               sub.subject_name,
               CASE
                   WHEN EXISTS (
                       SELECT 1 FROM topics t
                       WHERE t.curriculum = fs.curriculum
                         AND t.subject_code = fs.subject_code
                         AND t.topic_type = 'lab'
                   )
                   OR LOWER(sub.subject_name) LIKE '%lab%'
                   THEN 1 ELSE 0
               END AS is_lab,
               st.staff_id,
               st.name,
               st.max_periods_per_day,
               {wp_expr} AS weekly_periods
        FROM faculty_subjects fs
        JOIN subjects sub
          ON sub.curriculum = fs.curriculum AND sub.subject_code = fs.subject_code
        JOIN staff st
          ON st.staff_id = fs.staff_id
        WHERE sub.semester != 6
        ORDER BY fs.curriculum, sub.semester, fs.subject_code, st.staff_id
        """
    ).fetchall()
    expanded: list[AssignedSubject] = []
    for r in rows:
        sem = int(r[1])
        for shift in shifts_for_semester(sem, third_year_half):
            expanded.append(
                AssignedSubject(
                    curriculum=str(r[0]),
                    semester=sem,
                    subject_code=str(r[2]),
                    subject_name=str(r[3]),
                    is_lab=bool(r[4]),
                    staff_id=str(r[5]),
                    staff_name=str(r[6]),
                    max_periods_per_day=int(r[7] or 6),
                    weekly_periods=int(r[8]) if r[8] is not None else None,
                    shift=shift,
                )
            )
    return expanded


def ensure_auto_timetable_table(conn) -> None:
    existing = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='auto_timetable'"
    ).fetchone()
    if existing:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(auto_timetable)")}
        if "shift" not in cols:
            conn.execute("DROP TABLE auto_timetable")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS auto_timetable (
            curriculum TEXT NOT NULL,
            semester INTEGER NOT NULL,
            shift TEXT NOT NULL DEFAULT '1st Shift',
            day TEXT NOT NULL,
            period INTEGER NOT NULL,
            subject_code TEXT NOT NULL,
            subject_name TEXT NOT NULL,
            staff_id TEXT NOT NULL,
            staff_name TEXT NOT NULL,
            is_lab INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (curriculum, semester, shift, day, period)
        )
        """
    )


def ensure_settings_table(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
    )


def get_third_year_half() -> str:
    return third_year_half_for_date()


def set_third_year_half(half: str) -> None:
    value = "H2" if half == "H2" else "H1"
    with closing(get_connection()) as conn:
        ensure_settings_table(conn)
        conn.execute(
            """
            INSERT INTO app_settings (key, value) VALUES ('third_year_half', ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (value,),
        )
        conn.commit()


def rebuild_and_save_auto_timetable(third_year_half: str | None = None) -> AutoScheduleResult:
    """Recompute the conflict-free timetable from DB assignments and persist it.

    Only updates ``auto_timetable``; never deletes attendance, CO, semester, or assignment data.
    """
    half = third_year_half if third_year_half in {"H1", "H2"} else get_third_year_half()
    with closing(get_connection()) as conn:
        ensure_auto_timetable_table(conn)
        assignments = load_assigned_subjects(conn, third_year_half=half)
        result = generate_auto_schedule(assignments)
        conn.execute("DELETE FROM auto_timetable")
        conn.executemany(
            """
            INSERT INTO auto_timetable (
                curriculum, semester, shift, day, period,
                subject_code, subject_name, staff_id, staff_name, is_lab
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    e.curriculum, e.semester, e.shift, e.day, e.period,
                    e.subject_code, e.subject_name, e.staff_id, e.staff_name,
                    1 if e.is_lab else 0,
                )
                for e in result.entries
            ],
        )
        conn.commit()
    return result


def load_saved_auto_timetable() -> list[TimetableEntry]:
    with closing(get_connection()) as conn:
        ensure_auto_timetable_table(conn)
        rows = conn.execute(
            """
            SELECT curriculum, semester, shift, day, period,
                   subject_code, subject_name, staff_id, staff_name, is_lab
            FROM auto_timetable
            """
        ).fetchall()
    day_rank = {d: i for i, d in enumerate(DAYS)}
    entries = [
        TimetableEntry(
            curriculum=str(r[0]),
            semester=int(r[1]),
            shift=str(r[2] or "1st Shift"),
            day=str(r[3]),
            period=int(r[4]),
            subject_code=str(r[5]),
            subject_name=str(r[6]),
            staff_id=str(r[7]),
            staff_name=str(r[8]),
            is_lab=bool(r[9]),
        )
        for r in rows
    ]
    entries.sort(key=lambda e: (e.curriculum, e.semester, e.shift, day_rank.get(e.day, 99), e.period))
    return entries
