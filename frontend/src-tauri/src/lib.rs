use rusqlite::Connection;
use serde::Serialize;
use std::{fs, path::PathBuf, time::Duration};
use tauri::Manager;

#[derive(Serialize)]
struct DatabaseOverview {
    tables: usize,
    records: u64,
    database: String,
    path: String,
}

fn database_path(app: &tauri::AppHandle) -> Result<PathBuf, String> {
    #[cfg(all(debug_assertions, not(target_os = "android")))]
    {
        if let Ok(cwd) = std::env::current_dir() {
            for candidate in [cwd.join("../cms.db"), cwd.join("cms.db")] {
                if candidate.is_file() {
                    return candidate.canonicalize().map_err(|e| e.to_string());
                }
            }
        }
    }

    let app_data = app.path().app_data_dir().map_err(|e| e.to_string())?;
    fs::create_dir_all(&app_data).map_err(|e| format!("Cannot create app data directory: {e}"))?;
    let target = app_data.join("cms.db");

    if !target.exists() {
        #[cfg(not(target_os = "android"))]
        if let Ok(exe) = std::env::current_exe() {
            if let Some(parent) = exe.parent() {
                let legacy = parent.join("cms.db");
                if legacy.is_file() {
                    fs::copy(&legacy, &target)
                        .map_err(|e| format!("Could not migrate existing database: {e}"))?;
                }
            }
        }
    }
    Ok(target)
}

fn open_database(app: &tauri::AppHandle) -> Result<(Connection, PathBuf), String> {
    let path = database_path(app)?;
    let connection = Connection::open(&path)
        .map_err(|e| format!("Could not open SQLite database {}: {e}", path.display()))?;
    connection.busy_timeout(Duration::from_secs(5)).map_err(|e| e.to_string())?;
    connection.execute_batch("PRAGMA foreign_keys = ON; PRAGMA journal_mode = WAL;")
        .map_err(|e| format!("Could not configure SQLite: {e}"))?;
    Ok((connection, path))
}

#[tauri::command]
fn database_overview(app: tauri::AppHandle) -> Result<DatabaseOverview, String> {
    let (connection, path) = open_database(&app)?;
    let mut statement = connection.prepare(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).map_err(|e| e.to_string())?;
    let tables: Vec<String> = statement
        .query_map([], |row| row.get(0))
        .map_err(|e| e.to_string())?
        .collect::<Result<_, _>>()
        .map_err(|e| e.to_string())?;
    drop(statement);

    let mut records = 0_u64;
    for table in &tables {
        let escaped = table.replace('"', "\"\"");
        let sql = format!("SELECT COUNT(*) FROM \"{escaped}\"");
        let count: u64 = connection.query_row(&sql, [], |row| row.get(0))
            .map_err(|e| format!("Could not count records in {table}: {e}"))?;
        records = records.saturating_add(count);
    }

    Ok(DatabaseOverview {
        tables: tables.len(),
        records,
        database: "connected".into(),
        path: path.display().to_string(),
    })
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![database_overview])
        .run(tauri::generate_context!())
        .expect("error while running Campus CMS");
}
