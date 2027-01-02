"""Tests for CurriculumStore CRUD operations and CurriculumPage UI."""

from __future__ import annotations

import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from curriculum import (
    CurriculumStore,
    ExamSyllabusRecord,
    SubjectRecord,
    TopicRecord,
)
from curriculum.page import CurriculumPage


class TestCurriculumStore(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self._prev_db = os.environ.get("DB_PATH")
        os.environ["DB_PATH"] = os.path.join(self._dir.name, "test-cms.db")
        self.store = CurriculumStore()

    def tearDown(self):
        if self._prev_db is None:
            os.environ.pop("DB_PATH", None)
        else:
            os.environ["DB_PATH"] = self._prev_db
        self._dir.cleanup()

    def test_curriculum_crud_and_rename(self):
        self.store.add_curriculum("C28", 2028)
        names = [c.curriculum for c in self.store.list_curriculums()]
        self.assertIn("C28", names)

        self.store.add_subject(
            SubjectRecord(
                curriculum="C28",
                subject_code="28CM101T",
                subject_name="English",
                semester=1,
                course_name="DCME",
                programming_language="",
                weekly_periods=3,
            )
        )
        # Rename curriculum safely across linked subjects.
        self.store.update_curriculum("C28", "C29", 2029)
        subjects = self.store.list_subjects(curriculum="C29")
        self.assertEqual(len(subjects), 1)
        self.assertEqual(subjects[0].subject_code, "28CM101T")
        self.assertEqual(subjects[0].weekly_periods, 3)

        # Cannot delete while subject references it.
        with self.assertRaises(ValueError):
            self.store.delete_curriculum("C29")

        self.store.delete_subject("C29", "28CM101T")
        self.store.delete_curriculum("C29")
        self.assertNotIn("C29", [c.curriculum for c in self.store.list_curriculums()])

        # Deleting a seeded default curriculum (C20) must persist after refresh.
        self.assertIn("C20", [c.curriculum for c in self.store.list_curriculums()])
        self.store.delete_curriculum("C20")
        self.assertNotIn("C20", [c.curriculum for c in self.store.list_curriculums()])
        fresh_store = CurriculumStore()
        self.assertNotIn("C20", [c.curriculum for c in fresh_store.list_curriculums()])

    def test_subject_exam_topic_and_exam_syllabus_crud(self):
        self.store.add_curriculum("C30", 2030)
        self.store.add_subject(
            SubjectRecord(
                curriculum="C30",
                subject_code="30CM101T",
                subject_name="Python Basics",
                semester=1,
                course_name="DCME",
                programming_language="Python",
                weekly_periods=6,
            )
        )
        self.store.update_subject(
            "C30",
            "30CM101T",
            SubjectRecord(
                curriculum="C30",
                subject_code="30CM101T",
                subject_name="Python Programming",
                semester=1,
                course_name="DCME",
                programming_language="Python",
                weekly_periods=5,
            ),
        )
        subj = self.store.list_subjects(curriculum="C30")[0]
        self.assertEqual(subj.subject_name, "Python Programming")
        self.assertEqual(subj.weekly_periods, 5)

        exam_id = self.store.add_exam_type("C30", 1, "Mid 1", 40.0)
        self.store.update_exam_type(exam_id, "C30", 1, "Mid Exam 1", 50.0)
        exams = self.store.list_exam_types(curriculum="C30", semester=1)
        self.assertEqual(exams[0].exam_name, "Mid Exam 1")
        self.assertEqual(exams[0].max_marks, 50.0)

        ch_id = self.store.add_topic(
            TopicRecord(
                id=0,
                curriculum="C30",
                subject_code="30CM101T",
                topic_code="1",
                topic_index="1",
                topic_type="theory",
                course_outcome="CO1",
                parent_topic_code=None,
                parent_topic_id=None,
                title="Introduction to Python",
                sort_order=1,
                source_page=34,
            )
        )
        lo_id = self.store.add_topic(
            TopicRecord(
                id=0,
                curriculum="C30",
                subject_code="30CM101T",
                topic_code="1.1",
                topic_index="1.1",
                topic_type="theory",
                course_outcome="CO1",
                parent_topic_code="1",
                parent_topic_id=ch_id,
                title="Install Python and run scripts",
                sort_order=2,
                source_page=35,
            )
        )
        topics = self.store.list_topics(curriculum="C30", subject_code="30CM101T")
        self.assertEqual(len(topics), 2)
        self.assertEqual(topics[1].parent_topic_id, ch_id)

        es_id = self.store.add_exam_syllabus(
            ExamSyllabusRecord(
                id=0,
                curriculum="C30",
                subject_code="30CM101T",
                exam_type_id=exam_id,
                exam_name="",
                semester=0,
                syllabus_scope="From L.O. 1.1 to L.O. 1.5",
                lo_start="1.1",
                lo_end="1.5",
                chapter_numbers="1",
                topics_summary="Intro and setup",
                source_page=35,
            )
        )
        self.store.update_exam_syllabus(
            es_id,
            ExamSyllabusRecord(
                id=es_id,
                curriculum="C30",
                subject_code="30CM101T",
                exam_type_id=exam_id,
                exam_name="",
                semester=0,
                syllabus_scope="Chapter 1",
                lo_start="1.1",
                lo_end="1.8",
                chapter_numbers="1",
                topics_summary="Updated scope",
                source_page=36,
            ),
        )
        syllabus_rows = self.store.list_exam_syllabus(curriculum="C30", subject_code="30CM101T")
        self.assertEqual(syllabus_rows[0].syllabus_scope, "Chapter 1")
        self.assertEqual(syllabus_rows[0].lo_end, "1.8")

        # Cleanup order respects foreign keys.
        self.store.delete_exam_syllabus(es_id)
        self.store.delete_topic(lo_id)
        self.store.delete_topic(ch_id)
        self.store.delete_exam_type(exam_id)
        self.store.delete_subject("C30", "30CM101T")
        self.store.delete_curriculum("C30")

    def test_curriculum_page_loads_all_tabs(self):
        app = QApplication.instance() or QApplication([])
        self.assertIsNotNone(app)
        page = CurriculumPage(self.store)
        try:
            self.assertEqual(page.tabs.count(), 5)
            self.assertGreaterEqual(page.curr_table.rowCount(), 3)
            self.assertGreaterEqual(page.subj_table.rowCount(), 39)
        finally:
            page.close()

    def test_curriculum_changes_sync_to_all_module_dropdowns(self):
        from qt_app import CMSWindow, apply_theme
        from timetable.service import TimetableService

        app = QApplication.instance() or QApplication([])
        apply_theme(app)
        window = CMSWindow(TimetableService())
        try:
            self.store.delete_curriculum("C20")
            self.store.add_curriculum("C29", 2029)
            window.pages["curriculum"].refresh()
            window.pages["curriculum"].data_changed.emit()

            combos = {
                "timetable.assign_curriculum": window.pages["timetable"].assign_curriculum,
                "timetable.tt_curriculum": window.pages["timetable"].tt_curriculum,
                "question_paper.curriculum": window.pages["question_paper"].curriculum,
                "co_entry.year": window.pages["co_entry"].year,
                "semester_marks.curriculum_filter": window.pages["semester_marks"].curriculum_filter,
                "attendance.curriculum": window.pages["attendance"].curriculum,
            }
            for name, combo in combos.items():
                values = [combo.itemData(i) for i in range(combo.count())]
                with self.subTest(combo=name):
                    self.assertNotIn("C20", values)
                    self.assertIn("C29", values)
        finally:
            window.close()
