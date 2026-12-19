# College Management System (CMS)

Desktop app built with Python (`tkinter`), SQLite (built into Python, no server needed), and packaged with PyInstaller.

## What's included

The dashboard provides six module cards:

| Module | What it does |
| --- | --- |
| **Time Table Generator** | Builds conflict-free weekly class timetables from subjects, teachers and period timings. Saved in a local SQLite file. |
| **Exam Paper Generator** | Generates a 40-mark mid-term question paper (Easy, Medium or Hard) from topics or lesson PDFs, with optional local Ollama AI. |
| **CO's Entry** | Dashboard entry point for course outcomes (planned; not implemented yet). |
| **Admission** | Dashboard entry point for student admissions (planned; not implemented yet). |
| **Semester Marks Entry** | Dashboard entry point for semester marks (planned; not implemented yet). |
| **Attendance** | Dashboard entry point for attendance (planned; not implemented yet). |

The first two modules are functional. The remaining cards open an informational placeholder until those workflows are implemented.

## Setup & Run locally

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python main.py
```

No database setup is needed: the app creates `cms.db` next to `main.py` (or next to `CMS.exe`) on first start. To store it somewhere else, copy `.env.example` to `.env` and set `DB_PATH` (a relative path is resolved against the app folder).

`requirements.txt` holds only what the app needs to run. Tools for testing and building the `.exe` (pytest, PyInstaller) are in `requirements-dev.txt`.

## Saving timetable data (SQLite)

The Time Table Generator saves its data to the SQLite file and restores it the next time the app starts:

- the setup (class, timings, subjects, teachers, rooms, fixed events), saved after every change;
- the generated timetable that is on screen;
- any saved draft or published schedules.

The app creates two tables on first start, `cms_timetable_workspace` and `cms_timetable_schedules`, so there is nothing to run by hand. The data is stored as JSON text. Saving happens on a background thread, so the window never waits on the database. To back up or move your data, copy `cms.db`.

If the database file cannot be opened at startup, the app still opens and works from memory, but nothing is saved. The reason is written to `cms.log` next to the app (`main.py`, or `CMS.exe`), together with any save errors. The status bar at the bottom shows whether the database connection is working.

The Exam Paper Generator does not use the database. Papers are exported as text files.

## Time Table Generator

Open **Time Table Generator** from the dashboard to configure subjects (theory and lab blocks), faculty/teachers, class details, and period/break timings across four steps (`1. Subjects`, `2. Staff / Teachers`, `3. Class & Timings`, `4. Generate & Design`). Generate or randomize conflict-free timetables in a background worker, customize the visual theme and corner radius, filter by cohort or faculty, and export the schedule as HTML.

## Question Paper Generator

Open **Exam Paper Generator** from the dashboard to enter topic names or choose one or more lesson PDFs. Select Easy, Medium, or Hard for any subject. Programming choices are optional for computing subjects, with a selectable language. The format is Section A: Q1(a-d) fill-in-the-blanks, followed by Q2-5 worth 3 marks each; Section B: Q6-8 worth 8 marks each, with an internal choice for each question. Fill-ins are 1 mark each, for 40 marks total. With a PDF, the generator checks that requested topics occur in the lesson text and selects question styles based on lesson facts. Topic names alone produce generic prompts. PDFs must contain selectable text; scanned PDFs are not supported. The generator runs locally and exports a paper-style text file. Review the draft before use.

Generation runs in a background thread, so the window stays responsive while a paper is being built (Ollama in particular can take a minute or two).

### Optional Ollama AI generation

The generator can use a local [Ollama](https://ollama.com/) server as an AI backend. Start Ollama and pull a model:

```powershell
ollama pull llama3.2
ollama serve
```

In the Exam Paper Generator, enable **Generate with local Ollama AI**, then confirm the Ollama URL and model. The default URL is `http://localhost:11434` and the default model is `llama3.2`. These can also be configured with `OLLAMA_URL` (or `OLLAMA_HOST`) and `OLLAMA_MODEL` environment variables. Ollama is prompted to use the selected topics and lesson text, and to distribute questions across the topics. The application fixes the paper layout, question counts, and marks. Leave Ollama disabled to use the built-in generator.

## Run tests

```powershell
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
```

## Build Windows `.exe`

```powershell
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\pyinstaller.exe --noconfirm --onefile --windowed --name CMS --distpath dist --workpath build --specpath build main.py
```

Output executable: `dist\CMS.exe`
