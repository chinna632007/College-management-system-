"""Smoke tests for the PySide6 application shell."""

import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import unittest
from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QPushButton
from main import CMSWindow
from cms_timetable.service import TimetableService
from qt_app import MODULES, SymbolComboBox, SymbolSpinBox, apply_theme


class TestCMSWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        apply_theme(cls.app)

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

    def test_navigation_and_primary_actions_have_icons(self):
        for key, label, _icon_name in MODULES:
            button = self.window.nav_buttons[key]
            self.assertEqual(button.text(), label)
            self.assertEqual(button.accessibleName(), label)
            self.assertFalse(button.icon().isNull())

        timetable_buttons = self.window.pages["timetable"].findChildren(QPushButton)
        self.assertTrue(
            any(
                button.accessibleName() == "Add subject" and not button.icon().isNull()
                for button in timetable_buttons
            )
        )

    def test_timetable_spinboxes_show_plus_minus_and_dropdown_arrows(self):
        timetable = self.window.pages["timetable"]
        for spinbox in (
            timetable.subject_periods,
            timetable.subject_length,
            timetable.staff_max,
            timetable.periods,
            timetable.break_after,
        ):
            self.assertIsInstance(spinbox, SymbolSpinBox)
            self.assertEqual(
                spinbox.buttonSymbols(),
                QAbstractSpinBox.ButtonSymbols.PlusMinus,
            )
        self.assertIsInstance(timetable.subject_room, SymbolComboBox)
        self.assertIn("QComboBox::down-arrow", self.app.styleSheet())
        self.assertEqual(
            timetable.palette().color(timetable.backgroundRole()).name(),
            "#eef3f8",
        )


if __name__ == "__main__":
    unittest.main()
