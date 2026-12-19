# College Management System (CMS)

Desktop college-management workspace built with **Python, PySide6 and SQLite**.

## What's included

- **Timetable Studio:** manage subjects and faculty, configure class days and periods, generate a conflict-aware timetable, persist it in SQLite, and export HTML.
- **Exam Paper Generator:** create 40-mark mid-term papers from the bundled question bank or lesson PDFs.
- **Planned modules:** CO marks entry, admissions, semester marks and attendance are visible in navigation but are not implemented yet.

The interface is built with PySide6. Timetable scheduling, validation, storage and question-paper generation logic remain in their existing Python modules; the desktop presentation layer has been replaced.

Module code is grouped under `timetable/` and `question_paper/`. Shared application startup, UI and database helpers remain at the project root.

## Setup and run

```powershell
python -m venv .venv
.venv\\Scripts\\python -m pip install -r requirements.txt
.venv\\Scripts\\python main.py
```

No database server is needed. The app creates `cms.db` next to the application (or next to `CMS.exe`) on first start. The question bank and syllabus catalog are imported into that same database when the paper generator first loads, so the app does not need a separate question-bank database. To move the CMS database, copy `.env.example` to `.env` and set `DB_PATH`.

## Timetable Studio

Use the Subjects and Faculty tabs to maintain teaching resources. In Class & timings, set the program, semester, cohort, working days and number of periods, then apply the setup. The Schedule tab runs the scheduler in a background worker, saves the current timetable in SQLite and exports the result as HTML.

The timetable service and its constraint-validation logic are shared with the previous interface. Existing SQLite timetable data remains in the same database tables.

## Exam Paper Generator

Select a course and semester to filter its subjects, then choose syllabus chapters from the subject's topic dropdown. Added chapters appear in a removable Topic/CO table; CO labels follow chapter order within each subject and are stored on the associated syllabus-topic rows in `subject_topics.course_outcome`. Chapter titles are taken from the C-23 syllabus PDF, and subtopics remain hidden from the dropdown while selected chapters include their descendants for question-bank matching. The generated paper is shown in a formatted preview and can be exported as plain text or as a print-ready A4 PDF. The programming-language field defaults from the selected subject where the syllabus specifies one, and can be changed. The C-23 syllabus catalog contains 39 DCME subjects and 2,264 indexed topics (1,953 theory and 311 lab). Official topic codes and internal topic IDs preserve the syllabus hierarchy and question-bank links. Catalog data is stored in `subjects` and `subject_topics` in `cms.db`; question-bank topic links are stored in `question_bank_topic_map` for question papers and future CO marks entry. Question-bank tables use the `question_bank_*` prefix, while timetable data uses `timetable_*`. Known source-bank numbering shifts are mapped by question content rather than assuming bank IDs are official syllabus codes.

For CM-404, the generator randomly selects matching MCQs, fill-in-the-blank, 3-mark and 8-mark questions without exposing answer keys. The question bank and syllabus catalog are imported into `cms.db` on first use. Other subjects and lesson PDFs use the built-in lesson-based generator. Programming questions are optional. The paper's question counts and selection logic are unchanged by the preview and export options.

## Tests

```powershell
.venv\\Scripts\\python -m pip install -r requirements-dev.txt
.venv\\Scripts\\python -m pytest -q
```

## Build Windows executable

```powershell
.venv\\Scripts\\python -m PyInstaller --noconfirm --clean --onefile --windowed --name CMS --distpath dist --workpath build --specpath build --add-data "..\\question_paper\\question_bank_seed.json;question_paper" --add-data "..\\question_paper\\dcme_subject_topics.json;question_paper" main.py
```

Output: `dist\\CMS.exe`.
