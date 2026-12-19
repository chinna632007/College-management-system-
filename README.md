# College Management System (CMS)

Desktop college-management workspace built with **Python, PySide6 and SQLite**.

## What's included

- **Timetable Studio:** manage subjects and faculty, configure class days and periods, generate a conflict-aware timetable, persist it in SQLite, and export HTML.
- **Exam Paper Generator:** create 40-mark mid-term papers from topics or lesson PDFs, with optional local Ollama generation.
- **Planned modules:** CO's entry, admissions, semester marks and attendance are visible in navigation but are not implemented yet.

The interface is built with PySide6. Timetable scheduling, validation, storage and question-paper generation logic remain in their existing Python modules; the desktop presentation layer has been replaced.

## Setup and run

```powershell
python -m venv .venv
.venv\\Scripts\\python -m pip install -r requirements.txt
.venv\\Scripts\\python main.py
```

No database server is needed. The app creates `cms.db` next to the application (or next to `CMS.exe`) on first start. To move it, copy `.env.example` to `.env` and set `DB_PATH`.

## Timetable Studio

Use the Subjects and Faculty tabs to maintain teaching resources. In Class & timings, set the program, semester, cohort, working days and number of periods, then apply the setup. The Schedule tab runs the scheduler in a background worker, saves the current timetable in SQLite and exports the result as HTML.

The timetable service and its constraint-validation logic are shared with the previous interface. Existing SQLite timetable data remains in the same database tables.

## Exam Paper Generator

Enter the subject, course, duration and topics, or select lesson PDFs containing selectable text. Choose Easy, Medium or Hard. Programming questions and local Ollama generation are optional. The generated paper appears in the preview and can be exported as a text file.

For Ollama, start the local service and pull a model, for example:

```powershell
ollama pull llama3.2
ollama serve
```

Default Ollama settings are `http://localhost:11434` and `llama3.2`.

## Tests

```powershell
.venv\\Scripts\\python -m pip install -r requirements-dev.txt
.venv\\Scripts\\python -m pytest -q
```

## Build Windows executable

```powershell
.venv\\Scripts\\python -m PyInstaller --noconfirm --clean --onefile --windowed --name CMS --distpath dist --workpath build --specpath build main.py
```

Output: `dist\\CMS.exe`.
