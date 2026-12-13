"""Tests for the mid-term question paper builder."""

import sys
import types
import unittest
from unittest.mock import patch

from question_paper import (
    build_midterm_paper,
    extract_pdf_text,
    extract_topics,
    parse_topics,
)


class TestMidtermPaperBuilder(unittest.TestCase):
    def test_generates_requested_sections_and_internal_choices(self) -> None:
        paper = build_midterm_paper(
            "Computer Science",
            "B.Sc. Year 2",
            "90 minutes",
            ["Arrays", "Linked Lists", "Stacks"],
        )

        self.assertIn("Maximum Marks: 40", paper)
        self.assertIn("SECTION A (16 MARKS)", paper)
        self.assertIn("1. Fill in the blanks (4 x 1 = 4 marks)", paper)
        self.assertIn("Answer questions 2 to 5 (4 x 3 = 12 marks)", paper)
        self.assertIn("SECTION B (24 MARKS)", paper)
        self.assertIn("One defining feature of Arrays is ________.", paper)
        self.assertIn("1(a)", paper)
        self.assertIn("1(d)", paper)
        self.assertIn("Student Name:", paper)
        self.assertIn("Roll No:", paper)
        for number in (6, 7, 8):
            self.assertIn(f"{number}. (a)", paper)
        self.assertEqual(paper.count("   (b)"), 3)
        self.assertEqual(paper.count("[1 mark]"), 4)
        self.assertEqual(paper.count("[3 marks]"), 4)
        self.assertEqual(paper.count("[8 marks]"), 6)
        self.assertEqual(paper.count("   OR"), 3)

    def test_uses_lesson_sentences_for_fill_in_the_blanks(self) -> None:
        source_text = (
            "A stack is a linear data structure that follows last in first out order. "
            "Stacks are used in many computer science applications."
        )

        paper = build_midterm_paper(
            "Computer Science",
            "B.Sc. Year 2",
            "90 minutes",
            ["stack"],
            source_text,
        )

        self.assertIn(
            "A ________ is a linear data structure that follows last in first out order.",
            paper,
        )

    def test_questions_use_and_validate_lesson_evidence(self) -> None:
        source_text = (
            "A stack is a linear data structure that follows last in first out order. "
            "The push operation adds an item to the top of a stack. "
            "The pop operation removes the item from the top of a stack."
        )

        paper = build_midterm_paper(
            "Computer Science",
            "B.Sc. Year 2",
            "90 minutes",
            ["Stack"],
            source_text,
        )

        self.assertIn("Trace three operations on Stack", paper)
        self.assertNotIn('"A stack is a linear data structure', paper)
        self.assertIn("Trace the push operation on a suitable example of Stack", paper)
        self.assertIn("Explain how the pop operation changes the state of Stack", paper)
        self.assertIn("Trace a sequence involving Stack", paper)
        with self.assertRaisesRegex(ValueError, "not found in the lesson text: Trees"):
            build_midterm_paper(
                "Computer Science",
                "B.Sc. Year 2",
                "90 minutes",
                ["Trees"],
                source_text,
            )

    def test_difficulty_changes_depth_and_programming_choices(self) -> None:
        lesson = (
            "A stack is a linear data structure that follows last in first out order. "
            "The push operation adds an item to the top of a stack."
        )
        easy_paper = build_midterm_paper(
            "Computer Science",
            "B.Sc. Year 2",
            "90 minutes",
            ["Stack"],
            lesson,
            difficulty="Easy",
            include_programming=True,
            programming_language="C",
        )
        hard_paper = build_midterm_paper(
            "Computer Science",
            "B.Sc. Year 2",
            "90 minutes",
            ["Stack"],
            lesson,
            difficulty="Hard",
            include_programming=True,
            programming_language="Python",
        )

        self.assertIn("Difficulty Level: Easy", easy_paper)
        self.assertIn("Difficulty Level: Hard", hard_paper)
        self.assertIn("C program", easy_paper)
        self.assertIn("implement push and pop", easy_paper)
        self.assertIn("Python program", hard_paper)
        self.assertIn("evaluate a postfix expression", hard_paper)
        self.assertIn("time and space complexity", hard_paper)

    def test_programming_questions_are_optional_for_other_subjects(self) -> None:
        paper = build_midterm_paper(
            "History",
            "B.A. Year 2",
            "90 minutes",
            ["Industrial Revolution", "Urbanization"],
            difficulty="Hard",
        )

        self.assertIn("Difficulty Level: Hard", paper)
        self.assertIn("Critically evaluate the significance of Industrial Revolution", paper)
        self.assertNotIn("Python program", paper)
        self.assertNotIn("program to", paper)

    def test_parses_topics_and_suggests_topics_from_pdf_text(self) -> None:
        self.assertEqual(
            parse_topics("Arrays, Linked Lists\nStacks; Queues"),
            ["Arrays", "Linked Lists", "Stacks", "Queues"],
        )
        self.assertIn("Data Structures", extract_topics("Data Structures\nStacks use nodes."))

    def test_extracts_text_from_selected_pdfs(self) -> None:
        class FakePage:
            def extract_text(self) -> str:
                return "A stack is a linear data structure."

        class FakePdfReader:
            def __init__(self, _path: str) -> None:
                self.pages = [FakePage()]

        pdf_module = types.ModuleType("pypdf")
        pdf_module.PdfReader = FakePdfReader
        errors_module = types.ModuleType("pypdf.errors")
        errors_module.PdfReadError = type("PdfReadError", (Exception,), {})
        with patch.dict(
            sys.modules,
            {"pypdf": pdf_module, "pypdf.errors": errors_module},
        ):
            self.assertEqual(
                extract_pdf_text(["lesson.pdf"]),
                "A stack is a linear data structure.",
            )

    def test_rejects_missing_subject_or_source(self) -> None:
        with self.assertRaisesRegex(ValueError, "Subject"):
            build_midterm_paper("", "B.Sc. Year 2", "90 minutes", ["Arrays"])

        with self.assertRaisesRegex(ValueError, "Enter topics or upload"):
            build_midterm_paper("Computer Science", "B.Sc. Year 2", "90 minutes", [])


if __name__ == "__main__":
    unittest.main()
