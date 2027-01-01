# React / Tauri migration

The React + TypeScript frontend runs inside the Tauri 2 shell. The dashboard now queries
SQLite through a Rust Tauri command (`database_overview`) and no longer needs the Python
FastAPI bridge to display database status or aggregate counts.

## Current migration status

This is an in-progress migration, not feature parity yet.

- Dashboard: React UI + native Rust/SQLite overview.
- Android layout: viewport uses safe-area-aware spacing for the camera cutout/status area
  and the bottom system navigation area.
- Admissions, attendance, semester marks, CO marks, curriculum, question papers and
  timetable: their existing Python implementations remain the source of truth until each
  workflow is ported and tested in Rust/React.
- Existing SQLite files are retained; desktop development opens the project `cms.db`
  when present. Installed desktop builds migrate an adjacent `cms.db` into the app data
  directory on first launch. Android stores its database in the app-private data folder.

Do not delete the legacy Python code or original database until each module has a tested
replacement and a verified data migration path.

## Run the frontend

    cd frontend
    npm install
    npm run dev

For Tauri desktop development:

    cd frontend
    npm run tauri:dev

## Build

    cd frontend
    npm run tauri:build

Android requires Android Studio / SDK, NDK, Java 17+, Rust Android targets and cargo-ndk.
The GitHub Actions workflow builds Windows, Linux and Android artifacts in parallel.

## Next migration stages

1. Port admissions history validation, Excel import/export and seat tracking to Rust and
   implement the complete React admissions workflow.
2. Port attendance spreadsheet parsing and monthly summaries.
3. Port semester-results PDF parsing, filtering and CSV export.
4. Port CO marks entry, validation, totals and exports.
5. Port curriculum catalog and syllabus management.
6. Port question-bank selection, paper generation and PDF export.
7. Port timetable assignment, conflict validation and automatic scheduling.
8. Run parity tests against the Python test suite and verify existing database files
   before removing Python from the application.