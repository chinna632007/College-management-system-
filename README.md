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

`requirements.txt` holds only what the app needs to run. Tools for testing and building the `.exe` (pytest, PyInstaller) are in `requirements-dev.txt`.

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
