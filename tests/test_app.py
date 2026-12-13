"""Tests for the CMS desktop dashboard and module cards."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from main import CMSApp, MODULES


class TestCMSApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.qapp = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.app = CMSApp(db_checker=lambda: (True, "Connected (localhost:5432/cms)"))
        self.app.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        self.app.show()
        self.qapp.processEvents()

    def tearDown(self) -> None:
        self.app.close()
        self.app.deleteLater()

    def test_starts_on_dashboard_with_two_module_cards(self) -> None:
        self.assertEqual(self.app.active_view, "dashboard")
        self.assertEqual(len(self.app.cards), len(MODULES))
        self.assertEqual(
            [card.module["key"] for card in self.app.cards],
            ["timetable", "question_paper"],
        )

    def test_opening_each_module_and_returning_to_dashboard(self) -> None:
        for module in MODULES:
            self.app.open_module(module["key"])
            self.assertEqual(self.app.active_view, module["key"])
            self.assertEqual(
                self.app.stack.currentIndex(),
                self.app._page_indices[module["key"]],
            )

            self.app.show_dashboard()
            self.assertEqual(self.app.active_view, "dashboard")
            self.assertEqual(
                self.app.stack.currentIndex(),
                self.app._page_indices["dashboard"],
            )

    def test_grid_reflows_on_narrow_width(self) -> None:
        self.assertEqual(self.app._grid_cols, 2)
        self.app.resize(700, 600)
        self.qapp.processEvents()
        self.assertEqual(self.app._grid_cols, 1)
        self.app.resize(1060, 680)
        self.qapp.processEvents()
        self.assertEqual(self.app._grid_cols, 2)

    def test_invalid_module_key_raises(self) -> None:
        with self.assertRaises(ValueError):
            self.app.open_module("unknown")


if __name__ == "__main__":
    unittest.main()
