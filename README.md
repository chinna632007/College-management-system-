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

## Question Paper Generator

Open **Exam Paper Generator** from the dashboard to enter topic names or choose one or more lesson PDFs. Select Easy, Medium, or Hard for any subject. Programming choices are optional for computing subjects, with a selectable language. The format is Section A: Q1(a-d) fill-in-the-blanks, followed by Q2-5 worth 3 marks each; Section B: Q6-8 worth 8 marks each, with an internal choice for each question. Fill-ins are 1 mark each, for 40 marks total. With a PDF, the generator checks that requested topics occur in the lesson text and selects question styles based on lesson facts. Topic names alone produce generic prompts. PDFs must contain selectable text; scanned PDFs are not supported. The generator runs locally and exports a paper-style text file. Review the draft before use.

## Build Windows `.exe`

```powershell
.venv\Scripts\pyinstaller.exe --noconfirm --onefile --windowed --name CMS --distpath dist --workpath build --specpath build main.py
```

Output executable: `dist\CMS.exe`
