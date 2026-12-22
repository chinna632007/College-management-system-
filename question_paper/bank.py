"""Import and select questions from the CMS database's question-bank tables."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
import random
import re
import sqlite3

from db import ensure_master_tables, get_connection
from .chapters import CHAPTER_TOPIC_INDEXES, CHAPTER_TITLES

_SEED_FILENAME = "question_bank_seed.json"
_CATALOG_FILENAME = "dcme_subject_topics.json"
_SCHEMA_VERSION = 10
_LEGACY_METADATA_TABLE = "cms_question_bank_metadata"
_TABLE_RENAMES = (
    ("cms_question_bank_topics", "question_bank_topics"),
    ("cms_question_bank_blanks", "question_bank_blanks"),
    ("cms_question_bank_mcqs", "question_bank_mcqs"),
    ("cms_question_bank_threemquestions", "question_bank_threemquestions"),
    ("cms_question_bank_eightmquestions", "question_bank_eightmquestions"),
    ("cms_question_bank_tenmquestions", "question_bank_tenmquestions"),
    ("cms_question_bank_labpracticals", "question_bank_labpracticals"),
    ("cms_subjects", "subjects"),
    ("cms_subject_topics", "subject_topics"),
    ("cms_question_bank_topic_map", "question_bank_topic_map"),
    ("cms_timetable_workspace", "timetable_workspace"),
    ("cms_timetable_schedules", "timetable_schedules"),
)
_BANK_TOPIC_OVERRIDES = {
    "1.1": ("1.0", "This source bucket mixes introductory Java topics."),
    "1.2": ("1.0", "This source bucket mixes Java and object-oriented topics."),
    "1.4": ("1.5", "Bytecode and JVM questions."),
    "1.5": ("1.6", "Writing and executing Java programs."),
    "1.6": ("1.7", "Java primitive data types."),
    "1.7": ("1.8", "Java type conversion and casting."),
    "1.8": ("1.9", "One- and two-dimensional arrays."),
    "1.9": ("1.13", "Class and object questions."),
    "1.11": ("1.15", "Constructor questions are filed under the syllabus constructor topic."),
    "1.12": ("1.16", "Method overloading questions."),
    "1.13": ("1.17", "The Java this keyword."),
    "1.14": ("1.18", "Static members in Java."),
    "1.15": ("1.19", "Java string classes."),
    "1.16": ("1.20", "Java command-line arguments."),
    "1.17": ("1.0", "Final-keyword questions have no dedicated syllabus outcome."),
    "2.5": ("2.6", "Abstract class and interface comparison."),
    "2.6": ("2.7", "Implementing interfaces."),
    "2.7": ("2.8", "Java packages."),
    "2.8": ("2.9", "Java class path."),
    "2.9": ("2.10", "Java access protection."),
    "2.10": ("2.11", "Importing Java packages."),
    "2.11": ("2.12", "Designing Java packages."),
    "3.1": ("3.0", "This source bucket mixes stream and collection questions."),
    "3.3": ("3.1", "Data input and output stream classes."),
    "3.4": ("3.3", "File access using Java streams."),
    "3.6": ("3.7", "ArrayList and LinkedList collection classes."),
    "3.7": ("3.8", "Collection iterators."),
    "3.8": ("3.7", "HashSet and other collection classes."),
    "3.9": ("3.7", "HashMap and stream questions are filed under collection classes."),
    "3.10": ("3.7", "EnumSet and EnumMap questions are filed under collection classes."),
    "4.5": ("4.0", "This source bucket mixes exception handling and thread questions."),
    "4.6": ("4.0", "This source bucket mixes nested exceptions and multithreading."),
    "4.7": ("4.0", "This source bucket mixes built-in exceptions and thread states."),
    "4.8": ("4.13", "Thread synchronization questions."),
    "4.10": ("4.13", "Deadlock questions are filed under thread synchronization."),
}
_TABLES = {
    "topics": "question_bank_topics",
    "blanks": "question_bank_blanks",
    "mcqs": "question_bank_mcqs",
    "threemquestions": "question_bank_threemquestions",
    "eightmquestions": "question_bank_eightmquestions",
    "tenmquestions": "question_bank_tenmquestions",
    "labpracticals": "question_bank_labpracticals",
}
_COLUMNS = {
    "topics": ("id", "topic"),
    "blanks": ("id", "chapter", "difficulty", "topic", "question", "answer"),
    "mcqs": (
        "id", "chapter", "difficulty", "topic", "question",
        "a", "b", "c", "d", "answer",
    ),
    "threemquestions": (
        "id", "chapter", "topic", "difficulty", "enabled", "question", "type",
    ),
    "eightmquestions": (
        "id", "chapter", "topic", "difficulty", "enabled", "question", "type",
    ),
    "tenmquestions": (
        "id", "chapter", "topic", "difficulty", "enabled", "question", "type",
    ),
    "labpracticals": ("id", "difficulty", "question"),
}
_CREATE_TABLES = {
    "topics": """
        CREATE TABLE question_bank_topics (
            id INTEGER PRIMARY KEY,
            topic TEXT
        )
    """,
    "blanks": """
        CREATE TABLE question_bank_blanks (
            id INTEGER PRIMARY KEY,
            chapter TEXT,
            difficulty TEXT,
            topic TEXT,
            question TEXT,
            answer TEXT
        )
    """,
    "mcqs": """
        CREATE TABLE question_bank_mcqs (
            id INTEGER PRIMARY KEY,
            chapter TEXT,
            difficulty TEXT,
            topic TEXT,
            question TEXT,
            a TEXT,
            b TEXT,
            c TEXT,
            d TEXT,
            answer TEXT
        )
    """,
    "threemquestions": """
        CREATE TABLE question_bank_threemquestions (
            id INTEGER PRIMARY KEY,
            chapter TEXT,
            topic TEXT,
            difficulty TEXT,
            enabled INTEGER NOT NULL DEFAULT 1,
            question TEXT,
            type TEXT
        )
    """,
    "eightmquestions": """
        CREATE TABLE question_bank_eightmquestions (
            id INTEGER PRIMARY KEY,
            chapter TEXT,
            topic TEXT,
            difficulty TEXT,
            enabled INTEGER NOT NULL DEFAULT 1,
            question TEXT,
            type TEXT
        )
    """,
    "tenmquestions": """
        CREATE TABLE question_bank_tenmquestions (
            id INTEGER PRIMARY KEY,
            chapter TEXT,
            topic TEXT,
            difficulty TEXT,
            enabled INTEGER NOT NULL DEFAULT 1,
            question TEXT,
            type TEXT
        )
    """,
    "labpracticals": """
        CREATE TABLE question_bank_labpracticals (
            id INTEGER PRIMARY KEY,
            difficulty INTEGER,
            question TEXT
        )
    """,
}
_DIFFICULTY_CODES = {"easy": "1", "medium": "2", "hard": "3", "difficult": "3"}
_TOPIC_PATTERN = re.compile(r"\d+(?:\.\d+)?\Z")


@dataclass(frozen=True)
class BankQuestion:
    question: str
    options: tuple[str, ...] = ()


@dataclass(frozen=True)
class QuestionBankSelection:
    topics: tuple[str, ...]
    objectives: tuple[BankQuestion, ...]
    short_questions: tuple[BankQuestion, ...]
    long_questions: tuple[BankQuestion, ...]


@dataclass(frozen=True)
class MasterSubject:
    code: str
    name: str
    semester: int
    curriculum: str
    course: str
    programming_language: str


@dataclass(frozen=True)
class MasterTopic:
    id: int
    code: str | None
    title: str
    parent_code: str | None
    parent_id: int | None
    sort_order: int
    index: str
    topic_type: str
    course_outcome: str | None


@dataclass(frozen=True)
class MasterChapter:
    number: int
    title: str
    course_outcome: str
    topic_ids: tuple[int, ...]


@dataclass(frozen=True)
class ExamSyllabusEntry:
    subject_code: str
    exam_name: str
    syllabus_scope: str
    lo_start: str
    lo_end: str
    chapter_numbers: str
    topics_summary: str
    source_page: int


def parse_question_bank_topics(raw_topics: str) -> tuple[str, ...] | None:
    """Return exact numeric bank topic IDs, or None for ordinary free-text topics."""
    parts = [part.strip() for part in re.split(r"[,;\n]+", raw_topics) if part.strip()]
    if not parts or any(not _TOPIC_PATTERN.fullmatch(part) for part in parts):
        return None
    return tuple(dict.fromkeys(parts))


def _read_questions(
    connection: sqlite3.Connection,
    table: str,
    topics: tuple[str, ...],
    difficulty: str,
) -> list[BankQuestion]:
    topic_placeholders = ",".join("?" for _ in topics)
    if table == "mcqs":
        columns = "question, a, b, c, d"
    else:
        columns = "question"
    query = (
        f'SELECT {columns} FROM "{_TABLES[table]}" '
        f"WHERE CAST(difficulty AS TEXT) = ? "
        f"AND CAST(topic AS TEXT) IN ({topic_placeholders})"
    )
    if table in {"threemquestions", "eightmquestions"}:
        query += " AND CAST(enabled AS TEXT) = '1'"
    query += " ORDER BY RANDOM()"

    questions = []
    for row in connection.execute(query, (difficulty, *topics)):
        text = str(row[0] or "").strip()
        if not text:
            continue
        options = tuple(str(option or "").strip() for option in row[1:])
        questions.append(BankQuestion(text, options))
    return questions


def _read_json_seed(filename: str, expected_keys: set[str]) -> dict:
    seed_path = Path(__file__).with_name(filename)
    try:
        seed_data = json.loads(seed_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise RuntimeError(f"Seed data not found: {seed_path}") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Seed data is invalid: {seed_path}") from exc
    if not isinstance(seed_data, dict) or not expected_keys.issubset(seed_data):
        raise RuntimeError(f"Seed data has an unexpected format: {seed_path}")
    return seed_data


def _create_master_tables(connection: sqlite3.Connection) -> None:
    ensure_master_tables(connection)
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS question_bank_topic_map (
            bank_topic_code TEXT NOT NULL,
            subject_code TEXT NOT NULL,
            topic_id INTEGER NOT NULL,
            mapping_method TEXT NOT NULL
                CHECK(mapping_method IN ('code_match', 'content_match')),
            mapping_note TEXT,
            PRIMARY KEY(subject_code, bank_topic_code),
            FOREIGN KEY(topic_id) REFERENCES topics(id)
        )
        """
    )


def _create_exam_syllabus_table(connection: sqlite3.Connection) -> None:
    ensure_master_tables(connection)


def _load_exam_syllabus(connection: sqlite3.Connection) -> None:
    _create_exam_syllabus_table(connection)
    catalog = _read_json_seed(_CATALOG_FILENAME, {"subjects", "topics", "source"})
    entries = catalog.get("exam_syllabus", [])
    connection.execute("DELETE FROM exam_syllabus")
    if not entries:
        return
    for item in entries:
        connection.execute(
            """
            INSERT OR IGNORE INTO exam_syllabus (
                curriculum, subject_code, exam_type_id, syllabus_scope,
                lo_start, lo_end, chapter_numbers, topics_summary, source_page
            )
            SELECT s.curriculum, s.subject_code, et.id, ?, ?, ?, ?, ?, ?
            FROM subjects s
            JOIN exam_types et
              ON et.curriculum = s.curriculum
             AND et.semester = s.semester
             AND et.exam_name = ?
            WHERE s.curriculum = 'C23' AND s.subject_code = ?
            """,
            (
                item["syllabus_scope"],
                item.get("lo_start", ""),
                item.get("lo_end", ""),
                item.get("chapter_numbers", ""),
                item.get("topics_summary", ""),
                int(item["source_page"]),
                item["exam_name"],
                item["subject_code"],
            ),
        )
    connection.execute(
        "CREATE INDEX idx_question_bank_topic_map_topic "
        "ON question_bank_topic_map(subject_code, topic_id)"
    )


def _validated_master_catalog() -> tuple[list[dict], list[dict]]:
    catalog = _read_json_seed(
        _CATALOG_FILENAME, {"subjects", "topics", "source"}
    )
    subjects = catalog["subjects"]
    topics = catalog["topics"]
    if not isinstance(subjects, list) or not isinstance(topics, list):
        raise RuntimeError("The subject/topic catalog must contain lists.")

    subject_codes = set()
    for subject in subjects:
        if (
            not isinstance(subject, dict)
            or not isinstance(subject.get("code"), str)
            or not isinstance(subject.get("name"), str)
            or not isinstance(subject.get("semester"), int)
            or not isinstance(subject.get("curriculum"), str)
            or not isinstance(subject.get("programming_language", ""), str)
        ):
            raise RuntimeError("The subject/topic catalog contains an invalid subject.")
        if subject["code"] in subject_codes:
            raise RuntimeError(f"Duplicate subject code in catalog: {subject['code']}")
        subject_codes.add(subject["code"])
    topic_source_codes = set()
    for topic in topics:
        if (
            not isinstance(topic, dict)
            or not isinstance(topic.get("subject_code"), str)
            or topic["subject_code"] not in subject_codes
            or not isinstance(topic.get("source_code"), str)
            or not isinstance(topic.get("title"), str)
            or not isinstance(topic.get("topic_index"), str)
            or not topic["topic_index"].strip()
            or topic.get("topic_type") not in {"theory", "lab"}
            or (
                topic.get("topic_code") is not None
                and not isinstance(topic.get("topic_code"), str)
            )
            or not isinstance(topic.get("sort_order"), int)
            or not isinstance(topic.get("source_page"), int)
        ):
            raise RuntimeError("The subject/topic catalog contains an invalid topic.")
        key = (topic["subject_code"], topic["source_code"])
        if key in topic_source_codes:
            raise RuntimeError(f"Duplicate syllabus source key: {key}")
        topic_source_codes.add(key)
        if topic.get("parent_source_code") is not None:
            parent_key = (topic["subject_code"], topic["parent_source_code"])
            if parent_key == key:
                raise RuntimeError(f"Topic cannot be its own parent: {key}")
    if len(topic_source_codes) != len(topics):
        raise RuntimeError("The subject/topic catalog contains an invalid topic.")
    topic_indexes = set()
    topic_codes = set()
    for topic in topics:
        index_key = (topic["subject_code"], topic["topic_index"])
        if index_key in topic_indexes:
            raise RuntimeError(f"Duplicate topic index in catalog: {index_key}")
        topic_indexes.add(index_key)
        if topic["topic_code"] is not None:
            code_key = (topic["subject_code"], topic["topic_code"])
            if code_key in topic_codes:
                raise RuntimeError(f"Duplicate topic code in catalog: {code_key}")
            topic_codes.add(code_key)
    for topic in topics:
        parent_code = topic.get("parent_source_code")
        if parent_code is not None and (
            topic["subject_code"], parent_code
        ) not in topic_source_codes:
            raise RuntimeError(
                f"Topic parent is missing: {topic['subject_code']} {parent_code}"
            )
    for subject_code in subject_codes:
        sort_orders = [
            topic["sort_order"]
            for topic in topics
            if topic["subject_code"] == subject_code
        ]
        if len(sort_orders) != len(set(sort_orders)):
            raise RuntimeError(
                f"Duplicate topic order for subject: {subject_code}"
            )
    return subjects, topics


def _load_master_catalog(connection: sqlite3.Connection) -> None:
    subjects, topics = _validated_master_catalog()
    curriculum_by_subject = {s["code"]: s["curriculum"] for s in subjects}
    connection.executemany(
        """
        INSERT OR IGNORE INTO subjects
            (curriculum, subject_code, subject_name, semester, course_name,
             programming_language)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            (
                subject["curriculum"],
                subject["code"],
                subject["name"],
                subject["semester"],
                "Diploma in Computer Engineering (DCME)",
                subject.get("programming_language", ""),
            )
            for subject in subjects
        ),
    )
    topic_ids = {}
    for topic in topics:
        cursor = connection.execute(
            """
            INSERT INTO topics
                (curriculum, subject_code, topic_code, topic_index, topic_type,
                 parent_topic_code, parent_topic_id, title, sort_order, source_page)
            VALUES (?, ?, ?, ?, ?, NULL, NULL, ?, ?, ?)
            """,
            (
                curriculum_by_subject.get(topic["subject_code"], "C23"),
                topic["subject_code"],
                topic["topic_code"],
                topic["topic_index"],
                topic["topic_type"],
                topic["title"],
                topic["sort_order"],
                topic["source_page"],
            ),
        )
        topic_ids[(topic["subject_code"], topic["source_code"])] = cursor.lastrowid
    for topic in topics:
        parent_source_code = topic.get("parent_source_code")
        if parent_source_code is not None:
            connection.execute(
                "UPDATE topics SET parent_topic_code = ?, parent_topic_id = ? "
                "WHERE id = ?",
                (
                    next(
                        candidate["topic_code"] or candidate["topic_index"]
                        for candidate in topics
                        if candidate["subject_code"] == topic["subject_code"]
                        and candidate["source_code"] == parent_source_code
                    ),
                    topic_ids[(topic["subject_code"], parent_source_code)],
                    topic_ids[(topic["subject_code"], topic["source_code"])],
                ),
            )


def _refresh_master_catalog(
    connection: sqlite3.Connection,
    installed_version: int,
) -> None:
    subjects, topics = _validated_master_catalog()
    catalog = _read_json_seed(
        _CATALOG_FILENAME, {"subjects", "topics", "source"}
    )
    subject_columns = {
        row[1] for row in connection.execute("PRAGMA table_info(subjects)")
    }
    if "curriculum" not in subject_columns:
        connection.execute(
            "ALTER TABLE subjects ADD COLUMN curriculum TEXT NOT NULL DEFAULT 'C23'"
        )
    if "programming_language" not in subject_columns:
        connection.execute(
            "ALTER TABLE subjects ADD COLUMN programming_language TEXT NOT NULL DEFAULT ''"
        )
    for subject in subjects:
        cursor = connection.execute(
            """
            UPDATE subjects
            SET subject_name = ?, semester = ?, course_name = ?, curriculum = ?,
                programming_language = ?
            WHERE subject_code = ?
            """,
            (
                subject["name"],
                subject["semester"],
                "Diploma in Computer Engineering (DCME)",
                subject["curriculum"],
                subject.get("programming_language", ""),
                subject["code"],
            ),
        )
        if cursor.rowcount == 0:
            connection.execute(
                """
                INSERT INTO subjects
                    (subject_code, subject_name, semester, course_name, curriculum,
                     programming_language)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    subject["code"],
                    subject["name"],
                    subject["semester"],
                    "Diploma in Computer Engineering (DCME)",
                    subject["curriculum"],
                    subject.get("programming_language", ""),
                ),
            )
    if installed_version == 6:
        existing_topics = connection.execute(
            """
            SELECT subject_code, topic_code, title, sort_order, source_page,
                   topic_index
            FROM subject_topics
            ORDER BY subject_code, sort_order
            """
        ).fetchall()
    else:
        existing_topics = connection.execute(
            """
            SELECT subject_code, topic_code, title, sort_order, source_page
            FROM subject_topics
            ORDER BY subject_code, sort_order
            """
        ).fetchall()
    if installed_version == 5:
        legacy_locations = {
            (row["subject_code"], row["sort_order"], row["source_page"])
            for row in catalog.get("schema5_topic_locations", [])
        }
        if not legacy_locations:
            raise RuntimeError(
                "The syllabus catalog is missing schema-v5 migration keys."
            )
        custom_topics = [
            row
            for row in existing_topics
            if (row[0], row[3], row[4]) not in legacy_locations
        ]
    elif installed_version == 6:
        known_topic_indexes = {
            (topic["subject_code"], topic["topic_index"])
            for topic in topics
        }
        custom_topics = [
            row
            for row in existing_topics
            if (row[0], row[5]) not in known_topic_indexes
        ]
    else:
        known_source_codes = {
            (topic["subject_code"], topic["source_code"])
            for topic in topics
        }
        custom_topics = [
            row
            for row in existing_topics
            if (row[0], row[1]) not in known_source_codes
        ]
    connection.execute("DROP INDEX IF EXISTS idx_subject_topics_order")
    connection.execute("DROP INDEX IF EXISTS idx_subject_topics_parent")
    connection.execute(
        """
        CREATE TABLE subject_topics_new (
            id INTEGER PRIMARY KEY,
            subject_code TEXT NOT NULL,
            topic_code TEXT,
            topic_index TEXT NOT NULL,
            topic_type TEXT NOT NULL CHECK(topic_type IN ('theory', 'lab')),
            course_outcome TEXT,
            parent_topic_code TEXT,
            parent_topic_id INTEGER,
            title TEXT NOT NULL,
            sort_order INTEGER NOT NULL,
            source_page INTEGER NOT NULL,
            UNIQUE(subject_code, topic_code),
            UNIQUE(subject_code, topic_index),
            FOREIGN KEY(subject_code) REFERENCES subjects(subject_code),
            FOREIGN KEY(parent_topic_id) REFERENCES subject_topics_new(id)
        )
        """
    )
    topic_ids = {}
    for topic in topics:
        cursor = connection.execute(
            """
            INSERT INTO subject_topics_new
                (subject_code, topic_code, topic_index, topic_type,
                 parent_topic_code, parent_topic_id, title, sort_order, source_page)
            VALUES (?, ?, ?, ?, NULL, NULL, ?, ?, ?)
            """,
            (
                topic["subject_code"],
                topic["topic_code"],
                topic["topic_index"],
                topic["topic_type"],
                topic["title"],
                topic["sort_order"],
                topic["source_page"],
            ),
        )
        topic_ids[(topic["subject_code"], topic["source_code"])] = cursor.lastrowid
    for topic in topics:
        parent_source_code = topic.get("parent_source_code")
        if parent_source_code is not None:
            connection.execute(
                "UPDATE subject_topics_new SET parent_topic_code = ?, parent_topic_id = ? "
                "WHERE id = ?",
                (
                    next(
                        candidate["topic_code"] or candidate["topic_index"]
                        for candidate in topics
                        if candidate["subject_code"] == topic["subject_code"]
                        and candidate["source_code"] == parent_source_code
                    ),
                    topic_ids[(topic["subject_code"], parent_source_code)],
                    topic_ids[(topic["subject_code"], topic["source_code"])],
                ),
            )
    next_order = {}
    for topic in topics:
        next_order[topic["subject_code"]] = max(
            next_order.get(topic["subject_code"], 0),
            topic["sort_order"],
        )
    subject_types = {
        topic["subject_code"]: topic["topic_type"] for topic in topics
    }
    for custom_topic in custom_topics:
        subject_code, title, source_page = (
            custom_topic[0],
            custom_topic[2],
            custom_topic[4],
        )
        next_order[subject_code] = next_order.get(subject_code, 0) + 1
        topic_index = f"CUSTOM-{next_order[subject_code]}"
        connection.execute(
            """
            INSERT INTO subject_topics_new
                (subject_code, topic_code, topic_index, topic_type,
                 parent_topic_code, parent_topic_id, title, sort_order, source_page)
            VALUES (?, NULL, ?, ?, NULL, NULL, ?, ?, ?)
            """,
            (
                subject_code,
                topic_index,
                subject_types.get(subject_code, "theory"),
                title,
                next_order[subject_code],
                source_page,
            ),
        )
    connection.execute("DROP TABLE subject_topics")
    connection.execute(
        "ALTER TABLE subject_topics_new RENAME TO subject_topics"
    )
    connection.execute(
        "CREATE INDEX idx_subject_topics_order "
        "ON subject_topics(subject_code, sort_order)"
    )
    _create_exam_syllabus_table(connection)


def _populate_course_outcomes(connection: sqlite3.Connection) -> None:
    for subject_code, titles in CHAPTER_TITLES.items():
        topics = connection.execute(
            """
            SELECT id, topic_index, parent_topic_id
            FROM topics
            WHERE subject_code = ?
            ORDER BY sort_order
            """,
            (subject_code,),
        ).fetchall()
        explicit_indexes = CHAPTER_TOPIC_INDEXES.get(subject_code)
        if explicit_indexes:
            for number, indexes in enumerate(explicit_indexes, start=1):
                connection.executemany(
                    "UPDATE topics SET course_outcome = ? WHERE id = ?",
                    (
                        (f"CO{number}", topic[0])
                        for topic in topics
                        if topic[1] in indexes
                    ),
                )
            continue
        roots = [topic for topic in topics if topic[2] is None]
        for number in range(1, len(titles) + 1):
            prefix = str(number)
            members = [
                topic
                for topic in topics
                if topic[1] == prefix or topic[1].startswith(prefix + ".")
            ]
            primary_root = next(
                (
                    topic
                    for topic in members
                    if topic[2] is None
                    and topic[1] in (prefix, f"{prefix}.0")
                ),
                None,
            )
            member_roots = [topic for topic in members if topic[2] is None]
            if primary_root is not None:
                member_roots = [primary_root]
            elif not member_roots and len(roots) == len(titles):
                member_roots = [roots[number - 1]]
            if member_roots:
                connection.executemany(
                    "UPDATE topics SET course_outcome = ? WHERE id = ?",
                    ((f"CO{number}", topic[0]) for topic in member_roots),
                )

    known_subjects = set(CHAPTER_TITLES)
    subject_codes = connection.execute(
        "SELECT DISTINCT subject_code FROM topics"
    ).fetchall()
    for (subject_code,) in subject_codes:
        if subject_code in known_subjects:
            continue
        topics = connection.execute(
            """
            SELECT id, topic_index
            FROM topics
            WHERE subject_code = ? AND parent_topic_id IS NULL
            ORDER BY sort_order
            """,
            (subject_code,),
        ).fetchall()
        if topics and all("." not in topic[1] for topic in topics):
            connection.executemany(
                "UPDATE topics SET course_outcome = ? WHERE id = ?",
                (
                    (f"CO{number}", topic[0])
                    for number, topic in enumerate(topics, start=1)
                ),
            )


def _map_question_bank_topics(
    connection: sqlite3.Connection,
    replace_existing: bool = False,
) -> None:
    if replace_existing:
        connection.execute("DELETE FROM question_bank_topic_map")
    catalog_topics = {
        topic["source_code"]: topic["sort_order"]
        for topic in _validated_master_catalog()[1]
        if topic["subject_code"] == "CM-404"
    }
    java_topics = {
        row[1]: row[0]
        for row in connection.execute(
            "SELECT id, sort_order FROM topics WHERE subject_code = 'CM-404'"
        )
    }
    bank_topics = tuple(
        str(row[0]).strip()
        for row in connection.execute(
            "SELECT DISTINCT CAST(topic AS TEXT) FROM question_bank_topics"
        )
    )
    mappings = []
    unmapped = []
    for bank_code in bank_topics:
        if bank_code in _BANK_TOPIC_OVERRIDES:
            syllabus_code, note = _BANK_TOPIC_OVERRIDES[bank_code]
            method = "content_match"
        else:
            syllabus_code = bank_code
            note = None
            method = "code_match"
        sort_order = catalog_topics.get(syllabus_code)
        topic_id = java_topics.get(sort_order)
        if topic_id is None:
            unmapped.append(bank_code)
            continue
        mappings.append((bank_code, "CM-404", topic_id, method, note))
    if unmapped:
        raise RuntimeError(
            "Question-bank topic codes have no syllabus mapping: "
            + ", ".join(sorted(unmapped))
        )
    connection.executemany(
        """
        INSERT INTO question_bank_topic_map
            (bank_topic_code, subject_code, topic_id, mapping_method, mapping_note)
        VALUES (?, ?, ?, ?, ?)
        """,
        mappings,
    )


def _table_exists(connection: sqlite3.Connection, table_name: str) -> bool:
    return connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone() is not None


def _rename_legacy_tables(connection: sqlite3.Connection) -> None:
    for old_name, new_name in (
        (_LEGACY_METADATA_TABLE, "question_bank_metadata"),
        *_TABLE_RENAMES,
    ):
        old_exists = _table_exists(connection, old_name)
        new_exists = _table_exists(connection, new_name)
        if old_exists and new_exists:
            raise RuntimeError(
                f"Both legacy and renamed tables exist: {old_name}, {new_name}"
            )
        if old_exists:
            connection.execute(
                f'ALTER TABLE "{old_name}" RENAME TO "{new_name}"'
            )

    connection.execute("DROP INDEX IF EXISTS idx_cms_subject_topics_order")
    connection.execute("DROP INDEX IF EXISTS idx_cms_question_bank_topic_map_topic")
    if _table_exists(connection, "subject_topics"):
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_subject_topics_order "
            "ON subject_topics(subject_code, sort_order)"
        )
    if _table_exists(connection, "question_bank_topic_map"):
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_question_bank_topic_map_topic "
            "ON question_bank_topic_map(subject_code, topic_id)"
        )


def _initialize_question_bank(connection: sqlite3.Connection) -> None:
    foreign_keys_disabled = False
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        has_new_metadata = _table_exists(connection, "question_bank_metadata")
        has_legacy_metadata = _table_exists(connection, _LEGACY_METADATA_TABLE)
        if has_new_metadata and has_legacy_metadata:
            raise RuntimeError(
                "Both question_bank_metadata and its legacy table exist."
            )
        metadata_table = (
            "question_bank_metadata"
            if has_new_metadata
            else _LEGACY_METADATA_TABLE
            if has_legacy_metadata
            else None
        )
        if metadata_table:
            installed = connection.execute(
                f'SELECT version FROM "{metadata_table}"'
            ).fetchone()
            if installed and installed[0] == _SCHEMA_VERSION:
                if metadata_table == "question_bank_metadata":
                    return

        connection.execute("PRAGMA foreign_keys = OFF")
        foreign_keys_disabled = True
        connection.execute("BEGIN IMMEDIATE")
        has_new_metadata = _table_exists(connection, "question_bank_metadata")
        has_legacy_metadata = _table_exists(connection, _LEGACY_METADATA_TABLE)
        if has_new_metadata and has_legacy_metadata:
            raise RuntimeError(
                "Both question_bank_metadata and its legacy table exist."
            )
        metadata_table = (
            "question_bank_metadata"
            if has_new_metadata
            else _LEGACY_METADATA_TABLE
            if has_legacy_metadata
            else None
        )
        if metadata_table is None:
            connection.execute(
                """
                CREATE TABLE question_bank_metadata (
                    version INTEGER PRIMARY KEY
                )
                """
            )
            version = 0
        else:
            installed = connection.execute(
                f'SELECT version FROM "{metadata_table}"'
            ).fetchone()
            version = installed[0] if installed else 0

        if version not in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, _SCHEMA_VERSION):
            raise RuntimeError(f"Unsupported question bank schema version: {version}")

        _rename_legacy_tables(connection)
        if version == _SCHEMA_VERSION:
            violations = connection.execute("PRAGMA foreign_key_check").fetchall()
            if violations:
                raise RuntimeError(
                    "Question bank migration found foreign-key violations: "
                    f"{violations[:5]}"
                )
            connection.commit()
            connection.execute("PRAGMA foreign_keys = ON")
            foreign_keys_disabled = False
            return

        if version == 0:
            seed_data = _read_json_seed(_SEED_FILENAME, set(_TABLES))
            if set(seed_data) != set(_TABLES):
                raise RuntimeError(
                    f"Question bank seed data has an unexpected format: "
                    f"{Path(__file__).with_name(_SEED_FILENAME)}"
                )
            for table, table_name in _TABLES.items():
                rows = seed_data[table]
                columns = _COLUMNS[table]
                if not isinstance(rows, list) or any(
                    not isinstance(row, list) or len(row) != len(columns)
                    for row in rows
                ):
                    raise RuntimeError(
                        f"Question bank seed table has invalid rows: {table}"
                    )
                connection.execute(_CREATE_TABLES[table])
                placeholders = ",".join("?" for _ in columns)
                connection.executemany(
                    f'INSERT INTO "{table_name}" VALUES ({placeholders})',
                    rows,
                )

        if version in (0, 1):
            _create_master_tables(connection)
            _load_master_catalog(connection)
            _map_question_bank_topics(connection)
            _load_exam_syllabus(connection)
            _populate_course_outcomes(connection)
        connection.execute("DELETE FROM question_bank_metadata")
        connection.execute(
            "INSERT INTO question_bank_metadata VALUES (?)", (_SCHEMA_VERSION,)
        )
        violations = connection.execute("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise RuntimeError(
                "Question bank migration found foreign-key violations: "
                f"{violations[:5]}"
            )
        connection.commit()
        connection.execute("PRAGMA foreign_keys = ON")
        foreign_keys_disabled = False
        ensure_master_tables(connection)
    except (RuntimeError, sqlite3.Error):
        if connection.in_transaction:
            connection.rollback()
        if foreign_keys_disabled:
            connection.execute("PRAGMA foreign_keys = ON")
        raise


def _open_database(db_path: Path | None) -> sqlite3.Connection:
    try:
        return (
            get_connection(connect_timeout=5)
            if db_path is None
            else sqlite3.connect(db_path, timeout=5)
        )
    except (OSError, sqlite3.Error) as exc:
        raise RuntimeError(f"Could not open CMS database: {exc}") from exc


def list_master_subjects(db_path: Path | None = None) -> tuple[MasterSubject, ...]:
    """Return the syllabus subjects available for dropdowns."""
    connection = _open_database(db_path)
    try:
        _initialize_question_bank(connection)
        rows = connection.execute(
            """
            SELECT subject_code, subject_name, semester, curriculum,
                   course_name, programming_language
            FROM subjects
            ORDER BY semester, subject_code
            """
        )
        return tuple(
            MasterSubject(row[0], row[1], row[2], row[3], row[4], row[5])
            for row in rows
        )
    except sqlite3.Error as exc:
        raise RuntimeError(f"Could not read the subject catalog: {exc}") from exc
    finally:
        connection.close()


def list_subject_topics(
    subject_code: str,
    db_path: Path | None = None,
) -> tuple[MasterTopic, ...]:
    """Return syllabus topics in their source order for a subject."""
    connection = _open_database(db_path)
    try:
        _initialize_question_bank(connection)
        rows = connection.execute(
            """
            SELECT id, topic_code, title, parent_topic_code, parent_topic_id,
                   sort_order, topic_index, topic_type, course_outcome
            FROM topics
            WHERE subject_code = ?
            ORDER BY sort_order
            """,
            (subject_code.strip().upper(),),
        )
        return tuple(
            MasterTopic(
                row[0],
                row[1],
                row[2],
                row[3],
                row[4],
                row[5],
                row[6],
                row[7],
                row[8],
            )
            for row in rows
        )
    except sqlite3.Error as exc:
        raise RuntimeError(f"Could not read the subject topics: {exc}") from exc
    finally:
        connection.close()


def list_subject_chapters(
    subject_code: str,
    db_path: Path | None = None,
) -> tuple[MasterChapter, ...]:
    """Return official syllabus chapter titles and their sequential CO labels."""
    normalized_code = subject_code.strip().upper()
    topics = list_subject_topics(normalized_code, db_path)
    titles = CHAPTER_TITLES.get(normalized_code)

    if titles:
        roots = [topic for topic in topics if topic.parent_id is None]
        explicit_indexes = CHAPTER_TOPIC_INDEXES.get(normalized_code)
        chapters = []
        for number, title in enumerate(titles, start=1):
            prefixes = (
                explicit_indexes[number - 1]
                if explicit_indexes
                else (str(number),)
            )
            members = [
                topic
                for topic in topics
                if any(
                    topic.index == prefix
                    or topic.index.startswith(prefix + ".")
                    for prefix in prefixes
                )
            ]
            if explicit_indexes:
                topic_ids = tuple(
                    topic.id for topic in members if topic.index in prefixes
                )
                chapters.append(
                    MasterChapter(number, title, f"CO{number}", topic_ids)
                )
                continue
            primary_root = next(
                (
                    topic
                    for topic in members
                    if topic.parent_id is None
                    and topic.index in (prefixes[0], f"{prefixes[0]}.0")
                ),
                None,
            )
            member_roots = tuple(
                topic.id for topic in members if topic.parent_id is None
            )
            if not member_roots and len(roots) == len(titles):
                member_roots = (roots[number - 1].id,)
            topic_ids = (
                (primary_root.id,)
                if primary_root is not None
                else member_roots
            )
            chapters.append(
                MasterChapter(number, title, f"CO{number}", topic_ids)
            )
        return tuple(chapters)

    roots = [topic for topic in topics if topic.parent_id is None]
    if all("." not in topic.index for topic in topics):
        return tuple(
            MasterChapter(index, topic.title, f"CO{index}", (topic.id,))
            for index, topic in enumerate(topics, start=1)
        )
    return tuple(
        MasterChapter(index, topic.title, f"CO{index}", (topic.id,))
        for index, topic in enumerate(roots, start=1)
    )


def select_question_bank_paper(
    topics: tuple[str, ...],
    difficulty: str,
    db_path: Path | None = None,
    subject_code: str | None = None,
    subject_topic_ids: tuple[int, ...] = (),
) -> QuestionBankSelection:
    """Randomly select an exact 40-mark paper from the CMS SQLite database."""

    difficulty_code = _DIFFICULTY_CODES.get(difficulty.strip().casefold())
    if difficulty_code is None:
        raise ValueError("Choose Easy, Medium, or Hard difficulty.")

    connection = _open_database(db_path)

    try:
        _initialize_question_bank(connection)
        if subject_code:
            normalized_subject = subject_code.strip().upper()
            requested_ids = tuple(dict.fromkeys(subject_topic_ids))
            if requested_ids:
                placeholders = ",".join("?" for _ in requested_ids)
                display_rows = connection.execute(
                    f"""
                    SELECT id, title
                    FROM topics
                    WHERE subject_code = ? AND id IN ({placeholders})
                    ORDER BY sort_order
                    """,
                    (normalized_subject, *requested_ids),
                ).fetchall()
                known_ids = {row[0] for row in display_rows}
                unknown_ids = tuple(
                    topic_id for topic_id in requested_ids if topic_id not in known_ids
                )
                if unknown_ids:
                    raise ValueError(
                        f"Unknown syllabus topic ID(s) for {normalized_subject}: "
                        + ", ".join(str(topic_id) for topic_id in unknown_ids)
                    )
                displayed_topics = tuple(row[1] for row in display_rows)
            else:
                requested_topics = tuple(
                    dict.fromkeys(topic.strip() for topic in topics)
                )
                if not requested_topics:
                    raise ValueError("Select at least one syllabus topic.")
                catalog_sort_orders = {
                    topic["source_code"]: topic["sort_order"]
                    for topic in _validated_master_catalog()[1]
                    if topic["subject_code"] == normalized_subject
                }
                known_sort_orders = {
                    row[1]: row[0]
                    for row in connection.execute(
                        "SELECT id, sort_order FROM topics "
                        "WHERE subject_code = ?",
                        (normalized_subject,),
                    )
                }
                unknown_topics = tuple(
                    topic
                    for topic in requested_topics
                    if topic not in catalog_sort_orders
                    or catalog_sort_orders[topic] not in known_sort_orders
                )
                if unknown_topics:
                    raise ValueError(
                        f"Unknown syllabus topic code(s) for {normalized_subject}: "
                        + ", ".join(unknown_topics)
                    )
                requested_ids = tuple(
                    known_sort_orders[catalog_sort_orders[topic]]
                    for topic in requested_topics
                )
                display_rows = connection.execute(
                    """
                    SELECT title FROM topics
                    WHERE id IN ({})
                    ORDER BY sort_order
                    """.format(",".join("?" for _ in requested_ids)),
                    requested_ids,
                ).fetchall()
                displayed_topics = tuple(row[0] for row in display_rows)

            if not requested_ids:
                raise ValueError("Select at least one syllabus topic.")
            placeholders = ",".join("?" for _ in requested_ids)
            mapped_rows = connection.execute(
                f"""
                WITH RECURSIVE selected_topics(id) AS (
                    SELECT id
                    FROM topics
                    WHERE subject_code = ? AND id IN ({placeholders})
                    UNION
                    SELECT child.id
                    FROM topics child
                    JOIN selected_topics parent
                      ON child.parent_topic_id = parent.id
                    WHERE child.subject_code = ?
                )
                SELECT DISTINCT m.bank_topic_code
                FROM question_bank_topic_map m
                JOIN selected_topics selected ON selected.id = m.topic_id
                WHERE m.subject_code = ?
                ORDER BY m.bank_topic_code
                """,
                (
                    normalized_subject,
                    *requested_ids,
                    normalized_subject,
                    normalized_subject,
                ),
            )
            selected_topics = tuple(row[0] for row in mapped_rows)
        else:
            available_topics = {
                str(row[0]).strip()
                for row in connection.execute(
                    "SELECT DISTINCT CAST(topic AS TEXT) "
                    "FROM question_bank_topics"
                )
            }
            selected_topics = tuple(
                topic for topic in topics if topic in available_topics
            )
            displayed_topics = selected_topics
        if not selected_topics:
            raise ValueError(
                "No question-bank topics are mapped to the selected syllabus "
                "topics. Choose CM-404 Java topics or use the lesson-based generator."
            )

        blanks = _read_questions(connection, "blanks", selected_topics, difficulty_code)
        multiple_choice = _read_questions(
            connection, "mcqs", selected_topics, difficulty_code
        )
        short_questions = _read_questions(
            connection, "threemquestions", selected_topics, difficulty_code
        )
        long_questions = _read_questions(
            connection, "eightmquestions", selected_topics, difficulty_code
        )
    except sqlite3.Error as exc:
        raise RuntimeError(f"Could not read the question bank: {exc}") from exc
    finally:
        connection.close()

    objectives = []
    if len(blanks) >= 2 and len(multiple_choice) >= 2:
        random.SystemRandom().shuffle(blanks)
        random.SystemRandom().shuffle(multiple_choice)
        objectives.extend(blanks[:2])
        objectives.extend(multiple_choice[:2])
    else:
        objectives = blanks + multiple_choice
        random.SystemRandom().shuffle(objectives)

    needed = (
        ("1-mark", objectives, 4),
        ("3-mark", short_questions, 4),
        ("8-mark", long_questions, 6),
    )
    shortages = [
        f"{label}: found {len(questions)}, need {count}"
        for label, questions, count in needed
        if len(questions) < count
    ]
    if shortages:
        raise ValueError(
            "Not enough questions for the selected topic(s) and difficulty "
            f"({'; '.join(shortages)}). Select more topics or another difficulty."
        )

    if len(blanks) >= 2 and len(multiple_choice) >= 2:
        random.SystemRandom().shuffle(objectives)
    random.SystemRandom().shuffle(short_questions)
    random.SystemRandom().shuffle(long_questions)
    return QuestionBankSelection(
        topics=displayed_topics,
        objectives=tuple(objectives[:4]),
        short_questions=tuple(short_questions[:4]),
        long_questions=tuple(long_questions[:6]),
    )


def list_exam_syllabus(
    subject_code: str | None = None,
    exam_name: str | None = None,
    db_path: Path | None = None,
) -> tuple[ExamSyllabusEntry, ...]:
    """Return stored exam-wise syllabus rows for DCME subjects."""
    connection = _open_database(db_path)
    try:
        _initialize_question_bank(connection)
        clauses: list[str] = []
        params: list[str] = []
        if subject_code:
            clauses.append("es.subject_code = ?")
            params.append(subject_code.strip().upper())
        if exam_name:
            clauses.append("et.exam_name = ?")
            params.append(exam_name.strip())
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = connection.execute(
            f"""
            SELECT es.subject_code, et.exam_name, es.syllabus_scope,
                   es.lo_start, es.lo_end, es.chapter_numbers,
                   es.topics_summary, es.source_page
            FROM exam_syllabus es
            JOIN exam_types et ON et.id = es.exam_type_id
            {where}
            ORDER BY es.subject_code, et.exam_name
            """,
            params,
        ).fetchall()
        return tuple(
            ExamSyllabusEntry(
                subject_code=str(row[0]),
                exam_name=str(row[1]),
                syllabus_scope=str(row[2]),
                lo_start=str(row[3]),
                lo_end=str(row[4]),
                chapter_numbers=str(row[5]),
                topics_summary=str(row[6]),
                source_page=int(row[7]),
            )
            for row in rows
        )
    finally:
        connection.close()


def list_curriculums(
    db_path: Path | None = None,
) -> tuple[tuple[str, int], ...]:
    """Return (curriculum, start_year) pairs ordered by start year."""
    connection = _open_database(db_path)
    try:
        _initialize_question_bank(connection)
        rows = connection.execute(
            "SELECT curriculum, start_year FROM curriculums ORDER BY start_year"
        ).fetchall()
        return tuple((str(row[0]), int(row[1])) for row in rows)
    finally:
        connection.close()


def list_exam_semesters(
    curriculum: str,
    db_path: Path | None = None,
) -> tuple[int, ...]:
    """Return exam semesters configured in exam_types for the given curriculum."""
    connection = _open_database(db_path)
    try:
        _initialize_question_bank(connection)
        rows = connection.execute(
            """
            SELECT DISTINCT semester FROM exam_types
            WHERE curriculum = ?
            ORDER BY semester
            """,
            (curriculum.strip().upper(),),
        ).fetchall()
        return tuple(int(row[0]) for row in rows)
    finally:
        connection.close()
