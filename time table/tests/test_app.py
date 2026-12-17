"""Tests for the standalone Tkinter Timetable Generator application."""

import os
import sys
import unittest

try:
    import tkinter as tk
    from main import TimetableApp
    TK_AVAILABLE = True
except ModuleNotFoundError:
    TK_AVAILABLE = False

HAS_DISPLAY = sys.platform == "win32" or bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


@unittest.skipUnless(TK_AVAILABLE and HAS_DISPLAY, "tkinter or display server is not available")
class TestTimetableApp(unittest.TestCase):
    def setUp(self) -> None:
        self.app = TimetableApp()
        self.app.withdraw()
        self.app.update_idletasks()
        self.app.update()

    def tearDown(self) -> None:
        self.app.destroy()

    def test_launches_directly_into_timetable_workspace(self) -> None:
        self.assertIsInstance(self.app, tk.Tk)
        self.assertTrue(self.app.workspace.winfo_exists())


if __name__ == "__main__":
    unittest.main()
