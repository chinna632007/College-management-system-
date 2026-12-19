"""Tests for SQLiteTimetableStore against a real (temporary) SQLite file."""

from pathlib import Path
import sqlite3
import tempfile
import unittest

from timetable.models import SavedScheduleSummary
from timetable.service import TimetableService
from timetable.storage import SQLiteTimetableStore


class SQLiteStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "cms.db"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def make_store(self) -> SQLiteTimetableStore:
        store = SQLiteTimetableStore(lambda: sqlite3.connect(self.path))
        store.ensure_schema()
        return store

    def test_empty_database_loads_nothing(self) -> None:
        store = self.make_store()
        self.assertIsNone(store.load_dataset())
        self.assertEqual(store.load_schedules(), {})

    def test_legacy_table_names_are_migrated_without_losing_rows(self) -> None:
        conn = sqlite3.connect(self.path)
        try:
            conn.executescript(
                """
                CREATE TABLE cms_timetable_workspace (
                    id INTEGER PRIMARY KEY,
                    data TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                INSERT INTO cms_timetable_workspace VALUES (1, '{}', '2026-01-01');
                CREATE TABLE cms_timetable_schedules (
                    id INTEGER PRIMARY KEY,
                    term_id INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    soft_score REAL NOT NULL,
                    entry_count INTEGER NOT NULL,
                    sessions TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    published_at TEXT
                );
                INSERT INTO cms_timetable_schedules VALUES
                    (7, 1, 'Legacy schedule', 'draft', 0, 0, '[]',
                     '2026-01-01', '2026-01-01', NULL);
                """
            )
        finally:
            conn.close()

        store = self.make_store()

        conn = sqlite3.connect(self.path)
        try:
            workspace = conn.execute(
                "SELECT data FROM timetable_workspace WHERE id = 1"
            ).fetchone()[0]
            schedule = conn.execute(
                "SELECT name FROM timetable_schedules WHERE id = 7"
            ).fetchone()[0]
            legacy_tables = conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' "
                "AND name LIKE 'cms_timetable_%'"
            ).fetchall()
        finally:
            conn.close()

        self.assertEqual(workspace, "{}")
        self.assertEqual(schedule, "Legacy schedule")
        self.assertEqual(legacy_tables, [])

    def test_dataset_is_saved_and_restored(self) -> None:
        dataset = TimetableService().load_workspace()
        store = self.make_store()
        store.save_dataset(dataset)
        self.assertTrue(store.flush(timeout=5))
        self.assertIsNone(store.last_error)

        restored = self.make_store().load_dataset()

        self.assertEqual(restored, dataset)

    def test_saving_twice_keeps_one_workspace_row(self) -> None:
        dataset = TimetableService().load_workspace()
        store = self.make_store()
        store.save_dataset(dataset)
        store.flush(timeout=5)
        store.save_dataset(dataset)
        store.flush(timeout=5)

        with sqlite3.connect(self.path) as conn:
            (count,) = conn.execute("SELECT COUNT(*) FROM timetable_workspace").fetchone()
        conn.close()
        self.assertEqual(count, 1)

    def test_schedule_is_saved_updated_and_restored(self) -> None:
        service = TimetableService()
        result = service.generate_draft(service.load_workspace(), random_seed=1)
        self.assertEqual(result.status, "success")
        summary = SavedScheduleSummary(
            id=1,
            term_id=1,
            name="Draft A",
            status="draft",
            soft_score=12.5,
            entry_count=len(result.sessions),
            created_at="2026-12-19T10:00:00",
            updated_at="2026-12-19T10:00:00",
            published_at=None,
        )
        store = self.make_store()
        store.save_schedule(summary, tuple(result.sessions))
        store.flush(timeout=5)

        published = SavedScheduleSummary(
            **{**summary.__dict__, "status": "published", "published_at": "2026-12-19T11:00:00"}
        )
        store.save_schedule(published, tuple(result.sessions))
        self.assertTrue(store.flush(timeout=5))

        restored = self.make_store().load_schedules()

        self.assertEqual(list(restored), [1])
        restored_summary, restored_sessions = restored[1]
        self.assertEqual(restored_summary, published)
        self.assertEqual(restored_sessions, tuple(result.sessions))

    def test_service_restores_data_after_restart(self) -> None:
        first = TimetableService(store=self.make_store())
        first.upsert_subject("NEW", "New Subject", 3)
        first.flush()

        second = TimetableService(store=self.make_store())

        self.assertTrue(any(s.code == "NEW" for s in second.load_workspace().subjects))


if __name__ == "__main__":
    unittest.main()
