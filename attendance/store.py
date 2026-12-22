"""SQLite persistence for monthly student attendance summaries and Excel/CSV import."""

from __future__ import annotations

import calendar
from collections.abc import Callable
from contextlib import closing
import csv
from dataclasses import dataclass
from pathlib import Path
import re
import sqlite3
import xml.etree.ElementTree as ET
import zipfile

from db import get_connection

VALID_STATUSES: tuple[str, ...] = ("P", "A")


@dataclass(frozen=True)
class MonthlyAttendance:
    pin: str
    student_name: str
    working_days: float
    present_days: float
    absent_days: float

    @property
    def percentage(self) -> float | None:
        if self.working_days <= 0:
            return None
        return round((self.present_days / self.working_days) * 100.0, 2)


def days_in_month(year_month: str) -> int:
    """Return number of calendar days for a 'YYYY-MM' string."""
    year_s, month_s = year_month.strip().split("-", 1)
    return calendar.monthrange(int(year_s), int(month_s))[1]


def _normalize_status(raw: str) -> str | None:
    token = raw.strip().upper()
    if token in {"P", "PRESENT", "1"}:
        return "P"
    if token in {"A", "ABSENT", "0"}:
        return "A"
    return None


def _to_float(raw: str, default: float = 0.0) -> float:
    text = raw.strip()
    if not text:
        return default
    try:
        return max(0.0, float(text))
    except ValueError:
        return default


def _col_letters_to_index(cell_ref: str) -> int:
    letters = "".join(ch for ch in cell_ref if ch.isalpha()).upper()
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def _read_xlsx_rows(path: Path) -> list[list[str]]:
    """Read the first worksheet of an .xlsx file using stdlib zipfile + XML."""
    ns = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(path, "r") as zf:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            s_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in s_root.findall("s:si", ns):
                shared.append("".join((t.text or "") for t in si.findall(".//s:t", ns)))
        sheet_names = sorted(
            n for n in zf.namelist() if re.match(r"^xl/worksheets/sheet\d+\.xml$", n)
        )
        if not sheet_names:
            raise ValueError("No worksheet found inside this Excel file.")
        root = ET.fromstring(zf.read(sheet_names[0]))
        rows: list[list[str]] = []
        for row_el in root.findall(".//s:sheetData/s:row", ns):
            cells: dict[int, str] = {}
            for c_el in row_el.findall("s:c", ns):
                ref = c_el.attrib.get("r", "")
                col_idx = _col_letters_to_index(ref) if ref else len(cells)
                c_type = c_el.attrib.get("t", "")
                val = ""
                if c_type == "s":
                    v_el = c_el.find("s:v", ns)
                    if v_el is not None and v_el.text is not None:
                        s_idx = int(v_el.text)
                        val = shared[s_idx] if 0 <= s_idx < len(shared) else ""
                elif c_type == "inlineStr":
                    val = "".join((t.text or "") for t in c_el.findall(".//s:t", ns))
                else:
                    v_el = c_el.find("s:v", ns)
                    val = v_el.text if (v_el is not None and v_el.text is not None) else ""
                cells[col_idx] = val.strip()
            if cells:
                width = max(cells) + 1
                rows.append([cells.get(i, "") for i in range(width)])
        return rows


def _read_spreadsheet_rows(file_path: str | Path) -> list[list[str]]:
    path = Path(file_path)
    if path.suffix.lower() == ".xlsx":
        return _read_xlsx_rows(path)
    if path.suffix.lower() == ".csv":
        with open(path, "r", encoding="utf-8-sig", newline="") as handle:
            return [[cell.strip() for cell in r] for r in csv.reader(handle)]
    raise ValueError("Unsupported file type. Select an .xlsx or .csv file.")


def parse_attendance_file(file_path: str | Path) -> list[tuple[str, dict[int, str]]]:
    """Parse daily P/A attendance from an .xlsx or .csv sheet (PIN + day columns 1..31)."""
    rows = _read_spreadsheet_rows(file_path)
    if not rows:
        return []

    header_idx = 0
    pin_col = 0
    day_cols: dict[int, int] = {}
    for r_i, row in enumerate(rows[:10]):
        found_pin = None
        found_days: dict[int, int] = {}
        for c_i, cell in enumerate(row):
            low = cell.strip().lower()
            if found_pin is None and "pin" in low:
                found_pin = c_i
                continue
            m = re.match(r"^(?:day\s*)?0?([1-9]|[12]\d|3[01])$", low)
            if m:
                found_days[c_i] = int(m.group(1))
        if found_days:
            header_idx = r_i
            pin_col = found_pin if found_pin is not None else 0
            day_cols = found_days
            break

    if not day_cols:
        raise ValueError("Could not find day columns (1–31) in the uploaded sheet.")

    parsed: list[tuple[str, dict[int, str]]] = []
    for row in rows[header_idx + 1 :]:
        if pin_col >= len(row):
            continue
        pin = row[pin_col].strip().upper()
        if not pin:
            continue
        day_map: dict[int, str] = {}
        for c_i, day_num in day_cols.items():
            if c_i < len(row):
                status = _normalize_status(row[c_i])
                if status is not None:
                    day_map[day_num] = status
        parsed.append((pin, day_map))
    return parsed


def parse_monthly_attendance_file(file_path: str | Path) -> list[MonthlyAttendance]:
    """Parse monthly attendance summaries from an .xlsx or .csv file.

    Accepts either:
    - Summary format: PIN, Name (optional), Present, Absent, Working days (optional)
    - Daily format: PIN, Name (optional), day columns 1..31 with P/A values (auto-totaled)
    """
    rows = _read_spreadsheet_rows(file_path)
    if not rows:
        return []

    # 1. Try summary columns first.
    for r_i, row in enumerate(rows[:10]):
        pin_col = name_col = present_col = absent_col = work_col = None
        for c_i, cell in enumerate(row):
            low = cell.strip().lower()
            if pin_col is None and "pin" in low:
                pin_col = c_i
            elif name_col is None and "name" in low:
                name_col = c_i
            elif present_col is None and ("present" in low or "attended" in low):
                present_col = c_i
            elif absent_col is None and "absent" in low:
                absent_col = c_i
            elif work_col is None and ("working" in low or "total" in low):
                work_col = c_i
        if pin_col is not None and (present_col is not None or absent_col is not None):
            results: list[MonthlyAttendance] = []
            for data_row in rows[r_i + 1 :]:
                if pin_col >= len(data_row):
                    continue
                pin = data_row[pin_col].strip().upper()
                if not pin:
                    continue
                name = data_row[name_col].strip() if name_col is not None and name_col < len(data_row) else ""
                p_val = _to_float(data_row[present_col]) if present_col is not None and present_col < len(data_row) else 0.0
                a_val = _to_float(data_row[absent_col]) if absent_col is not None and absent_col < len(data_row) else 0.0
                w_val = (
                    _to_float(data_row[work_col])
                    if work_col is not None and work_col < len(data_row)
                    else (p_val + a_val)
                )
                if w_val <= 0 and (p_val + a_val) > 0:
                    w_val = p_val + a_val
                if absent_col is None and w_val >= p_val:
                    a_val = w_val - p_val
                results.append(
                    MonthlyAttendance(
                        pin=pin,
                        student_name=name,
                        working_days=w_val,
                        present_days=p_val,
                        absent_days=a_val,
                    )
                )
            return results

    # 2. Fallback: aggregate daily P/A columns (1..31) into monthly totals.
    name_col_daily: int | None = None
    header_idx = 0
    pin_col = 0
    day_cols: dict[int, int] = {}
    for r_i, row in enumerate(rows[:10]):
        f_pin = f_name = None
        f_days: dict[int, int] = {}
        for c_i, cell in enumerate(row):
            low = cell.strip().lower()
            if f_pin is None and "pin" in low:
                f_pin = c_i
            elif f_name is None and "name" in low:
                f_name = c_i
            else:
                m = re.match(r"^(?:day\s*)?0?([1-9]|[12]\d|3[01])$", low)
                if m:
                    f_days[c_i] = int(m.group(1))
        if f_days:
            header_idx = r_i
            pin_col = f_pin if f_pin is not None else 0
            name_col_daily = f_name
            day_cols = f_days
            break

    if not day_cols:
        raise ValueError(
            "Could not find summary columns (PIN, Present, Absent, Working days) or day columns (1–31)."
        )

    out: list[MonthlyAttendance] = []
    for data_row in rows[header_idx + 1 :]:
        if pin_col >= len(data_row):
            continue
        pin = data_row[pin_col].strip().upper()
        if not pin:
            continue
        name = data_row[name_col_daily].strip() if name_col_daily is not None and name_col_daily < len(data_row) else ""
        p_cnt = 0.0
        a_cnt = 0.0
        for c_i in day_cols:
            if c_i < len(data_row):
                st = _normalize_status(data_row[c_i])
                if st == "P":
                    p_cnt += 1.0
                elif st == "A":
                    a_cnt += 1.0
        out.append(
            MonthlyAttendance(
                pin=pin,
                student_name=name,
                working_days=p_cnt + a_cnt,
                present_days=p_cnt,
                absent_days=a_cnt,
            )
        )
    return out


class AttendanceStore:
    """SQLite persistence for monthly attendance summaries."""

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
                CREATE TABLE IF NOT EXISTS attendance_monthly (
                    curriculum TEXT NOT NULL,
                    semester INTEGER NOT NULL,
                    shift TEXT NOT NULL,
                    year_month TEXT NOT NULL,
                    pin TEXT NOT NULL,
                    student_name TEXT NOT NULL DEFAULT '',
                    working_days REAL NOT NULL DEFAULT 0,
                    present_days REAL NOT NULL DEFAULT 0,
                    absent_days REAL NOT NULL DEFAULT 0,
                    PRIMARY KEY (curriculum, semester, shift, year_month, pin)
                );

                CREATE TABLE IF NOT EXISTS attendance_roster (
                    curriculum TEXT NOT NULL,
                    semester INTEGER NOT NULL,
                    shift TEXT NOT NULL,
                    pin TEXT NOT NULL,
                    PRIMARY KEY (curriculum, semester, shift, pin)
                );

                CREATE TABLE IF NOT EXISTS attendance_records (
                    curriculum TEXT NOT NULL,
                    semester INTEGER NOT NULL,
                    shift TEXT NOT NULL,
                    year_month TEXT NOT NULL,
                    pin TEXT NOT NULL,
                    day INTEGER NOT NULL CHECK (day BETWEEN 1 AND 31),
                    status TEXT NOT NULL CHECK (status IN ('P', 'A')),
                    PRIMARY KEY (curriculum, semester, shift, year_month, pin, day)
                );
                """
            )
            conn.commit()

    def lookup_student_name(self, pin: str) -> str:
        clean_pin = pin.strip().upper()
        with closing(self._open()) as conn:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "semester_results" in tables:
                row = conn.execute(
                    "SELECT student_name FROM semester_results WHERE UPPER(pin) = ? AND student_name != '' LIMIT 1",
                    (clean_pin,),
                ).fetchone()
                if row and row[0]:
                    return str(row[0])
        return ""

    def load_monthly(
        self,
        curriculum: str,
        semester: int,
        shift: str,
        year_month: str,
    ) -> list[MonthlyAttendance]:
        self.ensure_schema()
        with closing(self._open()) as conn:
            rows = conn.execute(
                """
                SELECT pin, student_name, working_days, present_days, absent_days
                FROM attendance_monthly
                WHERE curriculum = ? AND semester = ? AND shift = ? AND year_month = ?
                ORDER BY pin COLLATE NOCASE
                """,
                (curriculum, semester, shift, year_month),
            ).fetchall()
        return [
            MonthlyAttendance(
                pin=str(r[0]),
                student_name=str(r[1] or ""),
                working_days=float(r[2] or 0.0),
                present_days=float(r[3] or 0.0),
                absent_days=float(r[4] or 0.0),
            )
            for r in rows
        ]

    def upsert_monthly(
        self,
        curriculum: str,
        semester: int,
        shift: str,
        year_month: str,
        record: MonthlyAttendance,
    ) -> None:
        clean_pin = record.pin.strip().upper()
        if not clean_pin:
            raise ValueError("PIN number is required.")
        name = record.student_name.strip() or self.lookup_student_name(clean_pin)
        self.ensure_schema()
        with closing(self._open()) as conn:
            conn.execute(
                """
                INSERT INTO attendance_monthly (
                    curriculum, semester, shift, year_month, pin,
                    student_name, working_days, present_days, absent_days
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(curriculum, semester, shift, year_month, pin) DO UPDATE SET
                    student_name = excluded.student_name,
                    working_days = excluded.working_days,
                    present_days = excluded.present_days,
                    absent_days = excluded.absent_days
                """,
                (
                    curriculum,
                    semester,
                    shift,
                    year_month,
                    clean_pin,
                    name,
                    max(0.0, float(record.working_days)),
                    max(0.0, float(record.present_days)),
                    max(0.0, float(record.absent_days)),
                ),
            )
            conn.commit()

    def import_monthly(
        self,
        curriculum: str,
        semester: int,
        shift: str,
        year_month: str,
        records: list[MonthlyAttendance],
    ) -> int:
        for rec in records:
            self.upsert_monthly(curriculum, semester, shift, year_month, rec)
        return len(records)

    def remove_monthly(
        self,
        curriculum: str,
        semester: int,
        shift: str,
        year_month: str,
        pin: str,
    ) -> None:
        self.ensure_schema()
        with closing(self._open()) as conn:
            conn.execute(
                """
                DELETE FROM attendance_monthly
                WHERE curriculum = ? AND semester = ? AND shift = ?
                  AND year_month = ? AND pin = ?
                """,
                (curriculum, semester, shift, year_month, pin),
            )
            conn.commit()

    def known_students(self, curriculum: str) -> list[tuple[str, str]]:
        """Collect unique (pin, name) pairs from semester_results or co_student_marks."""
        self.ensure_schema()
        found: dict[str, str] = {}
        with closing(self._open()) as conn:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "semester_results" in tables:
                for pin, name in conn.execute(
                    "SELECT DISTINCT pin, student_name FROM semester_results WHERE curriculum = ?",
                    (curriculum,),
                ):
                    found[str(pin).upper()] = str(name or "")
            if "co_student_marks" in tables:
                for (pin,) in conn.execute("SELECT DISTINCT pin FROM co_student_marks"):
                    found.setdefault(str(pin).upper(), "")
        return sorted(found.items(), key=lambda x: x[0].casefold())

    # Legacy daily helpers retained so existing tests/data stay safe.
    def add_student(self, curriculum: str, semester: int, shift: str, pin: str) -> None:
        self.upsert_monthly(
            curriculum,
            semester,
            shift,
            "legacy",
            MonthlyAttendance(pin=pin, student_name="", working_days=0, present_days=0, absent_days=0),
        )
        self.ensure_schema()
        with closing(self._open()) as conn:
            conn.execute(
                "INSERT OR IGNORE INTO attendance_roster (curriculum, semester, shift, pin) VALUES (?, ?, ?, ?)",
                (curriculum, semester, shift, pin.strip().upper()),
            )
            conn.commit()

    def remove_student(self, curriculum: str, semester: int, shift: str, year_month: str, pin: str) -> None:
        self.remove_monthly(curriculum, semester, shift, year_month, pin)
        self.ensure_schema()
        with closing(self._open()) as conn:
            conn.execute(
                "DELETE FROM attendance_roster WHERE curriculum = ? AND semester = ? AND shift = ? AND pin = ?",
                (curriculum, semester, shift, pin),
            )
            conn.execute(
                """
                DELETE FROM attendance_records
                WHERE curriculum = ? AND semester = ? AND shift = ? AND year_month = ? AND pin = ?
                """,
                (curriculum, semester, shift, year_month, pin),
            )
            conn.commit()

    def load_month(
        self,
        curriculum: str,
        semester: int,
        shift: str,
        year_month: str,
    ) -> tuple[list[str], dict[str, dict[int, str]]]:
        self.ensure_schema()
        with closing(self._open()) as conn:
            roster_rows = conn.execute(
                "SELECT pin FROM attendance_roster WHERE curriculum = ? AND semester = ? AND shift = ?",
                (curriculum, semester, shift),
            ).fetchall()
            rec_rows = conn.execute(
                "SELECT pin, day, status FROM attendance_records WHERE curriculum = ? AND semester = ? AND shift = ? AND year_month = ?",
                (curriculum, semester, shift, year_month),
            ).fetchall()
        pins = {str(r[0]) for r in roster_rows}
        data: dict[str, dict[int, str]] = {}
        for pin, day, status in rec_rows:
            p_str = str(pin)
            pins.add(p_str)
            data.setdefault(p_str, {})[int(day)] = str(status)
        return sorted(pins, key=str.casefold), data

    def set_status(
        self,
        curriculum: str,
        semester: int,
        shift: str,
        year_month: str,
        pin: str,
        day: int,
        status: str | None,
    ) -> None:
        self.ensure_schema()
        with closing(self._open()) as conn:
            if not status:
                conn.execute(
                    """
                    DELETE FROM attendance_records
                    WHERE curriculum = ? AND semester = ? AND shift = ?
                      AND year_month = ? AND pin = ? AND day = ?
                    """,
                    (curriculum, semester, shift, year_month, pin, day),
                )
            else:
                clean = status.strip().upper()
                if clean not in VALID_STATUSES:
                    raise ValueError(f"Status must be one of {VALID_STATUSES}.")
                conn.execute(
                    "INSERT OR IGNORE INTO attendance_roster (curriculum, semester, shift, pin) VALUES (?, ?, ?, ?)",
                    (curriculum, semester, shift, pin),
                )
                conn.execute(
                    """
                    INSERT INTO attendance_records (
                        curriculum, semester, shift, year_month, pin, day, status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(curriculum, semester, shift, year_month, pin, day)
                    DO UPDATE SET status = excluded.status
                    """,
                    (curriculum, semester, shift, year_month, pin, day, clean),
                )
            conn.commit()

    def mark_day_all(
        self,
        curriculum: str,
        semester: int,
        shift: str,
        year_month: str,
        pins: list[str],
        day: int,
        status: str,
    ) -> None:
        clean = status.strip().upper()
        if clean not in VALID_STATUSES:
            raise ValueError(f"Status must be one of {VALID_STATUSES}.")
        self.ensure_schema()
        with closing(self._open()) as conn:
            conn.executemany(
                """
                INSERT INTO attendance_records (
                    curriculum, semester, shift, year_month, pin, day, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(curriculum, semester, shift, year_month, pin, day)
                DO UPDATE SET status = excluded.status
                """,
                [(curriculum, semester, shift, year_month, p, day, clean) for p in pins],
            )
            conn.commit()
