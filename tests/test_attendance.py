"""Tests for monthly attendance SQLite storage and 3rd-year shift rotation."""

import os
import tempfile
import unittest

from attendance import AttendanceStore, days_in_month


class TestAttendanceStore(unittest.TestCase):
    def test_days_in_month_handles_leap_year(self):
        self.assertEqual(days_in_month("2024-02"), 29)
        self.assertEqual(days_in_month("2026-02"), 28)
        self.assertEqual(days_in_month("2026-12"), 31)

    def test_store_roundtrip_toggle_clear_and_mark_all(self):
        with tempfile.TemporaryDirectory() as directory:
            prev = os.environ.get("DB_PATH")
            os.environ["DB_PATH"] = os.path.join(directory, "att.db")
            try:
                store = AttendanceStore()
                store.add_student("C23", 4, "1st Shift", "24010-CM-001")
                store.add_student("C23", 4, "1st Shift", "24010-CM-002")
                store.set_status("C23", 4, "1st Shift", "2026-12", "24010-CM-001", 1, "P")
                store.set_status("C23", 4, "1st Shift", "2026-12", "24010-CM-001", 2, "A")
                store.mark_day_all("C23", 4, "1st Shift", "2026-12", ["24010-CM-001", "24010-CM-002"], 3, "P")

                pins, data = store.load_month("C23", 4, "1st Shift", "2026-12")
                self.assertEqual(pins, ["24010-CM-001", "24010-CM-002"])
                self.assertEqual(data["24010-CM-001"], {1: "P", 2: "A", 3: "P"})
                self.assertEqual(data["24010-CM-002"], {3: "P"})

                # Separate shift stays isolated.
                s2_pins, s2_data = store.load_month("C23", 4, "2nd Shift", "2026-12")
                self.assertEqual(s2_pins, [])
                self.assertEqual(s2_data, {})

                # Clearing a day deletes that cell record.
                store.set_status("C23", 4, "1st Shift", "2026-12", "24010-CM-001", 2, None)
                _, after = store.load_month("C23", 4, "1st Shift", "2026-12")
                self.assertEqual(after["24010-CM-001"], {1: "P", 3: "P"})

                store.remove_student("C23", 4, "1st Shift", "2026-12", "24010-CM-002")
                pins_after, _ = store.load_month("C23", 4, "1st Shift", "2026-12")
                self.assertEqual(pins_after, ["24010-CM-001"])
            finally:
                if prev is None:
                    os.environ.pop("DB_PATH", None)
                else:
                    os.environ["DB_PATH"] = prev

    def test_parse_csv_and_xlsx_attendance_files(self):
        import zipfile
        from attendance import parse_attendance_file

        with tempfile.TemporaryDirectory() as directory:
            csv_path = os.path.join(directory, "att.csv")
            with open(csv_path, "w", encoding="utf-8") as handle:
                handle.write("PIN,1,2,3\n24010-CM-001,P,A,Present\n24010-CM-002,1,0,\n")
            parsed_csv = parse_attendance_file(csv_path)
            self.assertEqual(
                parsed_csv,
                [
                    ("24010-CM-001", {1: "P", 2: "A", 3: "P"}),
                    ("24010-CM-002", {1: "P", 2: "A"}),
                ],
            )

            # Minimal valid .xlsx archive with inline strings.
            xlsx_path = os.path.join(directory, "att.xlsx")
            sheet_xml = (
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                "<sheetData>"
                '<row r="1">'
                '<c r="A1" t="inlineStr"><is><t>PIN</t></is></c>'
                '<c r="B1"><v>1</v></c>'
                '<c r="C1"><v>2</v></c>'
                "</row>"
                '<row r="2">'
                '<c r="A2" t="inlineStr"><is><t>26010CS001</t></is></c>'
                '<c r="B2" t="inlineStr"><is><t>P</t></is></c>'
                '<c r="C2" t="inlineStr"><is><t>A</t></is></c>'
                "</row>"
                "</sheetData></worksheet>"
            )
            with zipfile.ZipFile(xlsx_path, "w") as zf:
                zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
            parsed_xlsx = parse_attendance_file(xlsx_path)
            self.assertEqual(parsed_xlsx, [("26010CS001", {1: "P", 2: "A"})])

    def test_monthly_summary_store_and_csv_import(self):
        from attendance import MonthlyAttendance, parse_monthly_attendance_file

        with tempfile.TemporaryDirectory() as directory:
            prev = os.environ.get("DB_PATH")
            os.environ["DB_PATH"] = os.path.join(directory, "att-monthly.db")
            try:
                csv_path = os.path.join(directory, "monthly.csv")
                with open(csv_path, "w", encoding="utf-8") as handle:
                    handle.write(
                        "PIN,Student Name,Present,Absent,Working Days\n"
                        "24010-CM-001,APPANA NAGA CHAITANYA,22,2,24\n"
                        "24010-CM-002,STUDENT TWO,15,9,24\n"
                    )
                parsed = parse_monthly_attendance_file(csv_path)
                self.assertEqual(len(parsed), 2)
                self.assertEqual(parsed[0].percentage, round(22 / 24 * 100, 2))
                self.assertEqual(parsed[1].percentage, 62.5)

                store = AttendanceStore()
                store.import_monthly("C23", 4, "1st Shift", "2026-12", parsed)
                loaded = store.load_monthly("C23", 4, "1st Shift", "2026-12")
                self.assertEqual(len(loaded), 2)
                self.assertEqual(loaded[0].student_name, "APPANA NAGA CHAITANYA")
                self.assertEqual(loaded[0].present_days, 22.0)

                store.remove_monthly("C23", 4, "1st Shift", "2026-12", "24010-CM-002")
                self.assertEqual(len(store.load_monthly("C23", 4, "1st Shift", "2026-12")), 1)
            finally:
                if prev is None:
                    os.environ.pop("DB_PATH", None)
                else:
                    os.environ["DB_PATH"] = prev


if __name__ == "__main__":
    unittest.main()
