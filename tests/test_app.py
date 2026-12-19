"""Tests for the standard-Tkinter CMS dashboard and navigation."""

import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from cms_timetable.ui import TimetableWorkspace
from main import CMSApp, MODULES
from question_paper import QuestionPaperGenerator


class TestCMSApp(unittest.TestCase):
    def setUp(self) -> None:
        self.app = CMSApp(
            db_checker=lambda: (True, "Connected (localhost:5432/cms)")
        )
        self.app.withdraw()
        self.app.update_idletasks()
        self.app.update()

    def tearDown(self) -> None:
        self.app.destroy()

    def test_starts_on_dashboard_with_six_module_cards(self) -> None:
        self.assertEqual(self.app.active_view, "dashboard")
        self.assertEqual(len(self.app.cards), len(MODULES))
        self.assertEqual(
            [card.module["key"] for card in self.app.cards],
            [
                "timetable",
                "question_paper",
                "co_entry",
                "admission",
                "semester_marks",
                "attendance",
            ],
        )
        self.assertIsInstance(self.app, tk.Tk)

    def test_opening_each_module_and_returning_to_dashboard(self) -> None:
        for module in MODULES:
            self.app.open_module(module["key"])
            self.app.update_idletasks()
            self.assertEqual(self.app.active_view, module["key"])

            self.app.show_dashboard()
            self.app.update_idletasks()
            self.assertEqual(self.app.active_view, "dashboard")

    def test_timetable_card_opens_workspace_and_preserves_state(self) -> None:
        self.app.open_module("timetable")
        self.app.update_idletasks()
        self.assertIsNone(self.app._module_canvas)
        self.assertIsInstance(self.app.timetable_workspace, TimetableWorkspace)
        self.assertTrue(self.app.timetable_workspace.winfo_exists())

        dataset = self.app.timetable_service.load_workspace()
        result = self.app.timetable_service.generate_draft(dataset, random_seed=42)
        self.assertEqual(result.status, "success")
        self.app.timetable_workspace._on_workspace_loaded(dataset)
        self.app.timetable_workspace._on_generation_finished(result)
        self.app.update_idletasks()
        self.assertEqual(self.app.timetable_workspace.active_page, "designer")
        self.assertEqual(len(self.app._timetable_sessions), len(result.sessions))

        self.app.show_dashboard()
        self.app.update_idletasks()
        self.assertIsNone(self.app.timetable_workspace)

        self.app.open_module("timetable")
        self.app.update_idletasks()
        self.assertIsNotNone(self.app.timetable_workspace)
        self.assertEqual(len(self.app.timetable_workspace.current_sessions), len(result.sessions))

    def test_timetable_pages_support_scrollbars_and_mousewheel(self) -> None:
        self.app.open_module("timetable")
        self.app.update_idletasks()
        workspace = self.app.timetable_workspace
        self.assertIsNotNone(workspace)
        self.assertEqual(
            set(workspace.page_canvases),
            {"subjects", "staff", "timings", "designer"},
        )
        self.assertEqual(set(workspace.page_views), set(workspace.page_canvases))

        event = SimpleNamespace(widget=self.app, delta=-120, num=None)
        canvas = workspace.page_canvases["subjects"]
        with (
            patch.object(canvas, "yview", return_value=(0.2, 0.8)),
            patch.object(canvas, "yview_scroll") as page_scroll,
        ):
            self.assertEqual(workspace._on_page_mousewheel(event), "break")
            page_scroll.assert_called_once_with(1, "units")

    def test_question_paper_card_opens_generator(self) -> None:
        self.app.open_module("question_paper")
        self.app.update_idletasks()
        self.assertIsInstance(self.app.question_paper_generator, QuestionPaperGenerator)
        self.assertTrue(self.app.question_paper_generator.winfo_exists())
        self.assertIsInstance(self.app._module_canvas, tk.Canvas)

    def test_planned_modules_open_in_scrollable_pages(self) -> None:
        self.app.open_module("admission")
        self.app.update_idletasks()

        self.assertEqual(self.app.active_view, "admission")
        self.assertIsInstance(self.app._module_canvas, tk.Canvas)

        self.app.show_dashboard()
        self.app.update_idletasks()
        self.assertIsNone(self.app._module_canvas)

    def test_mousewheel_scrolls_dashboard_and_module_canvases(self) -> None:
        event = SimpleNamespace(widget=self.app, delta=-4, num=None)
        with (
            patch.object(self.app.dashboard_canvas, "yview", return_value=(0.2, 0.8)),
            patch.object(self.app.dashboard_canvas, "yview_scroll") as dashboard_scroll,
        ):
            self.assertEqual(self.app._on_mousewheel(event), "break")
            dashboard_scroll.assert_called_once_with(1, "units")

        self.app.open_module("question_paper")
        with (
            patch.object(self.app._module_canvas, "yview", return_value=(0.2, 0.8)),
            patch.object(self.app._module_canvas, "yview_scroll") as module_scroll,
        ):
            self.assertEqual(self.app._on_mousewheel(event), "break")
            module_scroll.assert_called_once_with(1, "units")

    def test_question_paper_text_controls_route_trackpad_scroll(self) -> None:
        self.app.open_module("question_paper")
        self.app.update_idletasks()
        generator = self.app.question_paper_generator
        self.assertTrue(generator.topics_input.bind("<MouseWheel>"))
        self.assertTrue(generator.preview.bind("<MouseWheel>"))

        event = SimpleNamespace(widget=generator.preview, delta=-1, num=None)
        with (
            patch.object(generator.preview, "yview", return_value=(0.2, 0.8)),
            patch.object(generator.preview, "yview_scroll") as preview_scroll,
        ):
            self.assertEqual(self.app._on_mousewheel(event), "break")
            preview_scroll.assert_called_once_with(1, "units")

    def test_zero_delta_wheel_events_still_scroll(self) -> None:
        self.app._last_wheel_units = -1
        event = SimpleNamespace(widget=self.app, delta=0, num=None)
        with (
            patch.object(self.app.dashboard_canvas, "yview", return_value=(0.2, 0.8)),
            patch.object(self.app.dashboard_canvas, "yview_scroll") as dashboard_scroll,
        ):
            self.assertEqual(self.app._on_mousewheel(event), "break")
            dashboard_scroll.assert_called_once_with(-1, "units")

    def test_grid_reflows_on_narrow_width(self) -> None:
        self.app._reflow_cards(700)
        self.assertEqual(self.app._grid_columns, 1)

        self.app._reflow_cards(1060)
        self.assertEqual(self.app._grid_columns, 2)

    def test_bars_do_not_clip_children(self) -> None:
        self.assertGreaterEqual(
            self.app.statusbar.winfo_reqheight(),
            self.app.db_retry_btn.winfo_reqheight(),
        )
        self.assertGreaterEqual(
            self.app.topbar.winfo_reqheight(),
            38,
        )

    def test_invalid_module_key_raises(self) -> None:
        with self.assertRaises(ValueError):
            self.app.open_module("unknown")


if __name__ == "__main__":
    unittest.main()
