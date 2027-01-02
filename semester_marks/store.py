"""SBTET semester-results PDF extraction and curriculum-aware Excel export."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Iterable

from pypdf import PdfReader


@dataclass(frozen=True)
class SubjectMark:
    paper_code: str
    external: float | None
    internal: float | None
    total: float | None
    raw_total: str = ""


@dataclass(frozen=True)
class StudentResult:
    curriculum: str
    pin: str
    name: str
    exam_session: str
    subjects: tuple[SubjectMark, ...] = field(default_factory=tuple)
    source_file: str = ""


_PIN_RE = re.compile(r"\bPIN\s+([0-9]{5}-?[A-Z]{2,4}-?[0-9]{3})\b", re.I)
_CURRICULUM_RE = re.compile(r"\bDIPLOMA\s+(C-?\d{2})\b", re.I)
_NAME_RE = re.compile(r"^Name\s+(.+)$", re.I | re.M)
_MONTH_RE = re.compile(r"Month\s*\n?\s*&\s*Year\s+(.+)$", re.I | re.M)
# SBTET PDF text extraction sometimes wraps a subject row over two lines.
# This expression therefore accepts any whitespace between the row fields.
_SUBJECT_RE = re.compile(
    r"(?<![A-Z0-9])(?P<code>(?:[A-Z]{2,4}-)?\d{3})\s+"
    r"(?P<ext>\d+(?:\.\d+)?|AB|A|-)\s+"
    r"(?P<int>\d+(?:\.\d+)?|AB|A|-)\s+"
    r"(?P<total>\d+(?:\.\d+)?|AB|A|-)\s+"
    r"(?P<gp>\d+(?:\.\d+)?|-)\s+"
    r"(?P<credits>\d+(?:\.\d+)?|-)\s+"
    r"(?P<grade>[A-Z][+-]?|-)\s+(?P<result>[A-Z]+|-)(?![A-Z])",
    re.I,
)


def _number(value: str) -> float | None:
    value = value.strip().upper()
    if value in {"", "-", "AB", "A"}:
        return None
    try:
        return float(value)
    except ValueError:
        return None


def parse_results_text(text: str, source_file: str = "") -> list[StudentResult]:
    """Parse student result blocks from text extracted from an SBTET PDF."""
    matches = list(_PIN_RE.finditer(text))
    if not matches:
        return []
    # Some layouts put the curriculum before each group, others inside each record.
    header_layout = _CURRICULUM_RE.search(text, 0, matches[0].start()) is not None
    curriculum = ""
    previous_start = 0
    month_match = _MONTH_RE.search(text)
    default_session = " ".join(month_match.group(1).split()) if month_match else ""
    results: list[StudentResult] = []

    for index, pin_match in enumerate(matches):
        block_end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        block = text[pin_match.start():block_end]
        name_match = _NAME_RE.search(block)
        name = " ".join(name_match.group(1).split()) if name_match else ""
        if header_layout:
            headers = _CURRICULUM_RE.finditer(text, previous_start, pin_match.start())
            previous_start = pin_match.end()
        else:
            headers = _CURRICULUM_RE.finditer(block)
        for header in headers:
            curriculum = header.group(1).upper().replace("-", "")
        month = _MONTH_RE.search(block)
        session = " ".join(month.group(1).split()) if month else default_session
        subjects: list[SubjectMark] = []
        for match in _SUBJECT_RE.finditer(block):
            subjects.append(SubjectMark(
                paper_code=match.group("code").upper(),
                external=_number(match.group("ext")),
                internal=_number(match.group("int")),
                total=_number(match.group("total")),
                raw_total=match.group("total").upper(),
            ))
        results.append(StudentResult(
            curriculum=curriculum,
            pin=pin_match.group(1).upper(),
            name=name,
            exam_session=session,
            subjects=tuple(subjects),
            source_file=source_file,
        ))
    return results


def parse_results_pdf(path: str | Path) -> list[StudentResult]:
    pdf_path = Path(path)
    reader = PdfReader(str(pdf_path))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    return parse_results_text(text, pdf_path.name)


def collect_pdf_files(paths: Iterable[str | Path]) -> list[Path]:
    """Resolve each selected PDF once, including files in nested folders."""
    pdf_files: list[Path] = []
    for item in paths:
        path = Path(item)
        if path.is_dir():
            pdf_files.extend(file for file in path.rglob("*.[pP][dD][fF]") if file.is_file())
        elif path.is_file() and path.suffix.lower() == ".pdf":
            pdf_files.append(path)
    return sorted({p.resolve() for p in pdf_files})


def parse_results_paths(paths: Iterable[str | Path]) -> tuple[list[StudentResult], list[str]]:
    """Parse PDF paths and folders (including nested folders), returning errors separately."""
    results: list[StudentResult] = []
    errors: list[str] = []
    for path in collect_pdf_files(paths):
        try:
            parsed = parse_results_pdf(path)
            if parsed:
                results.extend(parsed)
            else:
                errors.append(f"{path.name}: no text-based student result detected.")
        except Exception as exc:
            errors.append(f"{path.name}: {exc}")
    return results, errors


def subject_suffix(code: str) -> str:
    """Return the final three-digit SBTET paper identifier."""
    match = re.search(r"(\d{3})$", str(code).strip().upper())
    return match.group(1) if match else str(code).strip().upper()


def map_student_marks(
    results: Iterable[StudentResult],
    curriculum_subjects: Iterable[object],
) -> tuple[list[dict[str, object]], list[str]]:
    """Map PDF paper identifiers to selected curriculum subject codes."""
    subjects = list(curriculum_subjects)
    by_suffix: dict[str, object] = {}
    ambiguous: set[str] = set()
    for subject in subjects:
        suffix = subject_suffix(subject.code)
        if suffix in by_suffix:
            ambiguous.add(suffix)
        by_suffix[suffix] = subject
    for suffix in ambiguous:
        by_suffix.pop(suffix, None)

    rows: list[dict[str, object]] = []
    warnings: list[str] = []
    for student in results:
        marks: dict[str, object] = {}
        mark_details: dict[str, dict[str, object]] = {}
        for paper in student.subjects:
            suffix = subject_suffix(paper.paper_code)
            subject = by_suffix.get(suffix)
            if subject is None:
                warnings.append(
                    f"{student.pin}: PDF subject {paper.paper_code} does not uniquely match the selected curriculum."
                )
                continue
            marks[subject.code] = (
                paper.total if paper.total is not None else (paper.raw_total or None)
            )
            mark_details[subject.code] = {
                "external": paper.external,
                "internal": paper.internal,
                "total": paper.total if paper.total is not None else (paper.raw_total or None),
            }
        rows.append({
            "pin": student.pin,
            "name": student.name,
            "exam_session": student.exam_session,
            "source_file": student.source_file,
            "marks": marks,
            "mark_details": mark_details,
        })
    return rows, warnings


def export_results_xlsx(
    output_path: str | Path,
    rows: list[dict[str, object]],
    subjects: Iterable[object],
    curriculum: str,
    semester: int,
    shift: str,
    exam_type: str,
) -> Path:
    """Write student rows with external, internal and total marks per subject."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    subject_list = list(subjects)
    path = Path(output_path)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Semester Results"
    headers = ["Curriculum", "Semester", "Shift", "Exam Type", "PIN", "Student Name"]
    for subject in subject_list:
        headers.extend([
            f"{subject.code} External",
            f"{subject.code} Internal",
            subject.code,
        ])
    headers.extend(["Exam Session", "Source PDF"])
    sheet.append(headers)
    for row in rows:
        values = [curriculum, semester, shift, exam_type, row["pin"], row["name"]]
        details = row.get("mark_details", {})
        marks = row.get("marks", {})
        for subject in subject_list:
            detail = details.get(subject.code, {}) if isinstance(details, dict) else {}
            values.extend([
                detail.get("external"),
                detail.get("internal"),
                marks.get(subject.code),
            ])
        values.extend([row["exam_session"], row["source_file"]])
        sheet.append(values)

    header_fill = PatternFill("solid", fgColor="24476B")
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
    sheet.freeze_panes = "G2"
    sheet.auto_filter.ref = sheet.dimensions
    for column in sheet.columns:
        letter = get_column_letter(column[0].column)
        width = min(max(max(len(str(cell.value or "")) for cell in column) + 2, 12), 28)
        sheet.column_dimensions[letter].width = width
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)
    return path
