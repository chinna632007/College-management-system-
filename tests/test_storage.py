"""Tests for timetable persistence that do not need a real PostgreSQL server."""

import json
from datetime import time
import unittest

from cms_timetable.service import TimetableService
from cms_timetable.storage import (
    _BackgroundWriter,
    dataset_from_json,
    dataset_to_json,
    sessions_from_json,
    sessions_to_json,
)


class FakeStore:
    """In-memory stand-in for PostgresTimetableStore."""

    def __init__(self) -> None:
        self.dataset = None
        self.schedules = {}
        self.dataset_saves = 0

    def load_dataset(self):
        return self.dataset

    def save_dataset(self, dataset) -> None:
        self.dataset = dataset
        self.dataset_saves += 1

    def load_schedules(self):
        return dict(self.schedules)

    def save_schedule(self, summary, sessions) -> None:
        self.schedules[summary.id] = (summary, tuple(sessions))

    def flush(self, timeout: float = 10.0) -> bool:
        return True


class BrokenStore(FakeStore):
    def load_dataset(self):
        raise RuntimeError("database is down")


class JsonRoundTripTests(unittest.TestCase):
    def test_dataset_survives_json(self) -> None:
        service = TimetableService()
        service.add_faculty_unavailability(1, "Monday", time(9, 0), time(10, 0))
        service.add_fixed_event(1, "Assembly", "Monday", time(9, 0), time(9, 50), cohort_id=1)
        dataset = service.load_workspace()

        stored = json.loads(json.dumps(dataset_to_json(dataset)))
        restored = dataset_from_json(stored)

        self.assertEqual(restored, dataset)
        self.assertEqual(restored.time_slots[0].start_time, time(9, 0))
        self.assertEqual(len(restored.faculty[0].availabilities), 1)

    def test_sessions_survive_json(self) -> None:
        service = TimetableService()
        result = service.generate_draft(service.load_workspace(), random_seed=1)
        self.assertEqual(result.status, "success")

        stored = json.loads(json.dumps(sessions_to_json(result.sessions)))

        self.assertEqual(sessions_from_json(stored), tuple(result.sessions))


class ServicePersistenceTests(unittest.TestCase):
    def test_changes_are_saved_and_restored(self) -> None:
        store = FakeStore()
        first = TimetableService(store=store)
        self.assertEqual(store.dataset_saves, 0)

        first.upsert_subject("NEW", "New Subject", 3)

        self.assertEqual(store.dataset_saves, 1)
        second = TimetableService(store=store)
        self.assertTrue(any(s.code == "NEW" for s in second.load_workspace().subjects))

    def test_reloading_the_workspace_does_not_save(self) -> None:
        store = FakeStore()
        service = TimetableService(store=store)
        service.upsert_subject("NEW", "New Subject", 3)
        saves = store.dataset_saves

        service.load_workspace()

        self.assertEqual(store.dataset_saves, saves)

    def test_current_timetable_is_restored(self) -> None:
        store = FakeStore()
        first = TimetableService(store=store)
        result = first.generate_draft(first.load_workspace(), random_seed=1)
        self.assertEqual(result.status, "success")
        first.save_current_timetable(result.sessions)

        second = TimetableService(store=store)

        self.assertEqual(second.load_current_timetable(), list(result.sessions))

    def test_clearing_the_current_timetable_is_saved(self) -> None:
        store = FakeStore()
        service = TimetableService(store=store)
        result = service.generate_draft(service.load_workspace(), random_seed=1)
        service.save_current_timetable(result.sessions)
        service.save_current_timetable([])

        self.assertEqual(TimetableService(store=store).load_current_timetable(), [])

    def test_unreadable_store_falls_back_to_memory_without_saving(self) -> None:
        store = BrokenStore()
        with self.assertLogs("cms_timetable.service", level="ERROR"):
            service = TimetableService(store=store)

        service.upsert_subject("NEW", "New Subject", 3)

        self.assertEqual(store.dataset_saves, 0)
        self.assertTrue(any(s.code == "NEW" for s in service.load_workspace().subjects))


class BackgroundWriterTests(unittest.TestCase):
    def test_flush_waits_for_queued_writes(self) -> None:
        writer = _BackgroundWriter()
        done: list[str] = []

        writer.submit("a", lambda: done.append("a"))
        writer.submit("b", lambda: done.append("b"))

        self.assertTrue(writer.flush(timeout=5))
        self.assertEqual(sorted(done), ["a", "b"])

    def test_a_failing_write_does_not_stop_later_writes(self) -> None:
        writer = _BackgroundWriter()
        done: list[str] = []

        def boom() -> None:
            raise RuntimeError("boom")

        with self.assertLogs("cms_timetable.storage", level="ERROR"):
            writer.submit("bad", boom)
            writer.flush(timeout=5)
        writer.submit("good", lambda: done.append("good"))

        self.assertTrue(writer.flush(timeout=5))
        self.assertEqual(done, ["good"])


if __name__ == "__main__":
    unittest.main()
