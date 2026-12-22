"""Question-paper generation and question-bank module."""

from .bank import (
    ExamSyllabusEntry,
    list_curriculums,
    list_exam_semesters,
    list_exam_syllabus,
    list_master_subjects,
    list_subject_chapters,
    list_subject_topics,
    parse_question_bank_topics,
    select_question_bank_paper,
)
from .generator import (
    build_midterm_paper,
    extract_pdf_text,
    extract_topics,
    parse_topics,
    produce_paper,
)

__all__ = [
    "ExamSyllabusEntry",
    "build_midterm_paper",
    "extract_pdf_text",
    "extract_topics",
    "list_curriculums",
    "list_exam_semesters",
    "list_exam_syllabus",
    "list_master_subjects",
    "list_subject_chapters",
    "list_subject_topics",
    "parse_question_bank_topics",
    "parse_topics",
    "produce_paper",
    "select_question_bank_paper",
]
