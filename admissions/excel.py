"""Excel interchange for the register. Validate the whole file before committing."""

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from .register import FIRST, SECOND, OUTCOMES, PERSON, save, parse_date

FIELDS = dict(name="Student name", ticket="Hall ticket", pin="PIN", branch="Branch",
              outcome="Status", admitted="Admission date", stage="List", year="Academic year",
              semester="Semester", rank="Rank", category="Category", college="Other college", notes="Notes")
EXPORT_FIELDS = {**FIELDS, "origin": "Joined via"}
ALIASES = {"name": "name", "candidatename": "name", "nameofthecandidate": "name",
           "hallticketno": "ticket", "htno": "ticket", "hallticketnumber": "ticket",
           "polycethallticket": "ticket", "pinno": "pin", "pinnumber": "pin",
           "branchcode": "branch", "reportingstatus": "outcome", "dateofadmission": "admitted",
           "polycetrank": "rank"}


def normalize(value):
    return "".join(c for c in str(value).casefold() if c.isalnum())


def write(path, rows, stage=None):
    book = Workbook()
    sheet = book.active
    sheet.title = "Admissions"
    columns = FIELDS if stage else EXPORT_FIELDS
    sheet.append(list(columns.values()))
    for cell in sheet[1]:
        cell.font = Font(color="FFFFFF", bold=True)
        cell.fill = PatternFill("solid", fgColor="3152D8")
        sheet.column_dimensions[cell.column_letter].width = 29 if cell.column == 1 else 21
    for col in "BC":
        sheet.column_dimensions[col].number_format = "@"
    for number, row in enumerate(rows, 2):
        for col, key in enumerate(columns, 1):
            cell = sheet.cell(number, col, row.get(key, ""))
            cell.data_type = "s"
    if stage:
        for column, choices in (("G", [stage]), ("E", OUTCOMES[stage])):
            rule = DataValidation(type="list", formula1='"' + ",".join(choices) + '"')
            sheet.add_data_validation(rule)
            rule.add(f"{column}2:{column}5000")
    sheet.freeze_panes = "B2"
    sheet.auto_filter.ref = sheet.dimensions
    book.save(path)
    book.close()


def read(path, stage, year):
    aliases = {normalize(label): key for key, label in FIELDS.items()} | ALIASES
    book = load_workbook(path, data_only=True, read_only=True)
    result = []
    try:
        sheet = book.active
        columns = {}
        for number, cells in enumerate(sheet.rows, 1):
            if not columns:
                keys = [aliases.get(normalize(c.value)) for c in cells]
                if "name" in keys and "branch" in keys:
                    columns = {i: key for i, key in enumerate(keys) if key}
                    if len(columns) != len(set(columns.values())):
                        raise ValueError("Repeated column heading. Use one column per field.")
                continue
            row = {}
            for index, key in columns.items():
                if index >= len(cells) or cells[index].value is None:
                    continue
                cell = cells[index]
                value = cell.value
                if key == "admitted":
                    value = parse_date(value)
                if key in ("ticket", "pin") and isinstance(value, int) and not cell.number_format.strip("0"):
                    value = str(value).zfill(len(cell.number_format))
                row[key] = str(value).strip()
            if not any(row.values()):
                continue
            if row.get("stage") and normalize(row["stage"]) != normalize(stage):
                raise ValueError(f"Row {number} belongs to a different list. Import one list at a time.")
            if not row.get("ticket") and not row.get("pin"):
                raise ValueError(f"Row {number} needs a hall ticket or PIN to prevent duplicate students.")
            row["stage"] = stage
            row["year"] = row.get("year") or year
            status = normalize(row.get("outcome", ""))
            choices = {normalize(v): v for v in OUTCOMES[stage]}
            if not status and stage in (FIRST, SECOND):
                status = "pending"
            if status not in choices:
                raise ValueError(f"Row {number} needs a status from the {stage} template.")
            row["outcome"] = choices[status]
            result.append((number, row))
    finally:
        book.close()
    if not result:
        raise ValueError("No entries found on the active sheet. Check Student name and Branch headings.")
    return result


def import_rows(db, rows, preview=False):
    """Use a reversible transaction for preview. Never overwrite an existing round."""
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")
    db.execute("SAVEPOINT roster")
    created = linked = skipped = 0
    try:
        for number, row in rows:
            ticket, pin = (row.get(k, "").upper() for k in ("ticket", "pin"))
            matches = db.execute("""SELECT * FROM admission_people WHERE pin=?
                OR (ticket=? AND intake LIKE ?)""", (pin, ticket, row["year"][:4] + "-%")).fetchall()
            if len(matches) > 1:
                raise ValueError("The PIN and hall ticket identify different students.")
            student = None
            if matches:
                person = matches[0]
                student = person["student"]
                if normalize(person["name"]) != normalize(row.get("name", "")) or any(
                    person[k] and value and person[k] != value for k, value in (("pin", pin), ("ticket", ticket))
                ):
                    raise ValueError("The name or identifiers conflict with a saved student.")
                existing = db.execute("SELECT * FROM admission_events WHERE student=? AND stage=?",
                                      (student, row["stage"])).fetchall()
                if any(e["branch"] == row.get("branch", "").upper() and
                       e["outcome"] == row["outcome"] and e["year"][:4] == row["year"][:4]
                       for e in existing):
                    skipped += 1
                    continue
                if existing and row["stage"] in (FIRST, SECOND):
                    raise ValueError("Round already recorded. Edit the existing entry to change its outcome.")
                row = {**row, **{k: person[k] for k in PERSON if person[k]}}
                linked += 1
            else:
                created += 1
            save(db, row, student=student)
        if preview:
            db.execute("ROLLBACK TO roster")
    except ValueError as exc:
        db.execute("ROLLBACK TO roster")
        raise ValueError(f"Row {number} — {exc}") from exc
    finally:
        db.execute("RELEASE roster")
    return created, linked, skipped
