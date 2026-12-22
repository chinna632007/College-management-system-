"""Tests for SQLite path configuration and connection checking."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from db import (
    DEFAULT_DB_NAME,
    app_base_dir,
    check_connection,
    ensure_master_tables,
    get_connection,
    get_db_path,
)


class TestDatabaseConfig(unittest.TestCase):
    def test_default_path_is_next_to_the_app(self) -> None:
        self.assertEqual(get_db_path({}), app_base_dir() / DEFAULT_DB_NAME)

    def test_absolute_db_path_is_used_as_is(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "college.db"
            self.assertEqual(get_db_path({"DB_PATH": str(target)}), target)

    def test_relative_db_path_is_resolved_against_the_app_folder(self) -> None:
        self.assertEqual(get_db_path({"DB_PATH": "data/cms.db"}), app_base_dir() / "data" / "cms.db")

    def test_blank_db_path_falls_back_to_default(self) -> None:
        self.assertEqual(get_db_path({"DB_PATH": "   "}), app_base_dir() / DEFAULT_DB_NAME)


class TestConnection(unittest.TestCase):
    def test_get_connection_creates_the_file_and_parent_folder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "nested" / "cms.db"
            with patch("db.load_env"), patch.dict("os.environ", {"DB_PATH": str(target)}):
                conn = get_connection()
                conn.execute("CREATE TABLE t (x INTEGER)")
                conn.commit()
                conn.close()
            self.assertTrue(target.is_file())

    def test_check_connection_success(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "cms.db"
            with patch("db.load_env"), patch.dict("os.environ", {"DB_PATH": str(target)}):
                ok, msg = check_connection()
            self.assertTrue(ok)
            self.assertEqual(msg, f"Connected ({target})")

    def test_check_connection_failure_reports_the_problem(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # A folder cannot be opened as a database file.
            with patch("db.load_env"), patch.dict("os.environ", {"DB_PATH": tmp}):
                ok, msg = check_connection()
            self.assertFalse(ok)
            self.assertIn("Connection failed", msg)

    def test_ensure_master_tables_creates_and_seeds_curriculums(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "cms.db"
            with patch("db.load_env"), patch.dict("os.environ", {"DB_PATH": str(target)}):
                ensure_master_tables()
                conn = get_connection()
                try:
                    curriculums = conn.execute(
                        "SELECT curriculum, start_year FROM curriculums ORDER BY start_year"
                    ).fetchall()
                    staff_count = conn.execute("SELECT COUNT(*) FROM staff").fetchone()[0]
                    exam_types = conn.execute(
                        "SELECT semester, exam_name FROM exam_types WHERE curriculum = 'C23' ORDER BY semester, id"
                    ).fetchall()
                    subjects_cols = {
                        r[1] for r in conn.execute("PRAGMA table_info(subjects)")
                    }
                    topics_cols = {
                        r[1] for r in conn.execute("PRAGMA table_info(topics)")
                    }
                    fk_errors = conn.execute("PRAGMA foreign_key_check").fetchall()
                finally:
                    conn.close()
            self.assertEqual(curriculums, [("C20", 2020), ("C23", 2023), ("C26", 2026)])
            self.assertEqual(staff_count, 5)
            self.assertEqual(len(exam_types), 13)
            self.assertIn("curriculum", subjects_cols)
            self.assertIn("course_outcome", topics_cols)
            self.assertEqual(fk_errors, [])


if __name__ == "__main__":
    unittest.main()
