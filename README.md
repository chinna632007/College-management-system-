# College Management System (CMS)

Desktop shell built with Python (`tkinter`), PostgreSQL (`psycopg`), and packaged with PyInstaller.

## Setup & Run locally

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
Copy-Item .env.example .env
.venv\Scripts\python main.py
```

Edit `.env` with your PostgreSQL connection details (`DB_URL`, `DB_USER`, `DB_PASSWORD`). When running `dist\CMS.exe`, place `.env` in the same folder as `CMS.exe` (or set those environment variables).

## Build Windows `.exe`

```powershell
.venv\Scripts\pyinstaller.exe --noconfirm --onefile --windowed --name CMS --distpath dist --workpath build --specpath build main.py
```

Output executable: `dist\CMS.exe`
