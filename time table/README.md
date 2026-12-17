# College Management System (CMS)

Standalone desktop application built with Python (`tkinter` / `ttk`) and packaged with PyInstaller. Uses an in-memory college timetable dataset (no external database required).

## Setup & Run Locally

**Linux (Ubuntu/Debian):**
```bash
sudo apt install -y python3-tk python3.12-venv
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

**Windows (PowerShell):**
```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python main.py
```

## Timetable Generator Workflow

1. Open **Time Table Generator** from the CMS dashboard.
2. **Setup & Inputs:** Review the academic term, time slots (including lunch/breaks), rooms, cohorts, subjects (with multi-period lab session lengths), faculty availability/load limits, and fixed events.
3. **Validate & Generate:** Run input validation, adjust optional soft-preference weights, and generate a draft timetable in a background worker thread without freezing the UI.
4. **Weekly Grid & Schedules:** Filter the generated weekly grid by cohort, faculty, or room, save drafts, or publish schedules in session memory.

## Running Tests

```bash
.venv/bin/python -m unittest discover -s tests -v
```

## Build Windows `.exe`

```powershell
.venv\Scripts\pyinstaller.exe --noconfirm --onefile --windowed --name CMS --distpath dist --workpath build --specpath build main.py
```

Output executable: `dist\CMS.exe`
