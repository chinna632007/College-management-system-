"""Parse official SBTET AP semester results PDFs and persist them in SQLite."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
import re
import sqlite3

from pypdf import PdfReader

from db import get_connection


@dataclass(frozen=True)
class SubjectResult:
    paper_code: str
    external: float | None
    internal: float | None
    total: float | None
    grade_points: float | None
    credits_earned: float | None
    grade: str
    sub_result: str
    raw_external: str = ""
    raw_internal: str = ""
    raw_total: str = ""


@dataclass(frozen=True)
class StudentSemesterResult:
    curriculum: str
    semester: int
    exam_session: str
    pin: str
    student_name: str
    branch_name: str
    grand_total: float | None
    gpa: float | None
    result: str
    subjects: tuple[SubjectResult, ...] = field(default_factory=tuple)
    source_file: str = ""
    exam_type: str = "Regular"


_PIN_RE = re.compile(r"\bPIN\s+([0-9]{5}-?[A-Z]{2,4}-?[0-9]{3})\b", re.IGNORECASE)
_CURRICULUM_RE = re.compile(r"\bDIPLOMA\s+(C-?\d{2})\b", re.IGNORECASE)
_NAME_RE = re.compile(r"^Name\s+(.+)$", re.IGNORECASE | re.MULTILINE)
_BRANCH_RE = re.compile(r"Branch\s*\n?\s*Name\s+(.+)$", re.IGNORECASE | re.MULTILINE)
_GRAND_TOTAL_RE = re.compile(r"Grand\s*\n?\s*Total\s+([0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)
_GPA_RE = re.compile(r"\bGPA\s+([0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)
_RESULT_RE = re.compile(r"^Result[ \t]+([A-Z]+(?:[ \t]+[A-Z]+)*)", re.IGNORECASE | re.MULTILINE)
_MONTH_RE = re.compile(r"Month\s*\n?\s*&\s*Year\s+(.+)$", re.IGNORECASE | re.MULTILINE)
_SUBJECT_ROW_RE = re.compile(
    r"^(?P<paper>(?:[A-Z]{2,4}-)?\d{3})\s+"
    r"(?P<ext>\d+(?:\.\d+)?|AB|A|-)\s+"
    r"(?P<int>\d+(?:\.\d+)?|AB|A|-)\s+"
    r"(?P<tot>\d+(?:\.\d+)?|AB|A|-)\s+"
    r"(?P<gp>\d+(?:\.\d+)?|-)\s+"
    r"(?P<cr>\d+(?:\.\d+)?|-)\s+"
    r"(?P<grade>[A-Z][+-]?|-)\s+"
    r"(?P<res>[A-Z]+|-)\s*$",
    re.IGNORECASE,
)


def _to_float(token: str) -> float | None:
    text = token.strip()
    if not text or text in {"-", "AB", "A"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _infer_semester(papers: list[SubjectResult]) -> int:
    for subj in papers:
        digits = re.search(r"(\d{3})", subj.paper_code)
        if digits:
            sem = int(digits.group(1)[0])
            if 1 <= sem <= 6:
                return sem
    return 0


def parse_results_text(text: str, source_file: str = "") -> list[StudentSemesterResult]:
    """Parse one or more SBTET AP student result blocks from extracted PDF text."""
    matches = list(_PIN_RE.finditer(text))
    if not matches:
        return []

    global_curr_match = _CURRICULUM_RE.search(text)
    global_curr = (
        global_curr_match.group(1).upper().replace("-", "")
        if global_curr_match
        else "C23"
    )
    global_month_match = _MONTH_RE.search(text)
    global_month = (
        " ".join(global_month_match.group(1).split())
        if global_month_match
        else ""
    )

    results: list[StudentSemesterResult] = []
    for idx, pin_match in enumerate(matches):
        start = pin_match.start()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        block = text[start:end]

        pin = pin_match.group(1).upper()
        name_m = _NAME_RE.search(block)
        student_name = " ".join(name_m.group(1).split()) if name_m else ""

        branch_m = _BRANCH_RE.search(block)
        branch_name = " ".join(branch_m.group(1).split()) if branch_m else ""

        month_m = _MONTH_RE.search(block)
        exam_session = " ".join(month_m.group(1).split()) if month_m else global_month

        curr_m = _CURRICULUM_RE.search(block)
        curriculum = curr_m.group(1).upper().replace("-", "") if curr_m else global_curr

        subjects: list[SubjectResult] = []
        for raw_line in block.splitlines():
            m = _SUBJECT_ROW_RE.match(raw_line.strip())
            if not m:
                continue
            ext_raw, int_raw, tot_raw = m.group("ext"), m.group("int"), m.group("tot")
            subjects.append(
                SubjectResult(
                    paper_code=m.group("paper").upper(),
                    external=_to_float(ext_raw),
                    internal=_to_float(int_raw),
                    total=_to_float(tot_raw),
                    grade_points=_to_float(m.group("gp")),
                    credits_earned=_to_float(m.group("cr")),
                    grade=m.group("grade").upper(),
                    sub_result=m.group("res").upper(),
                    raw_external=ext_raw.upper(),
                    raw_internal=int_raw.upper(),
                    raw_total=tot_raw.upper(),
                )
            )

        gt_m = _GRAND_TOTAL_RE.search(block)
        grand_total = float(gt_m.group(1)) if gt_m else (
            round(sum(s.total for s in subjects if s.total is not None), 2)
            if subjects
            else None
        )
        gpa_m = _GPA_RE.search(block)
        gpa = float(gpa_m.group(1)) if gpa_m else None

        res_m = _RESULT_RE.search(block)
        result_label = " ".join(res_m.group(1).split()).upper() if res_m else ""

        upper_all = (block + "\n" + text).upper()
        has_prev_passed = any(s.sub_result == "N" for s in subjects)
        exam_type = (
            "Supplementary"
            if (
                has_prev_passed
                or "SUPPLEMENTARY" in upper_all
                or re.search(r"\bSUPPLY\b", upper_all)
            )
            else "Regular"
        )

        semester = _infer_semester(subjects)
        results.append(
            StudentSemesterResult(
                curriculum=curriculum,
                semester=semester,
                exam_session=exam_session,
                pin=pin,
                student_name=student_name,
                branch_name=branch_name,
                grand_total=grand_total,
                gpa=gpa,
                result=result_label,
                subjects=tuple(subjects),
                source_file=source_file,
                exam_type=exam_type,
            )
        )
    return results


def parse_results_pdf(pdf_path: str | Path) -> list[StudentSemesterResult]:
    """Read a single official SBTET results PDF and extract all student records."""
    path = Path(pdf_path)
    reader = PdfReader(str(path))
    full_text = "\n".join((page.extract_text() or "") for page in reader.pages)
    return parse_results_text(full_text, source_file=path.name)


def parse_results_folder(folder: str | Path) -> tuple[list[StudentSemesterResult], list[str]]:
    """Scan every PDF in a folder and return (all_student_results, error_messages)."""
    root = Path(folder)
    all_results: list[StudentSemesterResult] = []
    errors: list[str] = []
    for pdf_path in sorted(root.glob("*.pdf")):
        try:
            parsed = parse_results_pdf(pdf_path)
            if not parsed:
                errors.append(f"{pdf_path.name}: no student results detected (check if scanned image).")
            else:
                all_results.extend(parsed)
        except Exception as exc:
            errors.append(f"{pdf_path.name}: {exc}")
    return all_results, errors


class SemesterMarksStore:
    """SQLite persistence for imported semester results and per-subject marks."""

    def __init__(
        self,
        connection_factory: Callable[[], sqlite3.Connection] = get_connection,
    ) -> None:
        self._connect = connection_factory

    def _open(self) -> sqlite3.Connection:
        conn = self._connect()
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def ensure_schema(self) -> None:
        with closing(self._open()) as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS semester_results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    curriculum TEXT NOT NULL,
                    semester INTEGER NOT NULL,
                    exam_session TEXT NOT NULL,
                    pin TEXT NOT NULL,
                    student_name TEXT NOT NULL,
                    branch_name TEXT NOT NULL DEFAULT '',
                    grand_total REAL,
                    gpa REAL,
                    result TEXT NOT NULL DEFAULT '',
                    source_file TEXT NOT NULL DEFAULT '',
                    exam_type TEXT NOT NULL DEFAULT 'Regular',
                    updated_at TEXT NOT NULL,
                    UNIQUE (curriculum, semester, exam_session, pin)
                );

                CREATE TABLE IF NOT EXISTS semester_subject_marks (
                    result_id INTEGER NOT NULL REFERENCES semester_results(id) ON DELETE CASCADE,
                    paper_code TEXT NOT NULL,
                    external REAL,
                    internal REAL,
                    total REAL,
                    grade_points REAL,
                    credits_earned REAL,
                    grade TEXT NOT NULL DEFAULT '',
                    sub_result TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (result_id, paper_code)
                );
                """
            )
            cols = {r[1] for r in conn.execute("PRAGMA table_info(semester_results)")}
            if "exam_type" not in cols:
                conn.execute(
                    "ALTER TABLE semester_results ADD COLUMN exam_type TEXT NOT NULL DEFAULT 'Regular'"
                )
            conn.commit()

    def upsert_results(self, results: list[StudentSemesterResult]) -> int:
        if not results:
            return 0
        self.ensure_schema()
        now = datetime.now(timezone.utc).isoformat()
        with closing(self._open()) as conn:
            for item in results:
                conn.execute(
                    """
                    INSERT INTO semester_results (
                        curriculum, semester, exam_session, pin, student_name,
                        branch_name, grand_total, gpa, result, source_file, exam_type, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(curriculum, semester, exam_session, pin) DO UPDATE SET
                        student_name = excluded.student_name,
                        branch_name = excluded.branch_name,
                        grand_total = excluded.grand_total,
                        gpa = excluded.gpa,
                        result = excluded.result,
                        source_file = excluded.source_file,
                        exam_type = excluded.exam_type,
                        updated_at = excluded.updated_at
                    """,
                    (
                        item.curriculum,
                        item.semester,
                        item.exam_session,
                        item.pin,
                        item.student_name,
                        item.branch_name,
                        item.grand_total,
                        item.gpa,
                        item.result,
                        item.source_file,
                        item.exam_type or "Regular",
                        now,
                    ),
                )
                row = conn.execute(
                    """
                    SELECT id FROM semester_results
                    WHERE curriculum = ? AND semester = ? AND exam_session = ? AND pin = ?
                    """,
                    (item.curriculum, item.semester, item.exam_session, item.pin),
                ).fetchone()
                result_id = int(row[0])
                conn.execute(
                    "DELETE FROM semester_subject_marks WHERE result_id = ?",
                    (result_id,),
                )
                conn.executemany(
                    """
                    INSERT INTO semester_subject_marks (
                        result_id, paper_code, external, internal, total,
                        grade_points, credits_earned, grade, sub_result
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            result_id,
                            s.paper_code,
                            s.external,
                            s.internal,
                            s.total,
                            s.grade_points,
                            s.credits_earned,
                            s.grade,
                            s.sub_result,
                        )
                        for s in item.subjects
                    ],
                )
            conn.commit()
        return len(results)

    def list_results(
        self,
        semester: int | None = None,
        exam_session: str | None = None,
    ) -> list[StudentSemesterResult]:
        self.ensure_schema()
        clauses: list[str] = []
        params: list[object] = []
        if semester is not None:
            clauses.append("semester = ?")
            params.append(semester)
        if exam_session:
            clauses.append("exam_session = ?")
            params.append(exam_session)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with closing(self._open()) as conn:
            rows = conn.execute(
                f"""
                SELECT id, curriculum, semester, exam_session, pin, student_name,
                       branch_name, grand_total, gpa, result, source_file, exam_type
                FROM semester_results
                {where}
                ORDER BY semester, pin COLLATE NOCASE
                """,
                params,
            ).fetchall()
            out: list[StudentSemesterResult] = []
            for r in rows:
                rid = int(r[0])
                sub_rows = conn.execute(
                    """
                    SELECT paper_code, external, internal, total,
                           grade_points, credits_earned, grade, sub_result
                    FROM semester_subject_marks
                    WHERE result_id = ?
                    ORDER BY paper_code
                    """,
                    (rid,),
                ).fetchall()
                subjects = tuple(
                    SubjectResult(
                        paper_code=str(sr[0]),
                        external=None if sr[1] is None else float(sr[1]),
                        internal=None if sr[2] is None else float(sr[2]),
                        total=None if sr[3] is None else float(sr[3]),
                        grade_points=None if sr[4] is None else float(sr[4]),
                        credits_earned=None if sr[5] is None else float(sr[5]),
                        grade=str(sr[6]),
                        sub_result=str(sr[7]),
                    )
                    for sr in sub_rows
                )
                out.append(
                    StudentSemesterResult(
                        curriculum=str(r[1]),
                        semester=int(r[2]),
                        exam_session=str(r[3]),
                        pin=str(r[4]),
                        student_name=str(r[5]),
                        branch_name=str(r[6]),
                        grand_total=None if r[7] is None else float(r[7]),
                        gpa=None if r[8] is None else float(r[8]),
                        result=str(r[9]),
                        subjects=subjects,
                        source_file=str(r[10]),
                        exam_type=str(r[11] or "Regular"),
                    )
                )
            return out

    def delete_result(
        self,
        curriculum: str,
        semester: int,
        exam_session: str,
        pin: str,
    ) -> None:
        self.ensure_schema()
        with closing(self._open()) as conn:
            conn.execute(
                """
                DELETE FROM semester_results
                WHERE curriculum = ? AND semester = ? AND exam_session = ? AND pin = ?
                """,
                (curriculum, semester, exam_session, pin),
            )
            conn.commit()
