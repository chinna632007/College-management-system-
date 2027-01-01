"""Course Outcome (CO) mid-term marks mapping and SQLite persistence."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import sqlite3

from db import get_connection
from question_paper import list_exam_syllabus


@dataclass(frozen=True)
class MidPaperQuestion:
    key: str
    label: str
    section: str
    max_marks: float
    or_group: str | None = None


MID_PAPER_QUESTIONS: tuple[MidPaperQuestion, ...] = (
    MidPaperQuestion("1a", "1(a)", "A", 1.0),
    MidPaperQuestion("1b", "1(b)", "A", 1.0),
    MidPaperQuestion("1c", "1(c)", "A", 1.0),
    MidPaperQuestion("1d", "1(d)", "A", 1.0),
    MidPaperQuestion("2", "2", "A", 3.0),
    MidPaperQuestion("3", "3", "A", 3.0),
    MidPaperQuestion("4", "4", "A", 3.0),
    MidPaperQuestion("5", "5", "A", 3.0),
    MidPaperQuestion("6a", "6(a)", "B", 8.0, "6"),
    MidPaperQuestion("6b", "6(b)", "B", 8.0, "6"),
    MidPaperQuestion("7a", "7(a)", "B", 8.0, "7"),
    MidPaperQuestion("7b", "7(b)", "B", 8.0, "7"),
    MidPaperQuestion("8a", "8(a)", "B", 8.0, "8"),
    MidPaperQuestion("8b", "8(b)", "B", 8.0, "8"),
)

QUESTIONS_BY_KEY: dict[str, MidPaperQuestion] = {
    question.key: question for question in MID_PAPER_QUESTIONS
}

CO_OPTIONS: tuple[str, ...] = ("CO1", "CO2", "CO3", "CO4", "CO5", "CO6")
SHIFTS: tuple[str, ...] = ("1st Shift", "2nd Shift")
MID_EXAMS: tuple[str, ...] = ("Mid 1", "Mid 2", "Mid 3")
ASSIGNMENT_MAX_MARKS = 5.0
EC_MAX_MARKS = 5.0  # shortcut: adjust if EC1/EC2 use a different max score


def exams_for_subject(subject_code: str, semester: int | None = None) -> tuple[str, ...]:
    """Return the mid exams defined for a subject (3 mids for 1st year, 2 for semesters)."""
    code = subject_code.strip().upper()
    if code:
        rows = list_exam_syllabus(code)
        if rows:
            return tuple(row.exam_name for row in rows)
    if semester == 1:
        return ("Mid 1", "Mid 2", "Mid 3")
    return ("Mid 1", "Mid 2")


def assignment_count_for_exam(subject_code: str, mid_exam: str) -> int:
    """Return how many 5-mark assignments a mid exam has based on its syllabus chapter count."""
    code = subject_code.strip().upper()
    if code and mid_exam.strip():
        rows = list_exam_syllabus(code, mid_exam.strip())
        if rows and rows[0].chapter_numbers.strip():
            chapters = [c.strip() for c in rows[0].chapter_numbers.split(",") if c.strip()]
            if chapters:
                return len(chapters)
    return 3


def co_options_for_exam(subject_code: str, mid_exam: str) -> tuple[str, ...]:
    """Return only valid CO labels (CO1–CO6) covered by this mid exam's syllabus chapters."""
    code = subject_code.strip().upper()
    if code and mid_exam.strip():
        rows = list_exam_syllabus(code, mid_exam.strip())
        if rows and rows[0].chapter_numbers.strip():
            cos = []
            for part in rows[0].chapter_numbers.split(","):
                token = part.strip()
                if token.isdigit():
                    label = f"CO{int(token)}"
                    if label in CO_OPTIONS and label not in cos:
                        cos.append(label)
            if cos:
                return tuple(cos)
    return CO_OPTIONS


@dataclass(frozen=True)
class RecordedExamSummary:
    academic_year: str
    semester: int
    shift: str
    subject_code: str
    mid_exam: str
    student_count: int
    updated_at: str


@dataclass(frozen=True)
class StudentCOMarks:
    pin: str
    marks: dict[str, float | None]
    assignments: dict[str, float | None] = field(default_factory=dict)
    ec1: float | None = None
    ec2: float | None = None


def default_question_cos() -> dict[str, str]:
    """Return the default CO assignment for every question in the 40-mark mid paper."""
    return {question.key: "CO1" for question in MID_PAPER_QUESTIONS}


def normalize_question_cos(raw: Mapping[str, str] | None) -> dict[str, str]:
    """Return a complete question->CO map containing only valid keys and CO labels."""
    result = default_question_cos()
    if not raw:
        return result
    for key in result:
        value = (raw.get(key) or "").strip().upper()
        if value in CO_OPTIONS:
            result[key] = value
    return result


def parse_mark(raw: str | float | int | None, max_marks: float) -> float | None:
    """Parse a student mark cell value; raise ValueError if negative or above max_marks."""
    if raw is None:
        return None
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        value = float(text)
    else:
        value = float(raw)
    if value < 0 or value > max_marks:
        raise ValueError(f"Marks must be between 0 and {format_mark(max_marks)}.")
    return round(value, 2)


def format_mark(value: float | None) -> str:
    """Format a mark cleanly without trailing '.0' for whole numbers."""
    if value is None:
        return ""
    if float(value).is_integer():
        return str(int(value))
    return f"{value:.2f}".rstrip("0").rstrip(".")


def compute_student_totals(
    question_cos: Mapping[str, str],
    marks: Mapping[str, float | None],
) -> tuple[float, dict[str, float]]:
    """Compute total marks (out of 40, taking max of each Section B OR pair) and CO breakdown."""
    cos = normalize_question_cos(question_cos)
    total = 0.0
    co_totals: dict[str, float] = {}

    for question in MID_PAPER_QUESTIONS:
        if question.or_group is not None:
            continue
        score = marks.get(question.key)
        if score is not None:
            total += score
            co = cos[question.key]
            co_totals[co] = co_totals.get(co, 0.0) + score

    for group in ("6", "7", "8"):
        a_key, b_key = f"{group}a", f"{group}b"
        a_val = marks.get(a_key)
        b_val = marks.get(b_key)
        if a_val is None and b_val is None:
            continue
        if b_val is None or (a_val is not None and a_val >= b_val):
            chosen_val = a_val or 0.0
            chosen_co = cos[a_key]
        else:
            chosen_val = b_val
            chosen_co = cos[b_key]
        total += chosen_val
        co_totals[chosen_co] = co_totals.get(chosen_co, 0.0) + chosen_val

    return round(total, 2), {co: round(val, 2) for co, val in co_totals.items()}


class COMarksStore:
    """SQLite persistence for mid-term CO mappings and student marks by PIN."""

    def __init__(
        self,
        connection_factory: Callable[[], sqlite3.Connection] = get_connection,
    ) -> None:
        self._connect = connection_factory

    def _open(self) -> sqlite3.Connection:
        conn = self._connect()
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def ensure_schema(self) -> None:
        with closing(self._open()) as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS co_exam_configs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    academic_year TEXT NOT NULL,
                    semester INTEGER NOT NULL,
                    shift TEXT NOT NULL,
                    subject_code TEXT NOT NULL,
                    mid_exam TEXT NOT NULL,
                    question_cos_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE (academic_year, semester, shift, subject_code, mid_exam)
                );

                CREATE TABLE IF NOT EXISTS co_student_marks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    exam_id INTEGER NOT NULL REFERENCES co_exam_configs(id) ON DELETE CASCADE,
                    pin TEXT NOT NULL,
                    marks_json TEXT NOT NULL,
                    assignments_json TEXT NOT NULL DEFAULT '{}',
                    updated_at TEXT NOT NULL,
                    UNIQUE (exam_id, pin)
                );

                CREATE TABLE IF NOT EXISTS student_ec_activities (
                    pin TEXT PRIMARY KEY,
                    ec1 REAL,
                    ec2 REAL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS co_mid_formats (
                    academic_year TEXT NOT NULL,
                    semester INTEGER NOT NULL,
                    subject_code TEXT NOT NULL,
                    mid_exam TEXT NOT NULL,
                    question_cos_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (academic_year, semester, subject_code, mid_exam)
                );
                """
            )
            columns = {
                row[1] for row in conn.execute("PRAGMA table_info(co_student_marks)")
            }
            if "assignments_json" not in columns:
                conn.execute(
                    "ALTER TABLE co_student_marks ADD COLUMN assignments_json TEXT NOT NULL DEFAULT '{}'"
                )
            if "ec1" not in columns:
                conn.execute("ALTER TABLE co_student_marks ADD COLUMN ec1 REAL")
            if "ec2" not in columns:
                conn.execute("ALTER TABLE co_student_marks ADD COLUMN ec2 REAL")
            # Backfill shared mid-level CO formats from any existing shift-level configs.
            conn.execute(
                """
                INSERT OR IGNORE INTO co_mid_formats (
                    academic_year, semester, subject_code, mid_exam,
                    question_cos_json, updated_at
                )
                SELECT academic_year, semester, subject_code, mid_exam,
                       question_cos_json, updated_at
                FROM co_exam_configs
                ORDER BY updated_at DESC
                """
            )
            conn.commit()

    def _now(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    def _get_or_create_exam_id(
        self,
        conn: sqlite3.Connection,
        academic_year: str,
        semester: int,
        shift: str,
        subject_code: str,
        mid_exam: str,
    ) -> int:
        row = conn.execute(
            """
            SELECT id FROM co_exam_configs
            WHERE academic_year = ? AND semester = ? AND shift = ?
              AND subject_code = ? AND mid_exam = ?
            """,
            (academic_year, semester, shift, subject_code, mid_exam),
        ).fetchone()
        if row:
            return int(row[0])
        cursor = conn.execute(
            """
            INSERT INTO co_exam_configs (
                academic_year, semester, shift, subject_code, mid_exam,
                question_cos_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                academic_year,
                semester,
                shift,
                subject_code,
                mid_exam,
                json.dumps(default_question_cos()),
                self._now(),
            ),
        )
        return int(cursor.lastrowid)

    def list_recorded_exams(self) -> list[RecordedExamSummary]:
        self.ensure_schema()
        with closing(self._open()) as conn:
            rows = conn.execute(
                """
                SELECT e.academic_year, e.semester, e.shift, e.subject_code,
                       e.mid_exam, COUNT(s.id) AS student_count, e.updated_at
                FROM co_exam_configs e
                LEFT JOIN co_student_marks s ON s.exam_id = e.id
                GROUP BY e.id
                ORDER BY e.updated_at DESC
                """
            ).fetchall()
            return [
                RecordedExamSummary(
                    academic_year=str(r[0]),
                    semester=int(r[1]),
                    shift=str(r[2]),
                    subject_code=str(r[3]),
                    mid_exam=str(r[4]),
                    student_count=int(r[5]),
                    updated_at=str(r[6]),
                )
                for r in rows
            ]

    def delete_exam(
        self,
        academic_year: str,
        semester: int,
        shift: str,
        subject_code: str,
        mid_exam: str,
    ) -> None:
        self.ensure_schema()
        with closing(self._open()) as conn:
            conn.execute(
                """
                DELETE FROM co_exam_configs
                WHERE academic_year = ? AND semester = ? AND shift = ?
                  AND subject_code = ? AND mid_exam = ?
                """,
                (academic_year, semester, shift, subject_code, mid_exam),
            )
            conn.commit()

    def get_student_ec(self, pin: str) -> tuple[float | None, float | None]:
        self.ensure_schema()
        with closing(self._open()) as conn:
            row = conn.execute(
                "SELECT ec1, ec2 FROM student_ec_activities WHERE pin = ?",
                (pin.strip(),),
            ).fetchone()
            if not row:
                return None, None
            return (
                None if row[0] is None else float(row[0]),
                None if row[1] is None else float(row[1]),
            )

    def upsert_student_ec(
        self,
        pin: str,
        ec1: float | None,
        ec2: float | None,
    ) -> None:
        clean_pin = pin.strip()
        if not clean_pin:
            raise ValueError("PIN number is required.")
        self.ensure_schema()
        clean_ec1 = parse_mark(ec1, EC_MAX_MARKS)
        clean_ec2 = parse_mark(ec2, EC_MAX_MARKS)
        with closing(self._open()) as conn:
            conn.execute(
                """
                INSERT INTO student_ec_activities (pin, ec1, ec2, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(pin) DO UPDATE SET
                    ec1 = excluded.ec1,
                    ec2 = excluded.ec2,
                    updated_at = excluded.updated_at
                """,
                (clean_pin, clean_ec1, clean_ec2, self._now()),
            )
            conn.commit()

    def has_co_format(
        self,
        academic_year: str,
        semester: int,
        shift: str,
        subject_code: str,
        mid_exam: str,
    ) -> bool:
        """Return True if a CO format has been saved for this mid paper (shared across shifts)."""
        self.ensure_schema()
        with closing(self._open()) as conn:
            row = conn.execute(
                """
                SELECT 1 FROM co_mid_formats
                WHERE academic_year = ? AND semester = ?
                  AND subject_code = ? AND mid_exam = ?
                """,
                (academic_year, semester, subject_code, mid_exam),
            ).fetchone()
            return row is not None

    def load_exam(
        self,
        academic_year: str,
        semester: int,
        shift: str,
        subject_code: str,
        mid_exam: str,
    ) -> tuple[dict[str, str], list[StudentCOMarks]]:
        self.ensure_schema()
        with closing(self._open()) as conn:
            fmt_row = conn.execute(
                """
                SELECT question_cos_json FROM co_mid_formats
                WHERE academic_year = ? AND semester = ?
                  AND subject_code = ? AND mid_exam = ?
                """,
                (academic_year, semester, subject_code, mid_exam),
            ).fetchone()
            row = conn.execute(
                """
                SELECT id, question_cos_json FROM co_exam_configs
                WHERE academic_year = ? AND semester = ? AND shift = ?
                  AND subject_code = ? AND mid_exam = ?
                """,
                (academic_year, semester, shift, subject_code, mid_exam),
            ).fetchone()
            if fmt_row:
                question_cos = normalize_question_cos(json.loads(fmt_row[0]))
            elif row:
                question_cos = normalize_question_cos(json.loads(row[1]))
            else:
                question_cos = default_question_cos()
            if not row:
                return question_cos, []
            exam_id = int(row[0])
            student_rows = conn.execute(
                """
                SELECT s.pin, s.marks_json, s.assignments_json,
                       s.ec1, s.ec2
                FROM co_student_marks s
                WHERE s.exam_id = ?
                ORDER BY s.pin COLLATE NOCASE
                """,
                (exam_id,),
            ).fetchall()
            students: list[StudentCOMarks] = []
            for pin, raw_marks, raw_assignments, ec1, ec2 in student_rows:
                parsed = json.loads(raw_marks)
                marks = {
                    q.key: (
                        None
                        if parsed.get(q.key) is None
                        else float(parsed[q.key])
                    )
                    for q in MID_PAPER_QUESTIONS
                }
                parsed_assign = json.loads(raw_assignments or "{}")
                assignments = {
                    k: (None if v is None else float(v))
                    for k, v in parsed_assign.items()
                }
                students.append(
                    StudentCOMarks(
                        pin=str(pin),
                        marks=marks,
                        assignments=assignments,
                        ec1=None if ec1 is None else float(ec1),
                        ec2=None if ec2 is None else float(ec2),
                    )
                )
            return question_cos, students

    def save_question_cos(
        self,
        academic_year: str,
        semester: int,
        shift: str,
        subject_code: str,
        mid_exam: str,
        question_cos: Mapping[str, str],
    ) -> None:
        self.ensure_schema()
        normalized = normalize_question_cos(question_cos)
        now = self._now()
        payload = json.dumps(normalized)
        with closing(self._open()) as conn:
            conn.execute(
                """
                INSERT INTO co_mid_formats (
                    academic_year, semester, subject_code, mid_exam,
                    question_cos_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(academic_year, semester, subject_code, mid_exam) DO UPDATE SET
                    question_cos_json = excluded.question_cos_json,
                    updated_at = excluded.updated_at
                """,
                (academic_year, semester, subject_code, mid_exam, payload, now),
            )
            exam_id = self._get_or_create_exam_id(
                conn, academic_year, semester, shift, subject_code, mid_exam
            )
            conn.execute(
                """
                UPDATE co_exam_configs
                SET question_cos_json = ?, updated_at = ?
                WHERE academic_year = ? AND semester = ?
                  AND subject_code = ? AND mid_exam = ?
                """,
                (payload, now, academic_year, semester, subject_code, mid_exam),
            )
            conn.execute(
                "UPDATE co_exam_configs SET updated_at = ? WHERE id = ?",
                (now, exam_id),
            )
            conn.commit()

    def upsert_student_marks(
        self,
        academic_year: str,
        semester: int,
        shift: str,
        subject_code: str,
        mid_exam: str,
        pin: str,
        marks: Mapping[str, float | None],
        assignments: Mapping[str, float | None] | None = None,
        ec1: float | None = None,
        ec2: float | None = None,
        update_ec: bool = False,
    ) -> None:
        clean_pin = pin.strip()
        if not clean_pin:
            raise ValueError("PIN number is required.")
        self.ensure_schema()
        clean_marks = {
            q.key: parse_mark(marks.get(q.key), q.max_marks)
            for q in MID_PAPER_QUESTIONS
        }
        clean_assignments = {
            k: parse_mark(v, ASSIGNMENT_MAX_MARKS)
            for k, v in (assignments or {}).items()
        }
        now = self._now()
        with closing(self._open()) as conn:
            exam_id = self._get_or_create_exam_id(
                conn, academic_year, semester, shift, subject_code, mid_exam
            )
            clean_ec1 = parse_mark(ec1, EC_MAX_MARKS) if (update_ec or ec1 is not None) else None
            clean_ec2 = parse_mark(ec2, EC_MAX_MARKS) if (update_ec or ec2 is not None) else None
            if update_ec or ec1 is not None or ec2 is not None:
                conn.execute(
                    """
                    INSERT INTO co_student_marks (
                        exam_id, pin, marks_json, assignments_json, ec1, ec2, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(exam_id, pin) DO UPDATE SET
                        marks_json = excluded.marks_json,
                        assignments_json = excluded.assignments_json,
                        ec1 = excluded.ec1,
                        ec2 = excluded.ec2,
                        updated_at = excluded.updated_at
                    """,
                    (
                        exam_id,
                        clean_pin,
                        json.dumps(clean_marks),
                        json.dumps(clean_assignments),
                        clean_ec1,
                        clean_ec2,
                        now,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO co_student_marks (
                        exam_id, pin, marks_json, assignments_json, updated_at
                    ) VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(exam_id, pin) DO UPDATE SET
                        marks_json = excluded.marks_json,
                        assignments_json = excluded.assignments_json,
                        updated_at = excluded.updated_at
                    """,
                    (
                        exam_id,
                        clean_pin,
                        json.dumps(clean_marks),
                        json.dumps(clean_assignments),
                        now,
                    ),
                )
            conn.execute(
                "UPDATE co_exam_configs SET updated_at = ? WHERE id = ?",
                (now, exam_id),
            )
            conn.commit()

    def delete_student_marks(
        self,
        academic_year: str,
        semester: int,
        shift: str,
        subject_code: str,
        mid_exam: str,
        pin: str,
    ) -> None:
        self.ensure_schema()
        with closing(self._open()) as conn:
            row = conn.execute(
                """
                SELECT id FROM co_exam_configs
                WHERE academic_year = ? AND semester = ? AND shift = ?
                  AND subject_code = ? AND mid_exam = ?
                """,
                (academic_year, semester, shift, subject_code, mid_exam),
            ).fetchone()
            if not row:
                return
            conn.execute(
                "DELETE FROM co_student_marks WHERE exam_id = ? AND pin = ?",
                (int(row[0]), pin.strip()),
            )
            conn.commit()
