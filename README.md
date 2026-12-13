# College Management System (CMS)

Desktop application built with **Python standard-library Tkinter and ttk**,
PostgreSQL (`psycopg`), and PyInstaller.

The graphical interface uses only the standard `tkinter`, `tkinter.ttk`,
and `tkinter` support modules included with standard Windows Python builds.
It does not use PySide6, PyQt, CustomTkinter, or another third-party GUI
framework.

## Setup & Run locally

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python main.py
```

Create a `.env` file in the project folder with your PostgreSQL connection
settings (`DB_URL`, `DB_USER`, and `DB_PASSWORD`). When running
`dist\CMS.exe`, place `.env` in the same folder as `CMS.exe`, or provide
the settings as environment variables.

## Build Windows `.exe`

```powershell
.venv\Scripts\pyinstaller.exe --noconfirm --clean --onefile --windowed --name CMS --distpath dist --workpath build --specpath build main.py
```

Output executable: `dist\CMS.exe`

Tkinter is part of the Python standard library on standard Windows Python
installations; it is not installed from `requirements.txt`.
