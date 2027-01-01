# React / Tauri migration

The frontend directory contains the new React + TypeScript interface and Tauri 2 shell.
The legacy PySide6 application and Python domain modules are intentionally retained
while module workflows are migrated. This avoids discarding tested business rules or
changing the existing SQLite database during the visual redesign.

## Run the React interface

    cd frontend
    npm install
    npm run dev

## Run the read-only local API bridge

From the repository root, in another terminal:

    python -m pip install -r api/requirements.txt
    uvicorn api.app:app --host 127.0.0.1 --port 8765

The dashboard reads aggregate table counts from the existing SQLite database. The API
does not return student/staff personal data and currently exposes only health and overview
endpoints. Module screens are migration placeholders; the original workflows are not yet
wired into React.

## Desktop builds

Install the Tauri 2 prerequisites for your operating system, then run:

    cd frontend
    npm install
    npm run tauri:build

## Android build

Install Android Studio / Android SDK, Android NDK, Java 17+, Rust Android targets and
cargo-ndk. Then run:

    cd frontend
    npm install
    npx tauri android init
    npx tauri android build --apk

The Android app needs an API URL reachable from the phone. 127.0.0.1 on Android refers
to the phone itself, not the computer hosting the database. Set VITE_API_URL to the
reachable server URL at build time when using a remote/LAN API.

## CI artifacts

The cross-platform workflow builds Windows, Linux and Android preview packages and
uploads them as GitHub Actions artifacts. These are build artifacts, not signed store
releases. Android publishing/signing and production API hosting are separate tasks.
