"""Smoke tests for the PySide6 application shell."""

import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import unittest
from PySide6.QtWidgets import QApplication
from main import CMSWindow
from cms_timetable.service import TimetableService


class TestCMSWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = CMSWindow(TimetableService())

    def tearDown(self):
        self.window.close()

    def test_dashboard_is_initial_page(self):
        self.assertEqual(self.window.stack.currentIndex(), 0)
        self.assertIn("dashboard", self.window.pages)

    def test_navigation_switches_to_timetable_and_question_paper(self):
        self.window.navigate("timetable")
        self.assertEqual(self.window.stack.currentIndex(), 1)
        self.window.navigate("question_paper")
        self.assertEqual(self.window.stack.currentIndex(), 2)

    def test_all_modules_have_pages(self):
        self.assertEqual(len(self.window.pages), 7)


if __name__ == "__main__":
    unittest.main()
