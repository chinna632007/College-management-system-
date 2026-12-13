"""Tests for the CustomTkinter CMS dashboard and module navigation."""

import os
import unittest

os.environ.setdefault("CTK_COLOR_THEME", "blue")

import customtkinter as ctk

from main import CMSApp, MODULES


class TestCMSApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        ctk.set_appearance_mode("light")
        ctk.set_default_color_theme("blue")

    def setUp(self) -> None:
        self.app = CMSApp(
            db_checker=lambda: (True, "Connected (localhost:5432/cms)")
        )
        self.app.withdraw()
        self.app.update_idletasks()
        self.app.update()

    def tearDown(self) -> None:
        self.app.destroy()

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
            self.app.update_idletasks()
            self.assertEqual(self.app.active_view, module["key"])

            self.app.show_dashboard()
            self.app.update_idletasks()
            self.assertEqual(self.app.active_view, "dashboard")

    def test_grid_reflows_on_narrow_width(self) -> None:
        self.app.geometry("700x600")
        self.app.update()
        self.app._reflow_cards()
        self.assertEqual(self.app._grid_columns, 1)

        self.app.geometry("1060x700")
        self.app.update()
        self.app._reflow_cards()
        self.assertEqual(self.app._grid_columns, 2)

    def test_invalid_module_key_raises(self) -> None:
        with self.assertRaises(ValueError):
            self.app.open_module("unknown")


if __name__ == "__main__":
    unittest.main()
