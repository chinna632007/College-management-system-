# College Management System (CMS)

Desktop college-management workspace built with **Python, PySide6, and SQLite**.

## Modules

- **Timetable (`timetable/`):** Manage faculty in SQLite, bulk-assign C-23 subjects per faculty (faculty-first checkbox workflow), and auto-generate conflict-free 50-minute weekly timetables separately for **1st Shift** and **2nd Shift** (`Mon–Sat`, `09:30–12:50`, `Lunch 12:50–14:00`, `14:00–16:30`). Labs run in 3 consecutive periods, complete semesters (`39/39` subject periods) automatically get 3 randomized non-overlapping `Activities` periods, and consecutive identical sessions merge visually like Excel cells. The desktop workspace keeps **Faculty Directory**, **Subject Assignments**, and **Weekly Timetable** as prominent, always-visible tabs.
- **Exam Paper Generator (`question_paper/`):** 3-stage generator driven directly by `cms.db` (`Curriculum` → `Semester` → `Subject` → `Exam` → `Difficulty`). Automatically loads the official exam syllabus, auto-selects programming language from the subject, fixes duration at `1h 45 min` (`40 marks`), and exports to plain text or print-ready A4 PDF.
- **CO Marks Entry (`co_marks/`):** List-first view of recorded mid papers with dynamic Mid 1–3 exams per subject, shared mid-level CO format across shifts, syllabus-scoped CO dropdowns, mandatory CO-format guard, per-question marks entry by PIN, syllabus-based 5-mark assignments (`A1..AN`), common `EC1`/`EC2`, inline editing, and CSV export.
- **Semester Marks (`semester_marks/`):** Imports official SBTET AP results PDFs (**single PDF** or **entire folder**), auto-extracts PIN (`24010-CM-001` and C-26 `26010CS001` formats), student name, per-subject marks, GPA, and result. Automatically detects **Supplementary** sheets from `SUB.Result = N` (previously passed subjects), handles blank GPA / `PROMOTED` status, filters by **Curriculum / Semester / Type (Regular / Supplementary)**, counts unique students, shows full subject-wise marks on double-click, and exports CSV.
- **Attendance:** Maintains monthly student attendance records, imports spreadsheets, calculates attendance percentages, and exports CSV.
- **Reports & Insights:** Shows database-backed counts for unique students with records, faculty, subject assignments, timetable periods, exam configurations, CO marks, semester result rows, and attendance records. The student figure is a distinct-PIN count across available records, not a verified admissions total.
- **Planned module:** Admissions is visible in navigation and on the Overview screen; the dedicated admissions workflow is not yet implemented.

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
