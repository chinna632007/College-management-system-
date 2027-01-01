"""SQLite CRUD store for curriculums, subjects, exam types, syllabus topics, and exam syllabus."""

from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
import sqlite3

from db import ensure_master_tables, get_connection


@dataclass(frozen=True)
class CurriculumRecord:
    curriculum: str
    start_year: int
    subject_count: int = 0
    exam_type_count: int = 0
    topic_count: int = 0
    exam_syllabus_count: int = 0


@dataclass(frozen=True)
class SubjectRecord:
    curriculum: str
    subject_code: str
    subject_name: str
    semester: int
    course_name: str
    programming_language: str = ""
    weekly_periods: int = 4


@dataclass(frozen=True)
class ExamTypeRecord:
    id: int
    curriculum: str
    semester: int
    exam_name: str
    max_marks: float


@dataclass(frozen=True)
class TopicRecord:
    id: int
    curriculum: str
    subject_code: str
    topic_code: str | None
    topic_index: str
    topic_type: str
    course_outcome: str | None
    parent_topic_code: str | None
    parent_topic_id: int | None
    title: str
    sort_order: int
    source_page: int


@dataclass(frozen=True)
class ExamSyllabusRecord:
    id: int
    curriculum: str
    subject_code: str
    exam_type_id: int
    exam_name: str
    semester: int
    syllabus_scope: str
    lo_start: str
    lo_end: str
    chapter_numbers: str
    topics_summary: str
    source_page: int


def _clean_text(value: object) -> str:
    return str(value or "").strip()


def _nullable_text(value: object) -> str | None:
    text = _clean_text(value)
    return text or None


def _table_names(conn: sqlite3.Connection) -> set[str]:
    return {
        str(row[0])
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }


def _has_column(conn: sqlite3.Connection, table: str, column: str) -> bool:
    return any(row[1] == column for row in conn.execute(f'PRAGMA table_info("{table}")'))


class CurriculumStore:
    """Thread-safe per-call SQLite store for all curriculum master tables."""

    def __init__(self) -> None:
        with closing(self._connect()):
            pass

    def _connect(self) -> sqlite3.Connection:
        conn = get_connection()
        ensure_master_tables(conn)
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    # ------------------------------------------------------------------
    # Curriculums
    # ------------------------------------------------------------------
    def list_curriculums(self) -> list[CurriculumRecord]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """
                SELECT
                    c.curriculum,
                    c.start_year,
                    (SELECT COUNT(*) FROM subjects s WHERE s.curriculum = c.curriculum),
                    (SELECT COUNT(*) FROM exam_types e WHERE e.curriculum = c.curriculum),
                    (SELECT COUNT(*) FROM topics t WHERE t.curriculum = c.curriculum),
                    (SELECT COUNT(*) FROM exam_syllabus es WHERE es.curriculum = c.curriculum)
                FROM curriculums c
                ORDER BY c.start_year, c.curriculum
                """
            ).fetchall()
        return [
            CurriculumRecord(
                curriculum=str(r[0]),
                start_year=int(r[1]),
                subject_count=int(r[2]),
                exam_type_count=int(r[3]),
                topic_count=int(r[4]),
                exam_syllabus_count=int(r[5]),
            )
            for r in rows
        ]

    def add_curriculum(self, curriculum: str, start_year: int) -> None:
        code = _clean_text(curriculum).upper()
        if not code:
            raise ValueError("Curriculum name is required.")
        year = int(start_year)
        if not (1990 <= year <= 2100):
            raise ValueError("Start year must be between 1990 and 2100.")
        with closing(self._connect()) as conn:
            try:
                conn.execute(
                    "INSERT INTO curriculums (curriculum, start_year) VALUES (?, ?)",
                    (code, year),
                )
                conn.commit()
            except sqlite3.IntegrityError as exc:
                msg = str(exc).lower()
                if "start_year" in msg:
                    raise ValueError(f"Start year {year} is already assigned to another curriculum.") from exc
                raise ValueError(f"Curriculum '{code}' already exists.") from exc

    def update_curriculum(
        self, original_curriculum: str, new_curriculum: str, start_year: int
    ) -> None:
        old_code = _clean_text(original_curriculum)
        code = _clean_text(new_curriculum).upper()
        if not old_code or not code:
            raise ValueError("Curriculum name is required.")
        year = int(start_year)
        if not (1990 <= year <= 2100):
            raise ValueError("Start year must be between 1990 and 2100.")

        with closing(self._connect()) as conn:
            if not conn.execute(
                "SELECT 1 FROM curriculums WHERE curriculum = ?", (old_code,)
            ).fetchone():
                raise ValueError(f"Curriculum '{old_code}' was not found.")

            if code == old_code:
                try:
                    conn.execute(
                        "UPDATE curriculums SET start_year = ? WHERE curriculum = ?",
                        (year, old_code),
                    )
                    conn.commit()
                except sqlite3.IntegrityError as exc:
                    raise ValueError(
                        f"Start year {year} is already assigned to another curriculum."
                    ) from exc
                return

            # Safe rename across all tables referencing curriculum.
            existing = conn.execute(
                "SELECT 1 FROM curriculums WHERE curriculum = ?", (code,)
            ).fetchone()
            if existing:
                raise ValueError(f"Curriculum '{code}' already exists.")
            year_conflict = conn.execute(
                "SELECT 1 FROM curriculums WHERE start_year = ? AND curriculum != ?",
                (year, old_code),
            ).fetchone()
            if year_conflict:
                raise ValueError(f"Start year {year} is already assigned to another curriculum.")

            tables = _table_names(conn)
            conn.execute("PRAGMA foreign_keys = OFF")
            try:
                conn.execute(
                    "UPDATE curriculums SET curriculum = ?, start_year = ? WHERE curriculum = ?",
                    (code, year, old_code),
                )
                for table in (
                    "subjects",
                    "exam_types",
                    "topics",
                    "exam_syllabus",
                    "faculty_subjects",
                    "auto_timetable",
                    "question_bank",
                    "semester_results",
                ):
                    if table in tables and _has_column(conn, table, "curriculum"):
                        conn.execute(
                            f'UPDATE "{table}" SET curriculum = ? WHERE curriculum = ?',
                            (code, old_code),
                        )
                conn.commit()
            except sqlite3.Error as exc:
                conn.rollback()
                raise ValueError(f"Could not rename curriculum: {exc}") from exc
            finally:
                conn.execute("PRAGMA foreign_keys = ON")

    def delete_curriculum(self, curriculum: str) -> None:
        code = _clean_text(curriculum)
        with closing(self._connect()) as conn:
            try:
                cur = conn.execute("DELETE FROM curriculums WHERE curriculum = ?", (code,))
                if cur.rowcount == 0:
                    raise ValueError(f"Curriculum '{code}' was not found.")
                conn.commit()
            except sqlite3.IntegrityError as exc:
                raise ValueError(
                    f"Cannot delete '{code}' because subjects, exam types, or question bank rows still reference it."
                ) from exc

    # ------------------------------------------------------------------
    # Subjects
    # ------------------------------------------------------------------
    def list_subjects(
        self,
        curriculum: str | None = None,
        semester: int | None = None,
        search: str = "",
    ) -> list[SubjectRecord]:
        clauses: list[str] = []
        params: list[object] = []
        if curriculum:
            clauses.append("curriculum = ?")
            params.append(curriculum)
        if semester is not None:
            clauses.append("semester = ?")
            params.append(int(semester))
        needle = _clean_text(search)
        if needle:
            like = f"%{needle}%"
            clauses.append(
                "(subject_code LIKE ? OR subject_name LIKE ? OR course_name LIKE ? OR programming_language LIKE ?)"
            )
            params.extend([like, like, like, like])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                f"""
                SELECT curriculum, subject_code, subject_name, semester,
                       course_name, programming_language, weekly_periods
                FROM subjects
                {where}
                ORDER BY curriculum, semester, subject_code
                """,
                params,
            ).fetchall()
        return [
            SubjectRecord(
                curriculum=str(r[0]),
                subject_code=str(r[1]),
                subject_name=str(r[2]),
                semester=int(r[3]),
                course_name=str(r[4]),
                programming_language=str(r[5] or ""),
                weekly_periods=int(r[6]),
            )
            for r in rows
        ]

    def add_subject(self, record: SubjectRecord) -> None:
        self._validate_subject(record)
        with closing(self._connect()) as conn:
            try:
                conn.execute(
                    """
                    INSERT INTO subjects (
                        curriculum, subject_code, subject_name, semester,
                        course_name, programming_language, weekly_periods
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        _clean_text(record.curriculum),
                        _clean_text(record.subject_code),
                        _clean_text(record.subject_name),
                        int(record.semester),
                        _clean_text(record.course_name),
                        _clean_text(record.programming_language),
                        int(record.weekly_periods),
                    ),
                )
                conn.commit()
            except sqlite3.IntegrityError as exc:
                raise ValueError(
                    f"Subject '{record.subject_code}' already exists in '{record.curriculum}' (or curriculum is missing)."
                ) from exc

    def update_subject(
        self, original_curriculum: str, original_subject_code: str, record: SubjectRecord
    ) -> None:
        self._validate_subject(record)
        old_curr = _clean_text(original_curriculum)
        old_code = _clean_text(original_subject_code)
        new_curr = _clean_text(record.curriculum)
        new_code = _clean_text(record.subject_code)

        with closing(self._connect()) as conn:
            if not conn.execute(
                "SELECT 1 FROM subjects WHERE curriculum = ? AND subject_code = ?",
                (old_curr, old_code),
            ).fetchone():
                raise ValueError(f"Subject '{old_code}' ({old_curr}) was not found.")

            if old_curr == new_curr and old_code == new_code:
                conn.execute(
                    """
                    UPDATE subjects
                    SET subject_name = ?, semester = ?, course_name = ?,
                        programming_language = ?, weekly_periods = ?
                    WHERE curriculum = ? AND subject_code = ?
                    """,
                    (
                        _clean_text(record.subject_name),
                        int(record.semester),
                        _clean_text(record.course_name),
                        _clean_text(record.programming_language),
                        int(record.weekly_periods),
                        old_curr,
                        old_code,
                    ),
                )
                conn.commit()
                return

            if conn.execute(
                "SELECT 1 FROM subjects WHERE curriculum = ? AND subject_code = ?",
                (new_curr, new_code),
            ).fetchone():
                raise ValueError(
                    f"Subject '{new_code}' already exists in '{new_curr}'."
                )

            tables = _table_names(conn)
            conn.execute("PRAGMA foreign_keys = OFF")
            try:
                conn.execute(
                    """
                    UPDATE subjects
                    SET curriculum = ?, subject_code = ?, subject_name = ?,
                        semester = ?, course_name = ?, programming_language = ?,
                        weekly_periods = ?
                    WHERE curriculum = ? AND subject_code = ?
                    """,
                    (
                        new_curr,
                        new_code,
                        _clean_text(record.subject_name),
                        int(record.semester),
                        _clean_text(record.course_name),
                        _clean_text(record.programming_language),
                        int(record.weekly_periods),
                        old_curr,
                        old_code,
                    ),
                )
                for table in (
                    "topics",
                    "exam_syllabus",
                    "faculty_subjects",
                    "auto_timetable",
                    "question_bank",
                ):
                    if (
                        table in tables
                        and _has_column(conn, table, "curriculum")
                        and _has_column(conn, table, "subject_code")
                    ):
                        conn.execute(
                            f'UPDATE "{table}" SET curriculum = ?, subject_code = ? '
                            "WHERE curriculum = ? AND subject_code = ?",
                            (new_curr, new_code, old_curr, old_code),
                        )
                conn.commit()
            except sqlite3.Error as exc:
                conn.rollback()
                raise ValueError(f"Could not update subject key: {exc}") from exc
            finally:
                conn.execute("PRAGMA foreign_keys = ON")

    def delete_subject(self, curriculum: str, subject_code: str) -> None:
        with closing(self._connect()) as conn:
            try:
                cur = conn.execute(
                    "DELETE FROM subjects WHERE curriculum = ? AND subject_code = ?",
                    (_clean_text(curriculum), _clean_text(subject_code)),
                )
                if cur.rowcount == 0:
                    raise ValueError(f"Subject '{subject_code}' ({curriculum}) was not found.")
                conn.commit()
            except sqlite3.IntegrityError as exc:
                raise ValueError(
                    f"Cannot delete '{subject_code}' because topics, exam syllabus, or question bank rows still reference it."
                ) from exc

    @staticmethod
    def _validate_subject(record: SubjectRecord) -> None:
        if not _clean_text(record.curriculum):
            raise ValueError("Curriculum is required.")
        if not _clean_text(record.subject_code):
            raise ValueError("Subject code is required.")
        if not _clean_text(record.subject_name):
            raise ValueError("Subject name is required.")
        if not _clean_text(record.course_name):
            raise ValueError("Course name is required.")
        if not (1 <= int(record.semester) <= 6):
            raise ValueError("Semester must be between 1 and 6.")
        if int(record.weekly_periods) < 1:
            raise ValueError("Weekly periods must be at least 1.")

    # ------------------------------------------------------------------
    # Exam types
    # ------------------------------------------------------------------
    def list_exam_types(
        self, curriculum: str | None = None, semester: int | None = None
    ) -> list[ExamTypeRecord]:
        clauses: list[str] = []
        params: list[object] = []
        if curriculum:
            clauses.append("curriculum = ?")
            params.append(curriculum)
        if semester is not None:
            clauses.append("semester = ?")
            params.append(int(semester))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                f"""
                SELECT id, curriculum, semester, exam_name, max_marks
                FROM exam_types
                {where}
                ORDER BY curriculum, semester, id
                """,
                params,
            ).fetchall()
        return [
            ExamTypeRecord(
                id=int(r[0]),
                curriculum=str(r[1]),
                semester=int(r[2]),
                exam_name=str(r[3]),
                max_marks=float(r[4]),
            )
            for r in rows
        ]

    def add_exam_type(
        self, curriculum: str, semester: int, exam_name: str, max_marks: float
    ) -> int:
        curr = _clean_text(curriculum)
        name = _clean_text(exam_name)
        sem = int(semester)
        marks = float(max_marks)
        if not curr or not name:
            raise ValueError("Curriculum and exam name are required.")
        if not (1 <= sem <= 6):
            raise ValueError("Semester must be between 1 and 6.")
        if marks <= 0:
            raise ValueError("Max marks must be greater than 0.")
        with closing(self._connect()) as conn:
            try:
                cur = conn.execute(
                    """
                    INSERT INTO exam_types (curriculum, semester, exam_name, max_marks)
                    VALUES (?, ?, ?, ?)
                    """,
                    (curr, sem, name, marks),
                )
                conn.commit()
                return int(cur.lastrowid)
            except sqlite3.IntegrityError as exc:
                raise ValueError(
                    f"Exam type '{name}' already exists for {curr} semester {sem}."
                ) from exc

    def update_exam_type(
        self, exam_type_id: int, curriculum: str, semester: int, exam_name: str, max_marks: float
    ) -> None:
        curr = _clean_text(curriculum)
        name = _clean_text(exam_name)
        sem = int(semester)
        marks = float(max_marks)
        if not curr or not name:
            raise ValueError("Curriculum and exam name are required.")
        if not (1 <= sem <= 6):
            raise ValueError("Semester must be between 1 and 6.")
        if marks <= 0:
            raise ValueError("Max marks must be greater than 0.")
        with closing(self._connect()) as conn:
            try:
                cur = conn.execute(
                    """
                    UPDATE exam_types
                    SET curriculum = ?, semester = ?, exam_name = ?, max_marks = ?
                    WHERE id = ?
                    """,
                    (curr, sem, name, marks, int(exam_type_id)),
                )
                if cur.rowcount == 0:
                    raise ValueError("Exam type record was not found.")
                conn.commit()
            except sqlite3.IntegrityError as exc:
                raise ValueError(
                    f"Exam type '{name}' already exists for {curr} semester {sem}."
                ) from exc

    def delete_exam_type(self, exam_type_id: int) -> None:
        with closing(self._connect()) as conn:
            try:
                cur = conn.execute("DELETE FROM exam_types WHERE id = ?", (int(exam_type_id),))
                if cur.rowcount == 0:
                    raise ValueError("Exam type record was not found.")
                conn.commit()
            except sqlite3.IntegrityError as exc:
                raise ValueError(
                    "Cannot delete this exam type because exam syllabus entries still reference it."
                ) from exc

    # ------------------------------------------------------------------
    # Topics (syllabus)
    # ------------------------------------------------------------------
    def list_topics(
        self,
        curriculum: str | None = None,
        subject_code: str | None = None,
        topic_type: str | None = None,
        search: str = "",
    ) -> list[TopicRecord]:
        clauses: list[str] = []
        params: list[object] = []
        if curriculum:
            clauses.append("curriculum = ?")
            params.append(curriculum)
        if subject_code:
            clauses.append("subject_code = ?")
            params.append(subject_code)
        if topic_type:
            clauses.append("topic_type = ?")
            params.append(topic_type)
        needle = _clean_text(search)
        if needle:
            like = f"%{needle}%"
            clauses.append(
                "(topic_index LIKE ? OR COALESCE(topic_code, '') LIKE ? OR title LIKE ? OR COALESCE(course_outcome, '') LIKE ?)"
            )
            params.extend([like, like, like, like])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                f"""
                SELECT id, curriculum, subject_code, topic_code, topic_index,
                       topic_type, course_outcome, parent_topic_code, parent_topic_id,
                       title, sort_order, source_page
                FROM topics
                {where}
                ORDER BY curriculum, subject_code, sort_order, id
                """,
                params,
            ).fetchall()
        return [
            TopicRecord(
                id=int(r[0]),
                curriculum=str(r[1]),
                subject_code=str(r[2]),
                topic_code=str(r[3]) if r[3] is not None else None,
                topic_index=str(r[4]),
                topic_type=str(r[5]),
                course_outcome=str(r[6]) if r[6] is not None else None,
                parent_topic_code=str(r[7]) if r[7] is not None else None,
                parent_topic_id=int(r[8]) if r[8] is not None else None,
                title=str(r[9]),
                sort_order=int(r[10]),
                source_page=int(r[11]),
            )
            for r in rows
        ]

    def add_topic(self, record: TopicRecord) -> int:
        self._validate_topic(record)
        with closing(self._connect()) as conn:
            try:
                cur = conn.execute(
                    """
                    INSERT INTO topics (
                        curriculum, subject_code, topic_code, topic_index,
                        topic_type, course_outcome, parent_topic_code, parent_topic_id,
                        title, sort_order, source_page
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        _clean_text(record.curriculum),
                        _clean_text(record.subject_code),
                        _nullable_text(record.topic_code),
                        _clean_text(record.topic_index),
                        _clean_text(record.topic_type),
                        _nullable_text(record.course_outcome),
                        _nullable_text(record.parent_topic_code),
                        record.parent_topic_id,
                        _clean_text(record.title),
                        int(record.sort_order),
                        int(record.source_page),
                    ),
                )
                conn.commit()
                return int(cur.lastrowid)
            except sqlite3.IntegrityError as exc:
                raise ValueError(
                    "Could not add syllabus topic: duplicate topic index/code for this subject or invalid parent/subject reference."
                ) from exc

    def update_topic(self, topic_id: int, record: TopicRecord) -> None:
        self._validate_topic(record)
        if record.parent_topic_id is not None and int(record.parent_topic_id) == int(topic_id):
            raise ValueError("A topic cannot be its own parent.")
        with closing(self._connect()) as conn:
            try:
                cur = conn.execute(
                    """
                    UPDATE topics
                    SET curriculum = ?, subject_code = ?, topic_code = ?, topic_index = ?,
                        topic_type = ?, course_outcome = ?, parent_topic_code = ?,
                        parent_topic_id = ?, title = ?, sort_order = ?, source_page = ?
                    WHERE id = ?
                    """,
                    (
                        _clean_text(record.curriculum),
                        _clean_text(record.subject_code),
                        _nullable_text(record.topic_code),
                        _clean_text(record.topic_index),
                        _clean_text(record.topic_type),
                        _nullable_text(record.course_outcome),
                        _nullable_text(record.parent_topic_code),
                        record.parent_topic_id,
                        _clean_text(record.title),
                        int(record.sort_order),
                        int(record.source_page),
                        int(topic_id),
                    ),
                )
                if cur.rowcount == 0:
                    raise ValueError("Topic record was not found.")
                conn.commit()
            except sqlite3.IntegrityError as exc:
                raise ValueError(
                    "Could not update syllabus topic: duplicate topic index/code for this subject or invalid reference."
                ) from exc

    def delete_topic(self, topic_id: int) -> None:
        with closing(self._connect()) as conn:
            try:
                cur = conn.execute("DELETE FROM topics WHERE id = ?", (int(topic_id),))
                if cur.rowcount == 0:
                    raise ValueError("Topic record was not found.")
                conn.commit()
            except sqlite3.IntegrityError as exc:
                raise ValueError(
                    "Cannot delete this topic because child topics or question bank rows still reference it."
                ) from exc

    @staticmethod
    def _validate_topic(record: TopicRecord) -> None:
        if not _clean_text(record.curriculum):
            raise ValueError("Curriculum is required.")
        if not _clean_text(record.subject_code):
            raise ValueError("Subject code is required.")
        if not _clean_text(record.topic_index):
            raise ValueError("Topic index is required.")
        if _clean_text(record.topic_type) not in ("theory", "lab"):
            raise ValueError("Topic type must be 'theory' or 'lab'.")
        if not _clean_text(record.title):
            raise ValueError("Topic title is required.")
        if int(record.source_page) < 0:
            raise ValueError("Source page cannot be negative.")

    # ------------------------------------------------------------------
    # Exam syllabus
    # ------------------------------------------------------------------
    def list_exam_syllabus(
        self,
        curriculum: str | None = None,
        subject_code: str | None = None,
        exam_type_id: int | None = None,
    ) -> list[ExamSyllabusRecord]:
        clauses: list[str] = []
        params: list[object] = []
        if curriculum:
            clauses.append("es.curriculum = ?")
            params.append(curriculum)
        if subject_code:
            clauses.append("es.subject_code = ?")
            params.append(subject_code)
        if exam_type_id is not None:
            clauses.append("es.exam_type_id = ?")
            params.append(int(exam_type_id))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                f"""
                SELECT es.id, es.curriculum, es.subject_code, es.exam_type_id,
                       et.exam_name, et.semester, es.syllabus_scope,
                       es.lo_start, es.lo_end, es.chapter_numbers,
                       es.topics_summary, es.source_page
                FROM exam_syllabus es
                JOIN exam_types et ON et.id = es.exam_type_id
                {where}
                ORDER BY es.curriculum, et.semester, es.subject_code, et.id
                """,
                params,
            ).fetchall()
        return [
            ExamSyllabusRecord(
                id=int(r[0]),
                curriculum=str(r[1]),
                subject_code=str(r[2]),
                exam_type_id=int(r[3]),
                exam_name=str(r[4]),
                semester=int(r[5]),
                syllabus_scope=str(r[6]),
                lo_start=str(r[7] or ""),
                lo_end=str(r[8] or ""),
                chapter_numbers=str(r[9] or ""),
                topics_summary=str(r[10] or ""),
                source_page=int(r[11]),
            )
            for r in rows
        ]

    def add_exam_syllabus(self, record: ExamSyllabusRecord) -> int:
        self._validate_exam_syllabus(record)
        with closing(self._connect()) as conn:
            try:
                cur = conn.execute(
                    """
                    INSERT INTO exam_syllabus (
                        curriculum, subject_code, exam_type_id, syllabus_scope,
                        lo_start, lo_end, chapter_numbers, topics_summary, source_page
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        _clean_text(record.curriculum),
                        _clean_text(record.subject_code),
                        int(record.exam_type_id),
                        _clean_text(record.syllabus_scope),
                        _clean_text(record.lo_start),
                        _clean_text(record.lo_end),
                        _clean_text(record.chapter_numbers),
                        _clean_text(record.topics_summary),
                        int(record.source_page),
                    ),
                )
                conn.commit()
                return int(cur.lastrowid)
            except sqlite3.IntegrityError as exc:
                raise ValueError(
                    "Exam syllabus already exists for this curriculum, subject, and exam type (or reference is invalid)."
                ) from exc

    def update_exam_syllabus(self, syllabus_id: int, record: ExamSyllabusRecord) -> None:
        self._validate_exam_syllabus(record)
        with closing(self._connect()) as conn:
            try:
                cur = conn.execute(
                    """
                    UPDATE exam_syllabus
                    SET curriculum = ?, subject_code = ?, exam_type_id = ?,
                        syllabus_scope = ?, lo_start = ?, lo_end = ?,
                        chapter_numbers = ?, topics_summary = ?, source_page = ?
                    WHERE id = ?
                    """,
                    (
                        _clean_text(record.curriculum),
                        _clean_text(record.subject_code),
                        int(record.exam_type_id),
                        _clean_text(record.syllabus_scope),
                        _clean_text(record.lo_start),
                        _clean_text(record.lo_end),
                        _clean_text(record.chapter_numbers),
                        _clean_text(record.topics_summary),
                        int(record.source_page),
                        int(syllabus_id),
                    ),
                )
                if cur.rowcount == 0:
                    raise ValueError("Exam syllabus record was not found.")
                conn.commit()
            except sqlite3.IntegrityError as exc:
                raise ValueError(
                    "Exam syllabus already exists for this curriculum, subject, and exam type (or reference is invalid)."
                ) from exc

    def delete_exam_syllabus(self, syllabus_id: int) -> None:
        with closing(self._connect()) as conn:
            cur = conn.execute("DELETE FROM exam_syllabus WHERE id = ?", (int(syllabus_id),))
            if cur.rowcount == 0:
                raise ValueError("Exam syllabus record was not found.")
            conn.commit()

    @staticmethod
    def _validate_exam_syllabus(record: ExamSyllabusRecord) -> None:
        if not _clean_text(record.curriculum):
            raise ValueError("Curriculum is required.")
        if not _clean_text(record.subject_code):
            raise ValueError("Subject code is required.")
        if int(record.exam_type_id) <= 0:
            raise ValueError("Exam type is required.")
        if not _clean_text(record.syllabus_scope):
            raise ValueError("Syllabus scope is required.")
        if int(record.source_page) < 0:
            raise ValueError("Source page cannot be negative.")
