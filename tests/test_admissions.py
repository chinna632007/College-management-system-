import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from admissions import excel
from admissions.page import AdmissionsPage, EntryDialog
from admissions.register import (FIRST, SECOND, SLIDE, TRANSFER, DETAINED, SPOT,
                                 database, records, active_rows, save)


@pytest.fixture(autouse=True)
def temporary_db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "register.db"))


def candidate(stage=FIRST, outcome="Pending", **kwargs):
    return dict(dict(stage=stage, outcome=outcome, name="Sample Student", ticket="00087",
                     year="2026-27", branch="EEE"), **kwargs)


@pytest.mark.parametrize("status", ["Reported", "Not reported"])
def test_counselling_history(status):
    with database() as db:
        save(db, candidate(outcome=status))
        student = records(db)[0]["student"]
        event = save(db, candidate(SECOND, "Participating"), student=student)
        assert len(active_rows(records(db))) == int(status == "Reported")
        save(db, candidate(SECOND, "Reported", pin="26010-CM-001", branch="CM",
                           admitted="20-07-2026"), student=student, entry=event)
    with database() as db:
        rows = records(db)
        assert [r["outcome"] for r in rows] == [status, "Reported"]
        assert rows[0]["pin"] == "26010-CM-001"
        assert active_rows(rows) == [rows[1]]
        assert rows[1]["admitted"] == "2026-07-20"


def test_movement_and_readmission():
    with database() as db:
        save(db, candidate(SPOT, "Admitted"))
        student = records(db)[0]["student"]
        for stage, outcome, occupied in [(SLIDE, "Branch changed", True),
                                        (DETAINED, "Detained", False),
                                        (DETAINED, "Readmitted", True),
                                        (TRANSFER, "Transferred out", False),
                                        (TRANSFER, "Transferred in", True)]:
            save(db, candidate(stage, outcome, branch="ME", college="Example College"), student=student)
            assert bool(active_rows(records(db))) == occupied
        assert records(db)[0]["branch"] == "EEE"


def test_duplicate_pin_and_invalid_dates():
    with database() as db:
        save(db, candidate(pin="P001"))
        with pytest.raises(ValueError):
            save(db, candidate(ticket="different", pin="p001"))
        with pytest.raises(ValueError):
            save(db, candidate(outcome="Reported", admitted="31-02-2026"))
        assert len(records(db)) == 1


def test_excel_preview_and_reimport(tmp_path):
    path = tmp_path / "first.xlsx"
    excel.write(path, [candidate(outcome="Not reported")])
    data = excel.read(path, FIRST, "2026-27")
    with database() as db:
        assert excel.import_rows(db, data, preview=True) == (1, 0, 0)
        assert not records(db)
        assert excel.import_rows(db, data) == (1, 0, 0)
        assert excel.import_rows(db, data) == (0, 0, 1)
        assert excel.import_rows(db, [(2, candidate(SECOND, "Reported", pin="P001"))]) == (0, 1, 0)
        assert len(active_rows(records(db))) == 1
        assert records(db)[0]["ticket"] == "00087"


def test_excel_conflict_rolls_back():
    with database() as db:
        with pytest.raises(ValueError, match="Row 3"):
            excel.import_rows(db, [(2, candidate()), (3, candidate(name="Someone Else"))])
        assert not records(db)


def test_register_ui():
    app = QApplication.instance() or QApplication([])
    page = AdmissionsPage()
    assert page.manual.text() == "Manual entry"
    page.refresh()
    dialog = EntryDialog(page, FIRST, "2026-27")
    for key, text in (("name", "Student"), ("branch", "CM"), ("ticket", "001")):
        dialog.fields[key].setText(text)
    dialog.outcome.setCurrentText("Not reported")
    dialog.submit()
    page.refresh(dialog.saved_id)
    assert page.table.rowCount() == 1
    assert page.selected()["outcome"] == "Not reported"
    assert [a[0] for a in page._row_menu_actions(0)] == [
        "Edit entry",
        "Add 2nd counselling",
        "History",
    ]
    page.tabs.setCurrentIndex(1)
    assert page.table.rowCount() == 0
    page.close()


def test_joined_via_and_movement_export(tmp_path):
    from openpyxl import load_workbook
    with database() as db:
        save(db, candidate(outcome="Not reported"))
        student = records(db)[0]["student"]
        save(db, candidate(SECOND, "Reported"), student=student)
        save(db, candidate(SLIDE, "Branch changed", branch="CM"), student=student)
        rows = records(db)
        assert [r["origin"] for r in rows] == ["", SECOND, SECOND]
        path = tmp_path / "enrolled.xlsx"
        excel.write(path, active_rows(rows))
        book = load_workbook(path)
        headers, row = list(book.active.values)
        assert row[headers.index("Joined via")] == SECOND
        assert row[headers.index("List")] == SLIDE
        book.close()


@pytest.mark.parametrize("stage,status", [(FIRST, "Reported"), (SPOT, "Admitted"),
                                          (TRANSFER, "Transferred in"), (SLIDE, "Branch changed")])
def test_first_known_route(stage, status):
    with database() as db:
        save(db, candidate(stage, status, college="Example"))
        assert active_rows(records(db))[0]["origin"] == stage
