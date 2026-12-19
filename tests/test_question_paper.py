"""Tests for the mid-term question paper builder."""

import json
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from question_paper.bank import (
    list_master_subjects,
    list_subject_chapters,
    list_subject_topics,
    parse_question_bank_topics,
    select_question_bank_paper,
)
from question_paper.generator import (
    build_midterm_paper,
    extract_pdf_text,
    extract_topics,
    parse_topics,
    produce_paper,
)


class TestMidtermPaperBuilder(unittest.TestCase):
    def _create_question_bank(self, path: Path) -> None:
        connection = sqlite3.connect(path)
        try:
            connection.executescript(
                """
                CREATE TABLE cms_question_bank_metadata (version INTEGER PRIMARY KEY);
                INSERT INTO cms_question_bank_metadata VALUES (1);
                CREATE TABLE cms_question_bank_topics (id INTEGER PRIMARY KEY, topic TEXT);
                CREATE TABLE cms_question_bank_blanks (
                    id INTEGER PRIMARY KEY, chapter TEXT, difficulty TEXT, topic TEXT,
                    question TEXT, answer TEXT
                );
                CREATE TABLE cms_question_bank_mcqs (
                    id INTEGER PRIMARY KEY, chapter TEXT, difficulty TEXT, topic TEXT,
                    question TEXT, a TEXT, b TEXT, c TEXT, d TEXT, answer TEXT
                );
                CREATE TABLE cms_question_bank_threemquestions (
                    id INTEGER PRIMARY KEY, chapter TEXT, topic TEXT, difficulty TEXT,
                    enabled INTEGER, question TEXT, type TEXT
                );
                CREATE TABLE cms_question_bank_eightmquestions (
                    id INTEGER PRIMARY KEY, chapter TEXT, topic TEXT, difficulty TEXT,
                    enabled INTEGER, question TEXT, type TEXT
                );
                """
            )
            connection.executemany(
                "INSERT INTO cms_question_bank_topics VALUES (?, ?)",
                ((1, "1.1"), (2, "1.2")),
            )
            connection.executemany(
                "INSERT INTO cms_question_bank_blanks VALUES (?, '', '2', ?, ?, '')",
                ((1, "1.1", "Fill blank one ______."), (2, "1.2", "Fill blank two ______.")),
            )
            connection.executemany(
                """
                INSERT INTO cms_question_bank_mcqs
                    VALUES (?, '', '2', ?, ?, 'Option A', 'Option B', 'Option C',
                            'Option D', 'SECRET ANSWER')
                """,
                ((1, "1.1", "MCQ one?"), (2, "1.2", "MCQ two?")),
            )
            connection.executemany(
                """
                INSERT INTO cms_question_bank_threemquestions
                    VALUES (?, '', ?, '2', 1, ?, '')
                """,
                (
                    (1, "1.1", "Short question 1"),
                    (2, "1.1", "Short question 2"),
                    (3, "1.2", "Short question 3"),
                    (4, "1.2", "Short question 4"),
                ),
            )
            connection.executemany(
                """
                INSERT INTO cms_question_bank_eightmquestions
                    VALUES (?, '', ?, '2', 1, ?, '')
                """,
                (
                    (1, "1.1", "Long question 1"),
                    (2, "1.1", "Long question 2"),
                    (3, "1.1", "Long question 3"),
                    (4, "1.2", "Long question 4"),
                    (5, "1.2", "Long question 5"),
                    (6, "1.2", "Long question 6"),
                ),
            )
            connection.commit()
        finally:
            connection.close()

    def test_selects_randomized_bank_questions_and_uses_existing_paper_flow(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            bank_path = Path(directory) / "cms.db"
            self._create_question_bank(bank_path)
            topics = parse_question_bank_topics("1.1, 1.2")
            self.assertEqual(topics, ("1.1", "1.2"))

            with patch(
                "question_paper.generator.select_question_bank_paper",
                side_effect=lambda selected, level: select_question_bank_paper(
                    selected, level, bank_path
                ),
            ):
                paper = produce_paper(
                    {
                        "subject": "Java",
                        "course": "Diploma",
                        "duration": "90 minutes",
                        "difficulty": "Medium",
                        "programming_language": "Python",
                    },
                    "1.1, 1.2",
                    (),
                    False,
                )

        self.assertIn("Topics: 1.1, 1.2", paper)
        self.assertEqual(paper.count("[1 mark]"), 4)
        self.assertEqual(paper.count("[3 marks]"), 4)
        self.assertEqual(paper.count("[8 marks]"), 6)
        self.assertIn("Option A", paper)
        self.assertNotIn("SECRET ANSWER", paper)
        self.assertIn("END OF QUESTION PAPER", paper)

    def test_question_bank_rejects_insufficient_questions_and_non_bank_topics(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            bank_path = Path(directory) / "cms.db"
            self._create_question_bank(bank_path)

            self.assertIsNone(parse_question_bank_topics("Stacks, Queues"))
            with self.assertRaisesRegex(ValueError, "Not enough questions"):
                select_question_bank_paper(("1.1",), "Medium", bank_path)

    def test_lab_chapter_titles_keep_sequential_course_outcomes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            chapters = list_subject_chapters(
                "CM-309",
                Path(directory) / "cms.db",
            )

        self.assertEqual(
            [chapter.title for chapter in chapters],
            [
                "MS Access - create Database, create table with and without "
                "constraints, Insert, delete, update records, implement queries, "
                "create relationship between two tables",
                "PageMaker - Creation of publication using tools, text, shapes, "
                "etc, Custom template, colors, text block, Objects, Styles, "
                "Page elements, Printing the documents",
                "Photoshop - Different tools, Working with Layers, Working with "
                "painting tools, Colors, Brushes",
            ],
        )
        self.assertEqual(
            [chapter.course_outcome for chapter in chapters],
            ["CO1", "CO2", "CO3"],
        )
        self.assertTrue(all(chapter.topic_ids for chapter in chapters))

    def test_irregular_chapter_indexes_map_to_the_correct_topics(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "cms.db"
            chapters = list_subject_chapters("CM-302", database_path)
            topics = list_subject_topics("CM-302", database_path)

        flip_flops = next(topic for topic in topics if topic.index == "2.4")
        self.assertEqual(chapters[2].title, "Flip-Flops")
        self.assertEqual(chapters[2].topic_ids, (flip_flops.id,))
        self.assertEqual(
            [chapter.course_outcome for chapter in chapters],
            ["CO1", "CO2", "CO3", "CO4", "CO5"],
        )
        self.assertTrue(all(chapter.topic_ids for chapter in chapters))

    def test_every_subject_has_named_chapters_and_topic_links(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "cms.db"
            subjects = list_master_subjects(database_path)
            topics_by_subject = {
                subject.code: list_subject_topics(subject.code, database_path)
                for subject in subjects
            }
            chapters_by_subject = {
                subject.code: list_subject_chapters(subject.code, database_path)
                for subject in subjects
            }

        self.assertEqual(len(subjects), 39)
        for subject_code, chapters in chapters_by_subject.items():
            self.assertTrue(chapters)
            self.assertTrue(all(chapter.topic_ids for chapter in chapters))
            self.assertFalse(
                any(
                    chapter.title.casefold().startswith("chapter ")
                    for chapter in chapters
                )
            )
            self.assertEqual(
                [chapter.course_outcome for chapter in chapters],
                [f"CO{number}" for number in range(1, len(chapters) + 1)],
            )
            topic_by_id = {
                topic.id: topic for topic in topics_by_subject[subject_code]
            }
            for chapter in chapters:
                self.assertTrue(
                    all(
                        topic_by_id[topic_id].course_outcome
                        == chapter.course_outcome
                        for topic_id in chapter.topic_ids
                    )
                )

    def test_selects_bank_questions_by_syllabus_topic_codes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            bank_path = Path(directory) / "cms.db"
            self._create_question_bank(bank_path)

            selection = select_question_bank_paper(
                ("1.0",),
                "Medium",
                bank_path,
                subject_code="CM-404",
            )

        self.assertEqual(
            selection.topics,
            ("Object oriented programming concepts and Basics of java and over loading",),
        )
        self.assertEqual(len(selection.objectives), 4)
        self.assertEqual(len(selection.short_questions), 4)
        self.assertEqual(len(selection.long_questions), 6)

    def test_paper_generator_routes_syllabus_topics_to_the_mapped_bank(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            bank_path = Path(directory) / "cms.db"
            self._create_question_bank(bank_path)
            with patch(
                "question_paper.generator.select_question_bank_paper",
                side_effect=lambda selected, level, subject_code: (
                    select_question_bank_paper(
                        selected,
                        level,
                        bank_path,
                        subject_code=subject_code,
                    )
                ),
            ):
                paper = produce_paper(
                    {
                        "subject": "CM-404 OOP through Java",
                        "subject_code": "CM-404",
                        "course": "Diploma, 4th Semester",
                        "duration": "90 minutes",
                        "difficulty": "Medium",
                        "programming_language": "Java",
                    },
                    "Know about object oriented programming",
                    (),
                    False,
                    ("1.0",),
                )

        self.assertIn(
            "Topics: Object oriented programming concepts and Basics of java and over loading",
            paper,
        )
        self.assertIn("Fill blank", paper)
        self.assertIn("END OF QUESTION PAPER", paper)

    def test_selected_syllabus_topic_keeps_commas_in_its_title(self) -> None:
        title = "Applets, AWT, Event Handling."
        paper = produce_paper(
            {
                "subject": "CM-503 Android Programming",
                "subject_code": "CM-503",
                "course": "Diploma, 5th Semester",
                "duration": "90 minutes",
                "difficulty": "Medium",
                "programming_language": "Java",
            },
            title,
            (),
            False,
            (),
            (title,),
        )

        self.assertIn(
            "One defining feature of Applets, AWT, Event Handling. is ________.",
            paper,
        )

    def test_upgrades_catalog_and_topic_mappings_from_schema_version_four(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            bank_path = Path(directory) / "cms.db"
            self._create_question_bank(bank_path)
            select_question_bank_paper(("1.1", "1.2"), "Medium", bank_path)
            connection = sqlite3.connect(bank_path)
            try:
                catalog_path = (
                    Path(__file__).resolve().parents[1]
                    / "question_paper"
                    / "dcme_subject_topics.json"
                )
                catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
                for topic in catalog["topics"]:
                    connection.execute(
                        """
                        UPDATE subject_topics
                        SET topic_code = ?, parent_topic_code = ?
                        WHERE subject_code = ? AND sort_order = ?
                        """,
                        (
                            topic["source_code"],
                            topic.get("parent_source_code"),
                            topic["subject_code"],
                            topic["sort_order"],
                        ),
                    )
                connection.execute("DELETE FROM question_bank_metadata")
                connection.execute("INSERT INTO question_bank_metadata VALUES (4)")
                connection.execute(
                    """
                    UPDATE question_bank_topic_map
                    SET topic_id = (
                        SELECT id FROM subject_topics
                        WHERE subject_code = 'CM-404' AND topic_code = '1.1'
                    ), mapping_method = 'code_match', mapping_note = NULL
                    WHERE bank_topic_code = '1.1'
                    """
                )
                connection.execute(
                    """
                    UPDATE subject_topics SET title = 'Outdated title'
                    WHERE subject_code = 'CM-404' AND topic_code = '1.15'
                    """
                )
                connection.commit()
            finally:
                connection.close()

            list_master_subjects(bank_path)
            connection = sqlite3.connect(bank_path)
            try:
                version = connection.execute(
                    "SELECT version FROM question_bank_metadata"
                ).fetchone()[0]
                mapping = connection.execute(
                    """
                    SELECT t.topic_code, m.mapping_method
                    FROM question_bank_topic_map m
                    JOIN subject_topics t ON t.id = m.topic_id
                    WHERE m.bank_topic_code = '1.1'
                    """
                ).fetchone()
                constructor_title = connection.execute(
                    """
                    SELECT title FROM subject_topics
                    WHERE subject_code = 'CM-404' AND topic_code = '1.15'
                    """
                ).fetchone()[0]
                nonnull_topic_codes = connection.execute(
                    "SELECT COUNT(*) FROM subject_topics WHERE topic_code IS NOT NULL"
                ).fetchone()[0]
                curriculum = connection.execute(
                    "SELECT curriculum FROM subjects WHERE subject_code = 'CM-404'"
                ).fetchone()[0]
                matrix_topic = next(
                    topic
                    for topic in catalog["topics"]
                    if topic["subject_code"] == "CM-102"
                    and topic["source_code"] == "1.10"
                )
                imported_matrix_title = connection.execute(
                    """
                    SELECT title FROM subject_topics
                    WHERE subject_code = ? AND topic_code = ?
                    """,
                    ("CM-102", "1.10"),
                ).fetchone()[0]
            finally:
                connection.close()

        self.assertEqual(version, 8)
        self.assertEqual(mapping, ("1.0", "content_match"))
        self.assertEqual(
            constructor_title,
            "Explain usage of constructors with an example programs.",
        )
        self.assertEqual(
            nonnull_topic_codes,
            sum(topic["topic_code"] is not None for topic in catalog["topics"]),
        )
        self.assertEqual(curriculum, "C23")
        self.assertEqual(imported_matrix_title, matrix_topic["title"])

    def test_imports_question_bank_into_the_cms_database_once(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "cms.db"
            connection = sqlite3.connect(database_path)
            try:
                connection.execute(
                    "CREATE TABLE cms_timetable_schedules (id INTEGER PRIMARY KEY, name TEXT)"
                )
                connection.execute(
                    "INSERT INTO cms_timetable_schedules VALUES (1, 'Existing schedule')"
                )
                connection.commit()
            finally:
                connection.close()

            seed_path = (
                Path(__file__).resolve().parents[1]
                / "question_paper"
                / "question_bank_seed.json"
            )
            seed_data = json.loads(seed_path.read_text(encoding="utf-8"))
            catalog_data = json.loads(
                seed_path.with_name("dcme_subject_topics.json").read_text(
                    encoding="utf-8"
                )
            )
            topics = tuple(row[1] for row in seed_data["topics"])

            first = select_question_bank_paper(topics, "Medium", database_path)
            second = select_question_bank_paper(topics, "Medium", database_path)
            unit_selection = select_question_bank_paper(
                ("1.0",),
                "Medium",
                database_path,
                subject_code="CM-404",
            )
            subjects = list_master_subjects(database_path)
            java_topics = list_subject_topics("CM-404", database_path)

            self.assertEqual(len(first.objectives), 4)
            self.assertEqual(len(first.short_questions), 4)
            self.assertEqual(len(first.long_questions), 6)
            self.assertEqual(len(second.objectives), 4)
            self.assertEqual(
                unit_selection.topics,
                (
                    "Object oriented programming concepts and Basics of java and over loading",
                ),
            )
            self.assertEqual(len(unit_selection.long_questions), 6)
            self.assertEqual(len(subjects), len(catalog_data["subjects"]))
            self.assertEqual(len(subjects), 39)
            self.assertTrue(all(subject.curriculum == "C23" for subject in subjects))
            self.assertTrue(
                all(
                    subject.course == "Diploma in Computer Engineering (DCME)"
                    for subject in subjects
                )
            )
            languages = {
                subject.code: subject.programming_language for subject in subjects
            }
            self.assertEqual(languages["CM-106"], "C")
            self.assertEqual(languages["CM-404"], "Java")
            self.assertEqual(languages["CM-505"], "Python")
            self.assertEqual(languages["CM-101"], "")
            self.assertEqual(len(java_topics), 93)
            self.assertEqual(
                next(
                    topic.title
                    for topic in java_topics
                    if topic.title
                    == "Explain usage of constructors with an example programs."
                ),
                "Explain usage of constructors with an example programs.",
            )
            self.assertTrue(
                all(topic.code is None or topic.code == topic.index for topic in java_topics)
            )
            self.assertTrue(all(topic.topic_type == "theory" for topic in java_topics))
            self.assertTrue(
                all(
                    (topic.parent_id is not None) == (topic.parent_code is not None)
                    for topic in java_topics
                )
            )
            connection = sqlite3.connect(database_path)
            try:
                imported_rows = {
                    table: connection.execute(
                        f"SELECT COUNT(*) FROM question_bank_{table}"
                    ).fetchone()[0]
                    for table in seed_data
                }
                version = connection.execute(
                    "SELECT version FROM question_bank_metadata"
                ).fetchone()[0]
                catalog_topic_count = connection.execute(
                    "SELECT COUNT(*) FROM subject_topics"
                ).fetchone()[0]
                course_outcomes = connection.execute(
                    """
                    SELECT DISTINCT course_outcome
                    FROM subject_topics
                    WHERE subject_code = 'CM-102' AND course_outcome IS NOT NULL
                    ORDER BY course_outcome
                    """
                ).fetchall()
                java_chapter_outcomes = connection.execute(
                    """
                    SELECT topic_index, course_outcome
                    FROM subject_topics
                    WHERE subject_code = 'CM-404'
                      AND topic_index IN ('1.0', '2.0')
                    ORDER BY topic_index
                    """
                ).fetchall()
                nonnull_topic_codes = connection.execute(
                    "SELECT COUNT(*) FROM subject_topics WHERE topic_code IS NOT NULL"
                ).fetchone()[0]
                curriculum_values = connection.execute(
                    "SELECT DISTINCT curriculum FROM subjects"
                ).fetchall()
                mapped_bank_topic_count = connection.execute(
                    "SELECT COUNT(*) FROM question_bank_topic_map"
                ).fetchone()[0]
                mappings = {
                    row[0]: (row[1], row[2])
                    for row in connection.execute(
                        """
                        SELECT m.bank_topic_code, t.topic_code, m.mapping_method
                        FROM question_bank_topic_map m
                        JOIN subject_topics t ON t.id = m.topic_id
                        WHERE m.bank_topic_code IN (
                            '1.4', '1.11', '1.12', '2.10', '3.9', '3.10'
                        )
                        """
                    )
                }
                existing_schedule = connection.execute(
                    "SELECT name FROM timetable_schedules WHERE id = 1"
                ).fetchone()[0]
            finally:
                connection.close()

            self.assertEqual(
                imported_rows,
                {table: len(rows) for table, rows in seed_data.items()},
            )
            self.assertEqual(version, 8)
            self.assertEqual(catalog_topic_count, len(catalog_data["topics"]))
            self.assertEqual(
                course_outcomes,
                [(f"CO{number}",) for number in range(1, 6)],
            )
            self.assertEqual(
                java_chapter_outcomes,
                [("1.0", "CO1"), ("2.0", "CO2")],
            )
            self.assertEqual(
                nonnull_topic_codes,
                sum(topic["topic_code"] is not None for topic in catalog_data["topics"]),
            )
            self.assertEqual(curriculum_values, [("C23",)])
            self.assertEqual(mapped_bank_topic_count, 66)
            self.assertEqual(
                mappings,
                {
                    "1.4": ("1.5", "content_match"),
                    "1.11": ("1.15", "content_match"),
                    "1.12": ("1.16", "content_match"),
                    "2.10": ("2.11", "content_match"),
                    "3.9": ("3.7", "content_match"),
                    "3.10": ("3.7", "content_match"),
                },
            )
            self.assertEqual(existing_schedule, "Existing schedule")

    def test_upgrades_schema_five_and_preserves_custom_topics(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "cms.db"
            list_master_subjects(database_path)
            catalog_path = (
                Path(__file__).resolve().parents[1]
                / "question_paper"
                / "dcme_subject_topics.json"
            )
            catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
            legacy_locations = catalog["schema5_topic_locations"]
            connection = sqlite3.connect(database_path)
            try:
                connection.execute("PRAGMA foreign_keys = OFF")
                connection.execute("DROP TABLE question_bank_topic_map")
                connection.execute("DROP TABLE subject_topics")
                connection.execute(
                    """
                    CREATE TABLE subject_topics_v5 (
                        id INTEGER PRIMARY KEY,
                        subject_code TEXT NOT NULL,
                        topic_code TEXT,
                        parent_topic_code TEXT,
                        parent_topic_id INTEGER,
                        title TEXT NOT NULL,
                        sort_order INTEGER NOT NULL,
                        source_page INTEGER NOT NULL,
                        UNIQUE(subject_code, topic_code),
                        FOREIGN KEY(subject_code) REFERENCES subjects(subject_code),
                        FOREIGN KEY(parent_topic_id) REFERENCES subject_topics_v5(id)
                    )
                    """
                )
                connection.executemany(
                    """
                    INSERT INTO subject_topics_v5
                        (id, subject_code, topic_code, parent_topic_code,
                         parent_topic_id, title, sort_order, source_page)
                    VALUES (?, ?, NULL, NULL, NULL, 'Legacy topic', ?, ?)
                    """,
                    [
                        (
                            index,
                            location["subject_code"],
                            location["sort_order"],
                            location["source_page"],
                        )
                        for index, location in enumerate(legacy_locations, start=1)
                    ],
                )
                connection.execute(
                    "ALTER TABLE subject_topics_v5 RENAME TO subject_topics"
                )
                connection.execute(
                    """
                    INSERT INTO subject_topics
                        (subject_code, topic_code, parent_topic_code,
                         parent_topic_id, title, sort_order, source_page)
                    VALUES ('CM-404', NULL, NULL, NULL,
                            'Custom topic to preserve', 9999, 0)
                    """
                )
                connection.execute(
                    """
                    CREATE TABLE question_bank_topic_map (
                        bank_topic_code TEXT NOT NULL,
                        subject_code TEXT NOT NULL,
                        topic_id INTEGER NOT NULL,
                        mapping_method TEXT NOT NULL,
                        mapping_note TEXT,
                        PRIMARY KEY(subject_code, bank_topic_code),
                        FOREIGN KEY(topic_id) REFERENCES subject_topics(id)
                    )
                    """
                )
                connection.execute("UPDATE question_bank_metadata SET version = 5")
                connection.commit()
            finally:
                connection.close()

            list_master_subjects(database_path)
            connection = sqlite3.connect(database_path)
            try:
                version = connection.execute(
                    "SELECT version FROM question_bank_metadata"
                ).fetchone()[0]
                topic_count = connection.execute(
                    "SELECT COUNT(*) FROM subject_topics"
                ).fetchone()[0]
                custom_topic = connection.execute(
                    """
                    SELECT topic_index, topic_type
                    FROM subject_topics
                    WHERE title = 'Custom topic to preserve'
                    """
                ).fetchone()
                programming_language = connection.execute(
                    """
                    SELECT programming_language FROM subjects
                    WHERE subject_code = 'CM-404'
                    """
                ).fetchone()[0]
                mapping_count = connection.execute(
                    "SELECT COUNT(*) FROM question_bank_topic_map"
                ).fetchone()[0]
                violations = connection.execute("PRAGMA foreign_key_check").fetchall()
            finally:
                connection.close()

        self.assertEqual(version, 8)
        self.assertEqual(topic_count, 2265)
        self.assertEqual(custom_topic, ("CUSTOM-94", "theory"))
        self.assertEqual(programming_language, "Java")
        self.assertEqual(mapping_count, 66)
        self.assertEqual(violations, [])

    def test_upgrades_schema_six_with_subject_language_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "cms.db"
            list_master_subjects(database_path)
            connection = sqlite3.connect(database_path)
            try:
                connection.execute(
                    """
                    INSERT INTO subject_topics
                        (subject_code, topic_code, topic_index, topic_type,
                         title, sort_order, source_page)
                    VALUES ('CM-404', NULL, 'CUSTOM-999', 'theory',
                            'Schema six custom topic', 9999, 0)
                    """
                )
                connection.execute(
                    "ALTER TABLE subjects DROP COLUMN programming_language"
                )
                connection.execute("UPDATE question_bank_metadata SET version = 6")
                connection.commit()
            finally:
                connection.close()

            subjects = list_master_subjects(database_path)
            connection = sqlite3.connect(database_path)
            try:
                version = connection.execute(
                    "SELECT version FROM question_bank_metadata"
                ).fetchone()[0]
                language_column = connection.execute(
                    """
                    SELECT COUNT(*) FROM pragma_table_info('subjects')
                    WHERE name = 'programming_language'
                    """
                ).fetchone()[0]
                topic_count = connection.execute(
                    "SELECT COUNT(*) FROM subject_topics"
                ).fetchone()[0]
                custom_topic = connection.execute(
                    """
                    SELECT topic_index FROM subject_topics
                    WHERE title = 'Schema six custom topic'
                    """
                ).fetchone()[0]
                violations = connection.execute("PRAGMA foreign_key_check").fetchall()
            finally:
                connection.close()

        languages = {subject.code: subject.programming_language for subject in subjects}
        self.assertEqual(version, 8)
        self.assertEqual(language_column, 1)
        self.assertEqual(topic_count, 2265)
        self.assertEqual(custom_topic, "CUSTOM-94")
        self.assertEqual(languages["CM-404"], "Java")
        self.assertEqual(languages["CM-505"], "Python")
        self.assertEqual(violations, [])

    def test_upgrades_schema_seven_with_chapter_course_outcomes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "cms.db"
            list_master_subjects(database_path)
            connection = sqlite3.connect(database_path)
            try:
                connection.execute(
                    "ALTER TABLE subject_topics DROP COLUMN course_outcome"
                )
                connection.execute("UPDATE question_bank_metadata SET version = 7")
                connection.commit()
            finally:
                connection.close()

            list_master_subjects(database_path)
            connection = sqlite3.connect(database_path)
            try:
                version = connection.execute(
                    "SELECT version FROM question_bank_metadata"
                ).fetchone()[0]
                course_outcomes = connection.execute(
                    """
                    SELECT topic_index, course_outcome
                    FROM subject_topics
                    WHERE subject_code = 'CM-102' AND course_outcome IS NOT NULL
                    ORDER BY sort_order
                    """
                ).fetchall()
            finally:
                connection.close()

        self.assertEqual(version, 8)
        self.assertTrue(course_outcomes)
        self.assertEqual(
            {outcome for _, outcome in course_outcomes},
            {f"CO{number}" for number in range(1, 6)},
        )

    def test_generates_requested_sections_and_internal_choices(self) -> None:
        paper = build_midterm_paper(
            "Computer Science",
            "B.Sc. Year 2",
            "90 minutes",
            ["Arrays", "Linked Lists", "Stacks"],
        )

        self.assertIn("Maximum Marks: 40", paper)
        self.assertIn("SECTION A (16 MARKS)", paper)
        self.assertIn("1. Fill in the blanks (4 x 1 = 4 marks)", paper)
        self.assertIn("Answer questions 2 to 5 (4 x 3 = 12 marks)", paper)
        self.assertIn("SECTION B (24 MARKS)", paper)
        self.assertIn("One defining feature of Arrays is ________.", paper)
        self.assertIn("1(a)", paper)
        self.assertIn("1(d)", paper)
        self.assertIn("Student Name:", paper)
        self.assertIn("Roll No:", paper)
        for number in (6, 7, 8):
            self.assertIn(f"{number}. (a)", paper)
        self.assertEqual(paper.count("   (b)"), 3)
        self.assertEqual(paper.count("[1 mark]"), 4)
        self.assertEqual(paper.count("[3 marks]"), 4)
        self.assertEqual(paper.count("[8 marks]"), 6)
        self.assertEqual(paper.count("   OR"), 3)

    def test_uses_lesson_sentences_for_fill_in_the_blanks(self) -> None:
        source_text = (
            "A stack is a linear data structure that follows last in first out order. "
            "Stacks are used in many computer science applications."
        )

        paper = build_midterm_paper(
            "Computer Science",
            "B.Sc. Year 2",
            "90 minutes",
            ["stack"],
            source_text,
        )

        self.assertIn(
            "A ________ is a linear data structure that follows last in first out order.",
            paper,
        )

    def test_questions_use_and_validate_lesson_evidence(self) -> None:
        source_text = (
            "A stack is a linear data structure that follows last in first out order. "
            "The push operation adds an item to the top of a stack. "
            "The pop operation removes the item from the top of a stack."
        )

        paper = build_midterm_paper(
            "Computer Science",
            "B.Sc. Year 2",
            "90 minutes",
            ["Stack"],
            source_text,
        )

        self.assertIn("Trace three operations on Stack", paper)
        self.assertNotIn('"A stack is a linear data structure', paper)
        self.assertIn("Trace the push operation on a suitable example of Stack", paper)
        self.assertIn("Explain how the pop operation changes the state of Stack", paper)
        self.assertIn("Trace a sequence involving Stack", paper)
        with self.assertRaisesRegex(ValueError, "not found in the lesson text: Trees"):
            build_midterm_paper(
                "Computer Science",
                "B.Sc. Year 2",
                "90 minutes",
                ["Trees"],
                source_text,
            )

    def test_difficulty_changes_depth_and_programming_choices(self) -> None:
        lesson = (
            "A stack is a linear data structure that follows last in first out order. "
            "The push operation adds an item to the top of a stack."
        )
        easy_paper = build_midterm_paper(
            "Computer Science",
            "B.Sc. Year 2",
            "90 minutes",
            ["Stack"],
            lesson,
            difficulty="Easy",
            include_programming=True,
            programming_language="C",
        )
        hard_paper = build_midterm_paper(
            "Computer Science",
            "B.Sc. Year 2",
            "90 minutes",
            ["Stack"],
            lesson,
            difficulty="Hard",
            include_programming=True,
            programming_language="Python",
        )

        self.assertIn("Difficulty Level: Easy", easy_paper)
        self.assertIn("Difficulty Level: Hard", hard_paper)
        self.assertIn("C program", easy_paper)
        self.assertIn("implement push and pop", easy_paper)
        self.assertIn("Python program", hard_paper)
        self.assertIn("evaluate a postfix expression", hard_paper)
        self.assertIn("time and space complexity", hard_paper)

    def test_programming_questions_are_optional_for_other_subjects(self) -> None:
        paper = build_midterm_paper(
            "History",
            "B.A. Year 2",
            "90 minutes",
            ["Industrial Revolution", "Urbanization"],
            difficulty="Hard",
        )

        self.assertIn("Difficulty Level: Hard", paper)
        self.assertIn("defining features and significance of Industrial Revolution", paper)
        self.assertNotIn("Python program", paper)
        self.assertNotIn("program to", paper)

    def test_parses_topics_and_suggests_topics_from_pdf_text(self) -> None:
        self.assertEqual(
            parse_topics("Arrays, Linked Lists\nStacks; Queues"),
            ["Arrays", "Linked Lists", "Stacks", "Queues"],
        )
        self.assertIn("Data Structures", extract_topics("Data Structures\nStacks use nodes."))

    def test_extracts_text_from_selected_pdfs(self) -> None:
        class FakePage:
            def extract_text(self) -> str:
                return "A stack is a linear data structure."

        class FakePdfReader:
            def __init__(self, _path: str) -> None:
                self.pages = [FakePage()]

        pdf_module = types.ModuleType("pypdf")
        pdf_module.PdfReader = FakePdfReader
        errors_module = types.ModuleType("pypdf.errors")
        errors_module.PdfReadError = type("PdfReadError", (Exception,), {})
        with patch.dict(
            sys.modules,
            {"pypdf": pdf_module, "pypdf.errors": errors_module},
        ):
            self.assertEqual(
                extract_pdf_text(["lesson.pdf"]),
                "A stack is a linear data structure.",
            )

    def test_rejects_missing_subject_or_source(self) -> None:
        with self.assertRaisesRegex(ValueError, "Subject"):
            build_midterm_paper("", "B.Sc. Year 2", "90 minutes", ["Arrays"])

        with self.assertRaisesRegex(ValueError, "Enter topics or upload"):
            build_midterm_paper("Computer Science", "B.Sc. Year 2", "90 minutes", [])


if __name__ == "__main__":
    unittest.main()
