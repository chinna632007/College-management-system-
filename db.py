"""SQLite configuration loading and connection helpers for CMS.

The app keeps its data in one local SQLite file (``cms.db`` by default), so there
is no database server to install or configure.
"""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import sys

from dotenv import load_dotenv


DEFAULT_DB_NAME = "cms.db"


def app_base_dir() -> Path:
    """Folder that holds the app: next to the frozen executable, or the project root."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def find_env_file() -> Path | None:
    """Locate .env next to the frozen executable, project root, or cwd."""
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / ".env")
    candidates.append(Path(__file__).resolve().parent / ".env")
    candidates.append(Path.cwd() / ".env")

    for path in candidates:
        if path.is_file():
            return path
    return None


def load_env() -> Path | None:
    """Load environment variables from the nearest .env file if present."""
    env_file = find_env_file()
    if env_file is not None:
        load_dotenv(dotenv_path=env_file, override=False)
    return env_file


def get_db_path(env: Mapping[str, str] | None = None) -> Path:
    """Return the SQLite file path: DB_PATH if set, otherwise cms.db next to the app.

    A relative DB_PATH is resolved against the app folder, not the current directory.
    """
    source = os.environ if env is None else env
    raw_path = (source.get("DB_PATH") or "").strip()
    path = Path(raw_path).expanduser() if raw_path else Path(DEFAULT_DB_NAME)
    if not path.is_absolute():
        path = app_base_dir() / path
    return path


def get_connection(connect_timeout: int = 5) -> sqlite3.Connection:
    """Open the SQLite database (creating the file on first use).

    Callers own the connection and should close it; each thread should open its own.
    """
    load_env()
    path = get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(path, timeout=connect_timeout)


def ensure_master_tables(conn: sqlite3.Connection | None = None) -> None:
    """Create and seed shared core tables in cms.db."""
    owns_conn = conn is None
    connection = get_connection() if conn is None else conn
    try:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        # Rename legacy *_mast tables to their clean names if present.
        renames = (
            ("curriculums_mast", "curriculums"),
            ("staff_mast", "staff"),
            ("subjects_mast", "subjects"),
            ("exam_types_mast", "exam_types"),
            ("topics_mast", "topics"),
            ("exam_syllabus_mast", "exam_syllabus"),
        )
        if any(old in tables for old, _ in renames):
            connection.execute("PRAGMA foreign_keys = OFF")
            for old, new in renames:
                if old in tables and new not in tables:
                    connection.execute(f'ALTER TABLE "{old}" RENAME TO "{new}"')
            connection.execute("DROP INDEX IF EXISTS idx_topics_mast_order")
            connection.commit()
            connection.execute("PRAGMA foreign_keys = ON")

        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS curriculums (
                curriculum TEXT PRIMARY KEY,
                start_year INTEGER NOT NULL UNIQUE
            );

            CREATE TABLE IF NOT EXISTS staff (
                staff_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL DEFAULT '',
                max_periods_per_day INTEGER NOT NULL DEFAULT 6 CHECK (max_periods_per_day >= 1),
                is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
            );

            CREATE TABLE IF NOT EXISTS faculty_subjects (
                staff_id TEXT NOT NULL,
                curriculum TEXT NOT NULL,
                subject_code TEXT NOT NULL,
                PRIMARY KEY (staff_id, curriculum, subject_code),
                FOREIGN KEY (staff_id) REFERENCES staff(staff_id) ON DELETE CASCADE,
                FOREIGN KEY (curriculum, subject_code) REFERENCES subjects(curriculum, subject_code) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS subjects (
                curriculum TEXT NOT NULL,
                subject_code TEXT NOT NULL,
                subject_name TEXT NOT NULL,
                semester INTEGER NOT NULL CHECK (semester BETWEEN 1 AND 6),
                course_name TEXT NOT NULL,
                programming_language TEXT NOT NULL DEFAULT '',
                weekly_periods INTEGER NOT NULL DEFAULT 4 CHECK (weekly_periods >= 1),
                PRIMARY KEY (curriculum, subject_code),
                FOREIGN KEY (curriculum) REFERENCES curriculums(curriculum)
            );

            CREATE TABLE IF NOT EXISTS exam_types (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                curriculum TEXT NOT NULL,
                semester INTEGER NOT NULL CHECK (semester BETWEEN 1 AND 6),
                exam_name TEXT NOT NULL,
                max_marks REAL NOT NULL DEFAULT 40 CHECK (max_marks > 0),
                UNIQUE (curriculum, semester, exam_name),
                FOREIGN KEY (curriculum) REFERENCES curriculums(curriculum)
            );

            CREATE TABLE IF NOT EXISTS topics (
                id INTEGER PRIMARY KEY,
                curriculum TEXT NOT NULL,
                subject_code TEXT NOT NULL,
                topic_code TEXT,
                topic_index TEXT NOT NULL,
                topic_type TEXT NOT NULL CHECK (topic_type IN ('theory', 'lab')),
                course_outcome TEXT,
                parent_topic_code TEXT,
                parent_topic_id INTEGER,
                title TEXT NOT NULL,
                sort_order INTEGER NOT NULL,
                source_page INTEGER NOT NULL,
                UNIQUE (curriculum, subject_code, topic_code),
                UNIQUE (curriculum, subject_code, topic_index),
                FOREIGN KEY (curriculum, subject_code)
                    REFERENCES subjects(curriculum, subject_code),
                FOREIGN KEY (parent_topic_id) REFERENCES topics(id)
            );

            CREATE INDEX IF NOT EXISTS idx_topics_order
                ON topics(curriculum, subject_code, sort_order);

            CREATE TABLE IF NOT EXISTS exam_syllabus (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                curriculum TEXT NOT NULL,
                subject_code TEXT NOT NULL,
                exam_type_id INTEGER NOT NULL,
                syllabus_scope TEXT NOT NULL,
                lo_start TEXT NOT NULL DEFAULT '',
                lo_end TEXT NOT NULL DEFAULT '',
                chapter_numbers TEXT NOT NULL DEFAULT '',
                topics_summary TEXT NOT NULL DEFAULT '',
                source_page INTEGER NOT NULL,
                UNIQUE (curriculum, subject_code, exam_type_id),
                FOREIGN KEY (curriculum, subject_code)
                    REFERENCES subjects(curriculum, subject_code),
                FOREIGN KEY (exam_type_id)
                    REFERENCES exam_types(id)
            );

            CREATE TABLE IF NOT EXISTS question_bank (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                curriculum TEXT NOT NULL,
                subject_code TEXT NOT NULL,
                topic_id INTEGER,
                topic_type TEXT NOT NULL CHECK (topic_type IN ('theory', 'practical')),
                question_kind TEXT NOT NULL
                    CHECK (question_kind IN ('blank', 'mcq', '3m', '8m', '10m', 'practical')),
                marks INTEGER NOT NULL,
                difficulty TEXT NOT NULL DEFAULT '',
                question TEXT NOT NULL,
                options_json TEXT NOT NULL DEFAULT '[]',
                answer TEXT NOT NULL DEFAULT '',
                enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
                source_table TEXT NOT NULL DEFAULT '',
                source_id INTEGER,
                UNIQUE (source_table, source_id),
                FOREIGN KEY (curriculum) REFERENCES curriculums(curriculum),
                FOREIGN KEY (curriculum, subject_code)
                    REFERENCES subjects(curriculum, subject_code),
                FOREIGN KEY (topic_id) REFERENCES topics(id)
            );

            CREATE INDEX IF NOT EXISTS idx_question_bank_lookup
                ON question_bank(curriculum, subject_code, topic_type, question_kind, topic_id);
            """
        )
        # Ensure legacy databases have weekly_periods on subjects.
        subject_cols = {
            row[1] for row in connection.execute("PRAGMA table_info(subjects)")
        }
        if "weekly_periods" not in subject_cols:
            connection.execute(
                "ALTER TABLE subjects ADD COLUMN weekly_periods INTEGER NOT NULL DEFAULT 4"
            )
        # Seed default curriculums only on a fresh/empty table so user deletions stick.
        curr_count = connection.execute("SELECT COUNT(*) FROM curriculums").fetchone()[0]
        if curr_count == 0:
            connection.executemany(
                "INSERT OR IGNORE INTO curriculums (curriculum, start_year) VALUES (?, ?)",
                [("C20", 2020), ("C23", 2023), ("C26", 2026)],
            )
        connection.executemany(
            "INSERT OR IGNORE INTO staff (staff_id, name) VALUES (?, ?)",
            [
                ("S001", "Anasuya"),
                ("S002", "Veerababu"),
                ("S003", "Pravalika"),
                ("S004", "Pratyusha"),
                ("S005", "Kiran"),
            ],
        )

        # C-23 exam types: 3 mids for 1st year, 2 mids for semesters 3-5, plus End Exam.
        has_c23 = connection.execute(
            "SELECT 1 FROM curriculums WHERE curriculum = 'C23'"
        ).fetchone()
        has_c23_exams = connection.execute(
            "SELECT 1 FROM exam_types WHERE curriculum = 'C23' LIMIT 1"
        ).fetchone()
        if has_c23 and not has_c23_exams:
            c23_exams = [
                ("C23", 1, "Mid 1", 40.0),
                ("C23", 1, "Mid 2", 40.0),
                ("C23", 1, "Mid 3", 40.0),
                ("C23", 1, "End Exam", 80.0),
            ]
            for sem in (3, 4, 5):
                c23_exams.extend([
                    ("C23", sem, "Mid 1", 40.0),
                    ("C23", sem, "Mid 2", 40.0),
                    ("C23", sem, "End Exam", 80.0),
                ])
            connection.executemany(
                """
                INSERT OR IGNORE INTO exam_types (curriculum, semester, exam_name, max_marks)
                VALUES (?, ?, ?, ?)
                """,
                c23_exams,
            )

        _seed_c26_subjects(connection)
        _populate_unified_question_bank(connection)
        connection.commit()
    finally:
        if owns_conn:
            connection.close()


C26_SUBJECTS: tuple[tuple[str, str, int, str], ...] = (
    # Semester 1 (First Year) — from CME-COMPUTER-ENGINEERING_compressed.pdf
    ("26CM101T", "English Communication", 1, ""),
    ("26CM102T", "Engineering Mathematics", 1, ""),
    ("26CM103T", "Engineering Physics", 1, ""),
    ("26CM104T", "Engineering Chemistry", 1, ""),
    ("26CM105T", "Python Programming", 1, "Python"),
    ("26CM106A", "Coding Fundamentals", 1, ""),
    ("26CM107L", "Python Programming Lab", 1, "Python"),
    ("26CM108L", "Computer Hardware Lab", 1, ""),
    ("26CM109L", "Physics and Chemistry Lab", 1, ""),
    ("26CM110L", "Computer and Digital Skills Lab", 1, ""),
    # Semester 3
    ("26CM301T", "Data Structures through Python", 3, "Python"),
    ("26CM302T", "Database Management Systems", 3, "SQL"),
    ("26CM303T", "Operating Systems", 3, ""),
    ("26CM304E", "Engineering Mathematics II", 3, ""),
    ("26CM305E", "Digital Electronics", 3, ""),
    ("26CM306E", "Computer Organization", 3, ""),
    ("26CM307A", "Multimedia", 3, ""),
    ("26CM308L", "Data Structures through Python Lab", 3, "Python"),
    ("26CM309L", "DBMS Lab", 3, "SQL"),
    ("26CM310L", "Linux Practicals", 3, ""),
    # Semester 4
    ("26CM401T", "Web Technologies", 4, "HTML/CSS/JS"),
    ("26CM402T", "OOP through Java", 4, "Java"),
    ("26CM403T", "Computer Networks", 4, ""),
    ("26CM404E", "Cyber Security", 4, ""),
    ("26CM405E", "Cloud Computing", 4, ""),
    ("26CM406A", "Troubleshooting of Computer Networks", 4, ""),
    ("26CM407L", "Web Technologies Lab", 4, "HTML/CSS/JS"),
    ("26CM408L", "Communication & Employability Skills", 4, ""),
    ("26CM409L", "Java Lab", 4, "Java"),
    # Semester 5
    ("26CM501T", "Basics of Quantum Computing", 5, ""),
    ("26CM502T", "Software Engineering", 5, ""),
    ("26CM503T", "Android Programming", 5, "Java"),
    ("26CM504E", "IoT", 5, ""),
    ("26CM505E", "Fundamentals of AI & ML", 5, "Python"),
    ("26CM506A", "UI / UX Design", 5, ""),
    ("26CM507L", "Android Programming Lab", 5, "Java"),
    ("26CM508L", "AI using Python", 5, "Python"),
    ("26CM509P", "Project Work", 5, ""),
    # Semester 6
    ("26CM601I", "Industrial Training", 6, ""),
)


def _seed_c26_subjects(connection: sqlite3.Connection) -> None:
    """Ensure C-26 DCME subjects exist in the master subjects table (idempotent)."""
    tables = {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
    }
    if "curriculums" not in tables or "subjects" not in tables:
        return
    has_c26 = connection.execute(
        "SELECT 1 FROM curriculums WHERE curriculum = 'C26'"
    ).fetchone()
    if not has_c26:
        return
    has_c26_subjects = connection.execute(
        "SELECT 1 FROM subjects WHERE curriculum = 'C26' LIMIT 1"
    ).fetchone()
    if has_c26_subjects:
        return
    connection.executemany(
        """
        INSERT OR IGNORE INTO subjects (
            curriculum, subject_code, subject_name, semester, course_name, programming_language
        ) VALUES ('C26', ?, ?, ?, 'Diploma in Computer Engineering (DCME)', ?)
        """,
        C26_SUBJECTS,
    )


def _populate_unified_question_bank(connection: sqlite3.Connection) -> None:
    """Copy legacy question_bank_* rows into the unified question_bank table (idempotent)."""
    import json

    tables = {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
    }
    has_java = connection.execute(
        "SELECT 1 FROM subjects WHERE curriculum = 'C23' AND subject_code = 'CM-404'"
    ).fetchone()
    if not has_java:
        return

    topic_map: dict[str, int] = {}
    if "question_bank_topic_map" in tables:
        for bank_code, topic_id in connection.execute(
            "SELECT bank_topic_code, topic_id FROM question_bank_topic_map WHERE subject_code = 'CM-404'"
        ):
            topic_map[str(bank_code).strip()] = int(topic_id)

    rows_to_insert: list[tuple] = []

    if "question_bank_blanks" in tables:
        for qid, difficulty, topic, question, answer in connection.execute(
            "SELECT id, difficulty, topic, question, answer FROM question_bank_blanks"
        ):
            if not str(question or "").strip():
                continue
            rows_to_insert.append((
                "C23", "CM-404", topic_map.get(str(topic or "").strip()),
                "theory", "blank", 1, str(difficulty or ""),
                str(question).strip(), "[]", str(answer or "").strip(), 1,
                "question_bank_blanks", int(qid),
            ))

    if "question_bank_mcqs" in tables:
        for qid, difficulty, topic, question, a, b, c, d, answer in connection.execute(
            "SELECT id, difficulty, topic, question, a, b, c, d, answer FROM question_bank_mcqs"
        ):
            if not str(question or "").strip():
                continue
            options = [str(opt or "").strip() for opt in (a, b, c, d)]
            rows_to_insert.append((
                "C23", "CM-404", topic_map.get(str(topic or "").strip()),
                "theory", "mcq", 1, str(difficulty or ""),
                str(question).strip(), json.dumps(options), str(answer or "").strip(), 1,
                "question_bank_mcqs", int(qid),
            ))

    for src_table, kind, marks in (
        ("question_bank_threemquestions", "3m", 3),
        ("question_bank_eightmquestions", "8m", 8),
        ("question_bank_tenmquestions", "10m", 10),
    ):
        if src_table not in tables:
            continue
        for qid, topic, difficulty, enabled, question in connection.execute(
            f'SELECT id, topic, difficulty, enabled, question FROM "{src_table}"'
        ):
            if not str(question or "").strip():
                continue
            rows_to_insert.append((
                "C23", "CM-404", topic_map.get(str(topic or "").strip()),
                "theory", kind, marks, str(difficulty or ""),
                str(question).strip(), "[]", "", 1 if str(enabled) == "1" else 0,
                src_table, int(qid),
            ))

    if "question_bank_labpracticals" in tables:
        for qid, difficulty, question in connection.execute(
            "SELECT id, difficulty, question FROM question_bank_labpracticals"
        ):
            if not str(question or "").strip():
                continue
            rows_to_insert.append((
                "C23", "CM-404", None,
                "practical", "practical", 0, str(difficulty or ""),
                str(question).strip(), "[]", "", 1,
                "question_bank_labpracticals", int(qid),
            ))

    if rows_to_insert:
        connection.executemany(
            """
            INSERT OR IGNORE INTO question_bank (
                curriculum, subject_code, topic_id, topic_type, question_kind,
                marks, difficulty, question, options_json, answer, enabled,
                source_table, source_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows_to_insert,
        )


def check_connection(connect_timeout: int = 3) -> tuple[bool, str]:
    """Verify the database can be opened and return (ok, status_message)."""
    load_env()
    path = get_db_path()
    try:
        with closing(get_connection(connect_timeout)) as conn:
            conn.execute("SELECT 1").fetchone()
        return True, f"Connected ({path})"
    except (sqlite3.Error, OSError) as exc:
        detail = str(exc).splitlines()[0] if str(exc) else "connection error"
        return False, f"Connection failed ({path}): {detail}"
