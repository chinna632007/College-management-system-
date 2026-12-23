"""College admission register. Events are recorded in the order they occur."""
from contextlib import closing, contextmanager
from datetime import date, datetime
import sqlite3

from db import get_connection

FIRST = "1st counselling"
SECOND = "2nd counselling"
SPOT = "Spot admission"
SLIDE = "Sliding"
TRANSFER = "Transfer"
DETAINED = "Detention"
OUTCOMES = {
    FIRST: ("Pending", "Reported", "Not reported", "Cancelled"),
    SECOND: ("Participating", "Pending", "Reported", "Not reported", "Retained seat", "Moved out", "Cancelled"),
    SPOT: ("Admitted", "Cancelled"),
    SLIDE: ("Branch changed",),
    TRANSFER: ("Transferred in", "Transferred out"),
    DETAINED: ("Detained", "Readmitted"),
}
HOLD = {"Participating", "Pending", "Retained seat"}
OCCUPIED = {"Reported", "Admitted", "Branch changed", "Transferred in", "Readmitted"}
PERSON = ("name", "ticket", "pin", "rank", "category")
EVENT = ("stage", "outcome", "branch", "year", "semester", "admitted", "college", "notes")
SCHEMA = """
CREATE TABLE IF NOT EXISTS admission_people (
    student INTEGER PRIMARY KEY, name TEXT NOT NULL, ticket TEXT, pin TEXT,
    rank TEXT, category TEXT, intake TEXT NOT NULL,
    UNIQUE(intake, ticket), UNIQUE(pin)
);
CREATE TABLE IF NOT EXISTS admission_events (
    id INTEGER PRIMARY KEY, student INTEGER NOT NULL REFERENCES admission_people(student),
    stage TEXT NOT NULL, outcome TEXT NOT NULL, branch TEXT NOT NULL,
    year TEXT NOT NULL, semester TEXT, admitted TEXT, college TEXT, notes TEXT,
    recorded TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS admission_history ON admission_events(student,id);
"""
QUERY = """SELECT * FROM admission_events JOIN admission_people USING(student) ORDER BY id"""


@contextmanager
def database():
    with closing(get_connection()) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript(SCHEMA)
        with db:
            yield db


def records(db):
    rows = []
    origins = {}
    for record in db.execute(QUERY):
        row = {k: v if v is not None else "" for k, v in dict(record).items()}
        # An allotment alone does not establish how a student joined.
        if row["outcome"] in OCCUPIED and row["stage"] != DETAINED:
            origins.setdefault(row["student"], row["stage"])
        row["origin"] = origins.get(row["student"], "")
        rows.append(row)
    return rows


def active_rows(rows):
    seats = {}
    for row in rows:
        student = row["student"]
        if row["outcome"] in OCCUPIED:
            seats[student] = row
        elif row["outcome"] not in HOLD:
            seats.pop(student, None)
    return list(seats.values())


def validate_history(rows):
    seat = None
    rounds = set()
    for index, row in enumerate(rows):
        stage, status = row["stage"], row["outcome"]
        if stage in (FIRST, SECOND, SPOT):
            if stage in rounds or (stage == FIRST and SECOND in rounds):
                raise ValueError("Edit the existing round. First counselling must precede second counselling.")
            rounds.add(stage)
        if status == "Retained seat" and (not seat or row["branch"] != seat["branch"]):
            raise ValueError("Retaining a seat requires a reported seat in the same branch.")
        # A college may start its register with an already completed slide.
        if stage == SLIDE and index > 0:
            if not seat or row["branch"] == seat["branch"]:
                raise ValueError("Select an enrolled student and enter a different destination branch.")
        if status in ("Transferred out", "Detained") and seat and seat["branch"] != row["branch"]:
            raise ValueError("The branch must match the current seat.")
        if status in OCCUPIED:
            seat = row
        elif status not in HOLD:
            seat = None


def parse_date(value):
    if isinstance(value, date):
        return value.strftime("%Y-%m-%d")
    if not value:
        return ""
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(str(value), fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError("Use a valid date such as 15-07-2026.")


def save(db, data, *, student=None, entry=None):
    """Save one event, validating the complete history before committing edits."""
    row = {k: " ".join(str(data.get(k) or "").split()) for k in PERSON + EVENT}
    for key in ("ticket", "pin", "branch"):
        row[key] = row[key].upper()
    if not row["name"] or not row["branch"]:
        raise ValueError("Enter a student name and branch.")
    if row["outcome"] not in OUTCOMES.get(row["stage"], ()):
        raise ValueError("Choose a valid outcome for this list.")
    year = row["year"].replace("–", "-").split("-")
    if not (year[0].isascii() and year[0].isdigit() and len(year[0]) == 4):
        raise ValueError("Enter the academic year, for example 2026-27.")
    end = str(int(year[0]) + 1)
    if len(year) > 1 and (len(year) != 2 or year[1] not in (end, end[-2:])):
        raise ValueError("The academic year must cover consecutive years.")
    row["year"] = year[0] + "-" + end[-2:]
    if row["rank"] and (not row["rank"].isdecimal() or int(row["rank"]) < 1):
        raise ValueError("POLYCET rank must be a positive whole number.")
    if row["semester"] and row["semester"] not in list("12345678"):
        raise ValueError("Use a semester from 1 to 8.")
    row["admitted"] = parse_date(data.get("admitted"))
    if row["stage"] == TRANSFER and not row["college"]:
        raise ValueError("Enter the other college for this transfer.")
    if row["outcome"] in ("Pending", "Participating", "Not reported") and row["admitted"]:
        raise ValueError("Leave admission date blank until the student reports.")
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")
    history = [dict(item) for item in db.execute(
        "SELECT * FROM admission_events WHERE student=? ORDER BY id", (student,))]
    if entry is not None:
        old = next((r for r in history if r["id"] == entry), None)
        if old is None or old["stage"] != row["stage"]:
            raise ValueError("Select the original entry to edit.")
        old.update(row)
    else:
        if student is not None and not history:
            raise ValueError("Select an existing student.")
        history.append(row)
    validate_history(history)
    row["intake"] = history[0]["year"]
    person = [row[k] or None for k in PERSON] + [row["intake"]]
    try:
        if student is None:
            student = db.execute("""INSERT INTO admission_people(name,ticket,pin,rank,category,intake)
                                    VALUES(?,?,?,?,?,?)""", person).lastrowid
        else:
            db.execute("""UPDATE admission_people SET name=?,ticket=?,pin=?,rank=?,category=?,intake=?
                          WHERE student=?""", person + [student])
    except sqlite3.IntegrityError as exc:
        raise ValueError("This PIN or intake-year hall ticket already exists. Select the student and add a step.") from exc
    values = [row[k] for k in EVENT]
    if entry is None:
        entry = db.execute("""INSERT INTO admission_events
            (stage,outcome,branch,year,semester,admitted,college,notes,student)
            VALUES(?,?,?,?,?,?,?,?,?)""", values + [student]).lastrowid
    else:
        db.execute("""UPDATE admission_events SET stage=?,outcome=?,branch=?,year=?,semester=?,
                      admitted=?,college=?,notes=? WHERE id=?""", values + [entry])
    return entry
