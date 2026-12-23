# College Management System (CMS)

Desktop college-management workspace built with **Python, PySide6, and SQLite**.

## Modules

- **Timetable (`timetable/`):** Manage faculty in SQLite, bulk-assign C-23 subjects per faculty (faculty-first checkbox workflow), and auto-generate conflict-free 50-minute weekly timetables separately for **1st Shift** and **2nd Shift** (`Mon–Sat`, `09:30–12:50`, `Lunch 12:50–14:00`, `14:00–16:30`). Labs run in 3 consecutive periods, complete semesters (`39/39` subject periods) automatically get 3 randomized non-overlapping `Activities` periods, and consecutive identical sessions merge visually like Excel cells. The desktop workspace keeps **Faculty Directory**, **Subject Assignments**, and **Weekly Timetable** as prominent, always-visible tabs.
- **Exam Paper Generator (`question_paper/`):** 3-stage generator driven directly by `cms.db` (`Curriculum` → `Semester` → `Subject` → `Exam` → `Difficulty`). Automatically loads the official exam syllabus, auto-selects programming language from the subject, fixes duration at `1h 45 min` (`40 marks`), and exports to plain text or print-ready A4 PDF.
- **CO Marks Entry (`co_marks/`):** List-first view of recorded mid papers with dynamic Mid 1–3 exams per subject, shared mid-level CO format across shifts, syllabus-scoped CO dropdowns, mandatory CO-format guard, per-question marks entry by PIN, syllabus-based 5-mark assignments (`A1..AN`), common `EC1`/`EC2`, inline editing, and CSV export.
- **Semester Marks (`semester_marks/`):** Imports official SBTET AP results PDFs (**single PDF** or **entire folder**), auto-extracts PIN (`24010-CM-001` and C-26 `26010CS001` formats), student name, per-subject marks, GPA, and result. Automatically detects **Supplementary** sheets from `SUB.Result = N` (previously passed subjects), handles blank GPA / `PROMOTED` status, filters by **Curriculum / Semester / Type (Regular / Supplementary)**, counts unique students, shows full subject-wise marks on double-click, and exports CSV.
- **Attendance (`attendance/`):** Maintains monthly student attendance records, imports spreadsheets, calculates attendance percentages, and exports CSV.
- **Admissions (`admissions/`):** Editable counselling and movement lists with Excel import and export, student history, and seat tracking.

## Project structure

```text
CMS/
├── main.py                 # Application entry point
├── qt_app.py               # PySide6 desktop UI shell and pages
├── db.py                   # SQLite connection and master schema setup
├── cms.db                  # Local SQLite database (created/migrated automatically)
├── database_tables.txt     # Documentation of all 26 SQLite tables
├── timetable/              # Auto-timetable generator & legacy scheduler modules
│   ├── auto_timetable.py
│   ├── models.py
│   ├── scheduler.py
│   ├── service.py
│   ├── storage.py
│   └── validator.py
├── question_paper/         # Question bank, syllabus catalog & paper generator
├── co_marks/               # Course Outcome marks store & helpers
├── semester_marks/         # SBTET AP PDF parser & semester results store
└── tests/                  # Pytest / unittest test suite
```

## Setup and run

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python main.py
```

No database server is required. `cms.db` lives next to the app (or next to `CMS.exe`). To override its location, copy `.env.example` to `.env` and set `DB_PATH`.

## Admissions

Open Admissions and select 1st counselling. Choose **Manual entry** and select **Admission type**, or download the Excel template. **Joined via** shows the earliest confirmed route recorded up to that row. **Step** identifies the individual event. A first-round no-show followed by second-round reporting counts as joining through the second round. For a slide without earlier records, enter Sliding as the first known route. Select a row and click **Edit entry** to record reporting, an admission date or a PIN. A PIN may be issued later. Editing identity details updates the student across all lists.

For an existing applicant, select **Add 2nd counselling** whether or not they reported in round one. Use **Participating** while awaiting an outcome. Pending participation keeps an existing seat. Record **Retained seat** for the same branch, **Reported** for a confirmed new seat, or **Moved out** for a student leaving the college. A final **Not reported** or **Cancelled** outcome releases the seat in this register. These are operator decisions, not automatic POLYCET allotments.

Use **Add step** on the latest entry for sliding, transfer, detention or readmission. Enter steps in chronological order. Sliding takes the destination branch. Transfer requires the other college. **History** shows each step. **Enrolled** counts one active seat per student. Reporting totals count records across rounds for the selected year and branch.

Use one list per Excel import and the active worksheet of an .xlsx file. Keep hall tickets and PINs as text. Supply at least one identifier. A missing counselling status defaults to Pending. Matching uses a PIN or the hall ticket and original intake year. Use the PIN for later batches. Check the preview before saving. To correct an existing entry, edit it in the app. Export saves the filtered view.

## Tests

```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
```

## Build Windows executable

```powershell
.venv\Scripts\python -m PyInstaller --noconfirm --clean --onefile --windowed --name CMS --distpath dist --workpath build --specpath build --add-data "..\question_paper\question_bank_seed.json;question_paper" --add-data "..\question_paper\dcme_subject_topics.json;question_paper" main.py
```

Output: `dist\CMS.exe`.
