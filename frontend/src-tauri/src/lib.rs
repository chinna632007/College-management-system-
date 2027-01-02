use rusqlite::Connection;
use serde::{Deserialize, Serialize};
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
    let saved=read_settings(app)?;
    if let Some(configured)=saved.database_path {
        let selected=PathBuf::from(configured);
        if !selected.is_file(){return Err(format!("Configured database file no longer exists: {}",selected.display()));}
        return selected.canonicalize().map_err(|e|e.to_string());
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
#[derive(Serialize, Deserialize, Clone)]
struct StoredSettings { database_path: Option<String>, theme: String }
#[derive(Serialize)]
struct AppSettingsView { database_path: String, theme: String, tables: usize, records: u64 }
fn settings_file(app:&tauri::AppHandle)->Result<PathBuf,String>{
 let dir=app.path().app_config_dir().map_err(|e|e.to_string())?;
 fs::create_dir_all(&dir).map_err(|e|format!("Cannot create settings directory: {e}"))?;
 Ok(dir.join("settings.json"))
}
fn read_settings(app:&tauri::AppHandle)->Result<StoredSettings,String>{
 let file=settings_file(app)?;
 if !file.exists(){return Ok(StoredSettings{database_path:None,theme:"system".into()});}
 let raw=fs::read_to_string(file).map_err(|e|e.to_string())?;
 let mut settings:StoredSettings=serde_json::from_str(&raw).map_err(|e|format!("Application settings are invalid: {e}"))?;
 if !["light","dark","system"].contains(&settings.theme.as_str()){settings.theme="system".into();}
 Ok(settings)
}
fn write_settings(app:&tauri::AppHandle,value:&StoredSettings)->Result<(),String>{
 let file=settings_file(app)?;
 let raw=serde_json::to_string_pretty(value).map_err(|e|e.to_string())?;
 let temp=file.with_extension("json.tmp");
 fs::write(&temp,raw).map_err(|e|e.to_string())?;
 fs::rename(&temp,&file).map_err(|e|e.to_string())
}
#[tauri::command]
fn get_app_settings(app:tauri::AppHandle)->Result<AppSettingsView,String>{
 let (db,path)=open_database(&app)?;
 let mut st=db.prepare("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").map_err(|e|e.to_string())?;
 let names=st.query_map([],|r|r.get::<_,String>(0)).map_err(|e|e.to_string())?.collect::<Result<Vec<_>,_>>().map_err(|e|e.to_string())?;
 drop(st);
 let mut records=0_u64;
 for name in &names {let escaped=name.replace('"',"\"\"");let sql=format!("SELECT COUNT(*) FROM \"{escaped}\"");let n:u64=db.query_row(&sql,[],|r|r.get(0)).map_err(|e|format!("Could not count records in {name}: {e}"))?;records=records.saturating_add(n);}
 let saved=read_settings(&app)?;
 Ok(AppSettingsView{database_path:path.display().to_string(),theme:saved.theme,tables:names.len(),records})
}
#[tauri::command]
fn set_database_path(app:tauri::AppHandle,path:String)->Result<(),String>{
 let raw=path.trim();if raw.is_empty(){return Err("Enter a database file path.".into());}
 let selected=PathBuf::from(raw);
 if !selected.is_absolute(){return Err("Use an absolute database file path.".into());}
 if !selected.is_file(){return Err("The database file does not exist. Choose an existing SQLite database.".into());}
 let canonical=selected.canonicalize().map_err(|e|e.to_string())?;
 let check=Connection::open(&canonical).map_err(|e|format!("Cannot open this database: {e}"))?;
 let integrity:String=check.query_row("PRAGMA quick_check",[],|r|r.get(0)).map_err(|e|format!("SQLite validation failed: {e}"))?;
 if integrity!="ok"{return Err(format!("SQLite integrity check failed: {integrity}"));}
 drop(check);
 let mut saved=read_settings(&app)?;
 saved.database_path=Some(canonical.to_string_lossy().into_owned());
 write_settings(&app,&saved)
}
#[tauri::command]
fn set_app_theme(app:tauri::AppHandle,theme:String)->Result<(),String>{
 if !["light","dark","system"].contains(&theme.as_str()){return Err("Choose Light, Dark, or System theme.".into());}
 let mut saved=read_settings(&app)?;
 saved.theme=theme;
 write_settings(&app,&saved)
}
#[derive(Serialize)]
struct AdmissionRecord{id:i64,student:i64,curriculum:String,name:String,ticket:String,pin:String,rank:String,category:String,stage:String,outcome:String,branch:String,year:String,semester:String,admitted:String,college:String,notes:String,origin:String}
#[derive(Deserialize)]
struct AdmissionInput{student:Option<i64>,curriculum:String,name:String,ticket:String,pin:String,rank:String,category:String,stage:String,outcome:String,branch:String,year:String,semester:String,admitted:String,college:String,notes:String}
fn empty(v:Option<String>)->String{v.unwrap_or_default()}
#[tauri::command]
fn list_admissions(app:tauri::AppHandle,level:Option<String>,curriculum:Option<String>,active_only:Option<bool>)->Result<Vec<AdmissionRecord>,String>{
 let(db,_)=open_database(&app)?;
 db.execute_batch("PRAGMA foreign_keys=ON; CREATE TABLE IF NOT EXISTS admission_people(student INTEGER PRIMARY KEY,name TEXT NOT NULL,ticket TEXT,pin TEXT,rank TEXT,category TEXT,intake TEXT NOT NULL,UNIQUE(intake,ticket),UNIQUE(pin)); CREATE TABLE IF NOT EXISTS admission_events(id INTEGER PRIMARY KEY,student INTEGER NOT NULL REFERENCES admission_people(student),stage TEXT NOT NULL,outcome TEXT NOT NULL,branch TEXT NOT NULL,year TEXT NOT NULL,semester TEXT,admitted TEXT,college TEXT,notes TEXT,recorded TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP); CREATE INDEX IF NOT EXISTS admission_history ON admission_events(student,id);").map_err(|e|e.to_string())?;
 let _=db.execute("ALTER TABLE admission_people ADD COLUMN curriculum TEXT NOT NULL DEFAULT 'C-23'",[]);
 let mut st=db.prepare("SELECT e.id,p.student,p.curriculum,p.name,p.ticket,p.pin,p.rank,p.category,e.stage,e.outcome,e.branch,e.year,e.semester,e.admitted,e.college,e.notes FROM admission_events e JOIN admission_people p USING(student) WHERE (?1 IS NULL OR e.stage LIKE (?1 || '%')) AND (?2 IS NULL OR p.curriculum=?2) ORDER BY e.id DESC").map_err(|e|e.to_string())?;
 let it=st.query_map(rusqlite::params![level.map(|v|format!("Year {} — ",v)),curriculum],|r|Ok(AdmissionRecord{id:r.get(0)?,student:r.get(1)?,curriculum:r.get(2)?,name:r.get(3)?,ticket:empty(r.get(4)?),pin:empty(r.get(5)?),rank:empty(r.get(6)?),category:empty(r.get(7)?),stage:r.get(8)?,outcome:r.get(9)?,branch:r.get(10)?,year:r.get(11)?,semester:empty(r.get(12)?),admitted:empty(r.get(13)?),college:empty(r.get(14)?),notes:empty(r.get(15)?),origin:String::new()})).map_err(|e|e.to_string())?;
 let mut rows=Vec::new();for x in it{rows.push(x.map_err(|e|e.to_string())?);}
 if active_only.unwrap_or(false){let mut active=std::collections::HashMap::new();for r in rows{if matches!(r.outcome.as_str(),"Reported"|"Admitted"|"Branch changed"|"Transferred in"|"Readmitted"){active.insert(r.student,r);}else if !matches!(r.outcome.as_str(),"Participating"|"Pending"|"Retained seat"){active.remove(&r.student);}}return Ok(active.into_values().collect());}Ok(rows)
}
#[tauri::command]
fn save_admission(app:tauri::AppHandle,input:AdmissionInput)->Result<i64,String>{
 let curriculum=input.curriculum.trim().to_uppercase();if !["C-23","C-26"].contains(&curriculum.as_str()){return Err("Choose C-23 or C-26 curriculum.".into());}
 let name=input.name.trim().to_string();let branch=input.branch.trim().to_uppercase();let ticket=input.ticket.trim().to_uppercase();let pin=input.pin.trim().to_uppercase();
 if name.is_empty()||branch.is_empty(){return Err("Student name and branch are required.".into());}
 let outcomes:&[&str]=match input.stage.as_str(){"Year 1 — Admitted"|"Year 1 — Spot"=>&["Admitted"],"Year 1 — Not Admitted"=>&["Not Admitted"],"Year 1 — Second Counselling"=>&["Participating"],"Year 1 — Sliding"=>&["Branch changed"],"Year 2 — Transferred In"=>&["Transferred in"],"Year 2 — Transferred Out"=>&["Transferred out"],"Year 2 — Detained"|"Year 3 — Detained"=>&["Detained"],"1st counselling"=>&["Pending","Reported","Not reported","Cancelled"],"2nd counselling"=>&["Participating","Pending","Reported","Not reported","Retained seat","Moved out","Cancelled"],"Spot admission"=>&["Admitted","Cancelled"],"Sliding"=>&["Branch changed"],"Transfer"=>&["Transferred in","Transferred out"],"Detention"=>&["Detained","Readmitted"],_=>&[]};
 if !outcomes.contains(&input.outcome.as_str()){return Err("Choose a valid outcome for this stage.".into());}
 let yr=input.year.trim().replace('–',"-");let parts:Vec<&str>=yr.split('-').collect();if parts.is_empty()||parts[0].len()!=4||!parts[0].chars().all(|c|c.is_ascii_digit()){return Err("Enter academic year such as 2026-27.".into());}
 let start:i32=parts[0].parse().map_err(|_|"Invalid academic year")?;let end=start+1;let year=format!("{}-{:02}",start,end%100);if parts.len()>2||(parts.len()==2&&parts[1]!=end.to_string()&&parts[1]!=format!("{:02}",end%100)){return Err("Academic years must be consecutive.".into());}
 if !input.rank.trim().is_empty()&&input.rank.trim().parse::<u32>().map_or(true,|n|n==0){return Err("POLYCET rank must be a positive whole number.".into());}
 if !input.semester.trim().is_empty()&&!matches!(input.semester.trim(),"1"|"2"|"3"|"4"|"5"|"6"|"7"|"8"){return Err("Semester must be from 1 to 8.".into());}
 let admitted=input.admitted.trim().to_string();if !admitted.is_empty()&&!(admitted.len()==10&&admitted.chars().nth(4)==Some('-')&&admitted.chars().nth(7)==Some('-')){return Err("Use admission date YYYY-MM-DD.".into());}
 if matches!(input.outcome.as_str(),"Transferred in"|"Transferred out")&&input.college.trim().is_empty(){return Err("Enter the other college for this transfer.".into());}
 if matches!(input.outcome.as_str(),"Pending"|"Participating"|"Not reported")&&!admitted.is_empty(){return Err("Leave admission date blank until the student reports.".into());}
 let(db,_)=open_database(&app)?;let tx=db.unchecked_transaction().map_err(|e|e.to_string())?;let mut history=Vec::<(String,String,String)>::new();
 if let Some(sid)=input.student{let mut q=tx.prepare("SELECT stage,outcome,branch FROM admission_events WHERE student=?1 ORDER BY id").map_err(|e|e.to_string())?;let it=q.query_map([sid],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?))).map_err(|e|e.to_string())?;for x in it{history.push(x.map_err(|e|e.to_string())?);}}
 if input.outcome=="Retained seat"&&!history.iter().rev().any(|(_,o,b)|matches!(o.as_str(),"Reported"|"Admitted"|"Branch changed"|"Transferred in"|"Readmitted")&&*b==branch){return Err("Retaining a seat requires a reported seat in the same branch.".into());}
 if (input.stage=="Sliding"||input.stage=="Year 1 — Sliding")&&!history.is_empty(){let prior=history.iter().rev().find(|(_,o,_)|matches!(o.as_str(),"Reported"|"Admitted"|"Branch changed"|"Transferred in"|"Readmitted"));if prior.is_none()||prior.unwrap().2==branch{return Err("Sliding requires an enrolled student and a different branch.".into());}}
 if ["1st counselling","2nd counselling","Spot admission"].contains(&input.stage.as_str())&&history.iter().any(|(s,_,_)|s==&input.stage){return Err("This counselling stage already exists. Add a different step.".into());}
 let sid=if let Some(sid)=input.student{tx.execute("UPDATE admission_people SET name=?1,ticket=?2,pin=?3,rank=?4,category=?5,curriculum=?6 WHERE student=?7",rusqlite::params![name,if ticket.is_empty(){None}else{Some(ticket)},if pin.is_empty(){None}else{Some(pin)},input.rank,input.category,curriculum,sid]).map_err(|e|format!("Student could not be updated: {e}"))?;sid}else{tx.execute("INSERT INTO admission_people(name,ticket,pin,rank,category,intake,curriculum) VALUES(?1,?2,?3,?4,?5,?6,?7)",rusqlite::params![name,if ticket.is_empty(){None}else{Some(ticket)},if pin.is_empty(){None}else{Some(pin)},input.rank,input.category,year,curriculum]).map_err(|e|format!("Student already exists or could not be saved: {e}"))?;tx.last_insert_rowid()};
 tx.execute("INSERT INTO admission_events(student,stage,outcome,branch,year,semester,admitted,college,notes) VALUES(?1,?2,?3,?4,?5,?6,?7,?8,?9)",rusqlite::params![sid,input.stage,input.outcome,branch,year,input.semester,admitted,input.college,input.notes]).map_err(|e|e.to_string())?;let id=tx.last_insert_rowid();tx.commit().map_err(|e|e.to_string())?;Ok(id)
}
fn validate_database_file(path:&PathBuf)->Result<Connection,String>{
 if !path.is_file(){return Err("The selected database file does not exist.".into());}
 let db=Connection::open(path).map_err(|e|format!("Cannot open SQLite database: {e}"))?;
 let check:String=db.query_row("PRAGMA quick_check",[],|r|r.get(0)).map_err(|e|format!("SQLite validation failed: {e}"))?;
 if check!="ok"{return Err(format!("Database integrity check failed: {check}"));}
 let tables:i64=db.query_row("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'",[],|r|r.get(0)).map_err(|e|e.to_string())?;
 if tables==0{return Err("This file does not contain any application database tables.".into());}
 Ok(db)
}
fn unique_database_path(dir:&PathBuf,prefix:&str)->Result<PathBuf,String>{
 fs::create_dir_all(dir).map_err(|e|format!("Cannot create database directory: {e}"))?;
 let stamp=std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map_err(|e|e.to_string())?.as_nanos();
 Ok(dir.join(format!("{prefix}-{stamp}.db")))
}
#[tauri::command]
fn export_database(app:tauri::AppHandle,path:String)->Result<String,String>{
 let raw=path.trim();if raw.is_empty(){return Err("Choose an export file path.".into());}
 let destination=PathBuf::from(raw);if !destination.is_absolute(){return Err("Use an absolute export file path.".into());}
 if destination.exists(){return Err("The export destination already exists. Choose a new filename to avoid overwriting data.".into());}
 let parent=destination.parent().ok_or("The export path has no parent directory.")?;
 if !parent.is_dir(){return Err("The export folder does not exist.".into());}
 let (db,source)=open_database(&app)?;
 if destination==source{return Err("Choose a different file from the active database.".into());}
 db.execute("VACUUM INTO ?1",[destination.to_string_lossy().as_ref()]).map_err(|e|format!("Database export failed: {e}"))?;
 Ok(destination.display().to_string())
}
#[tauri::command]
fn import_database(app:tauri::AppHandle,path:String)->Result<String,String>{
 let raw=path.trim();if raw.is_empty(){return Err("Choose a database file to import.".into());}
 let source=PathBuf::from(raw);if !source.is_absolute(){return Err("Use an absolute path to the SQLite file.".into());}
 let source=source.canonicalize().map_err(|e|format!("Cannot access selected database: {e}"))?;
 let imported=validate_database_file(&source)?;
 let app_data=app.path().app_data_dir().map_err(|e|e.to_string())?;
 let destination=unique_database_path(&app_data,"cms-imported")?;
 imported.execute("VACUUM INTO ?1",[destination.to_string_lossy().as_ref()]).map_err(|e|format!("Could not create imported database copy: {e}"))?;
 drop(imported);
 let mut saved=read_settings(&app)?;
 saved.database_path=Some(destination.to_string_lossy().into_owned());
 if let Err(e)=write_settings(&app,&saved){let _=fs::remove_file(&destination);return Err(e);}
 Ok(destination.display().to_string())
}
#[derive(Serialize)]
struct AttendanceRow{pin:String,student_name:String,working_days:f64,present_days:f64,absent_days:f64,percentage:Option<f64>}
#[derive(Deserialize)]
struct AttendanceInput{curriculum:String,semester:i64,shift:String,year_month:String,pin:String,student_name:String,working_days:f64,present_days:f64,absent_days:f64}
fn ensure_attendance(db:&Connection)->Result<(),String>{db.execute_batch("CREATE TABLE IF NOT EXISTS attendance_monthly(curriculum TEXT NOT NULL,semester INTEGER NOT NULL,shift TEXT NOT NULL,year_month TEXT NOT NULL,pin TEXT NOT NULL,student_name TEXT NOT NULL DEFAULT '',working_days REAL NOT NULL DEFAULT 0,present_days REAL NOT NULL DEFAULT 0,absent_days REAL NOT NULL DEFAULT 0,PRIMARY KEY(curriculum,semester,shift,year_month,pin));").map_err(|e|e.to_string())}
#[tauri::command]
fn list_attendance(app:tauri::AppHandle,curriculum:String,semester:i64,shift:String,year_month:String)->Result<Vec<AttendanceRow>,String>{
 let(db,_)=open_database(&app)?;ensure_attendance(&db)?;
 let mut st=db.prepare("SELECT pin,student_name,working_days,present_days,absent_days FROM attendance_monthly WHERE curriculum=?1 AND semester=?2 AND shift=?3 AND year_month=?4 ORDER BY pin COLLATE NOCASE").map_err(|e|e.to_string())?;
 let it=st.query_map(rusqlite::params![curriculum,semester,shift,year_month],|r|{let w:f64=r.get(2)?;let p:f64=r.get(3)?;let a:f64=r.get(4)?;Ok(AttendanceRow{pin:r.get(0)?,student_name:r.get(1)?,working_days:w,present_days:p,absent_days:a,percentage:if w>0.0{Some((p/w*100.0*100.0).round()/100.0)}else{None}})}).map_err(|e|e.to_string())?;
 let mut out=Vec::new();for x in it{out.push(x.map_err(|e|e.to_string())?);}Ok(out)
}
#[tauri::command]
fn save_attendance(app:tauri::AppHandle,input:AttendanceInput)->Result<(),String>{
 let pin=input.pin.trim().to_uppercase();if pin.is_empty(){return Err("PIN is required.".into());}
 let parts:Vec<&str>=input.year_month.split('-').collect();if parts.len()!=2||parts[0].len()!=4||parts[1].parse::<u32>().map_or(true,|m|m<1||m>12){return Err("Choose a valid month in YYYY-MM format.".into());}
 if input.semester<1||input.semester>8{return Err("Semester must be from 1 to 8.".into());}
 if input.working_days<0.0||input.present_days<0.0||input.absent_days<0.0||input.present_days+input.absent_days>input.working_days+0.001{return Err("Present and absent days cannot exceed working days.".into());}
 let(db,_)=open_database(&app)?;ensure_attendance(&db)?;
 let name=if input.student_name.trim().is_empty(){db.query_row("SELECT student_name FROM semester_results WHERE UPPER(pin)=?1 AND student_name<>'' LIMIT 1",[&pin],|r|r.get::<_,String>(0)).unwrap_or_default()}else{input.student_name.trim().to_string()};
 db.execute("INSERT INTO attendance_monthly(curriculum,semester,shift,year_month,pin,student_name,working_days,present_days,absent_days) VALUES(?1,?2,?3,?4,?5,?6,?7,?8,?9) ON CONFLICT(curriculum,semester,shift,year_month,pin) DO UPDATE SET student_name=excluded.student_name,working_days=excluded.working_days,present_days=excluded.present_days,absent_days=excluded.absent_days",rusqlite::params![input.curriculum,input.semester,input.shift,input.year_month,pin,name,input.working_days,input.present_days,input.absent_days]).map_err(|e|e.to_string())?;Ok(())
}
#[derive(Serialize)]
struct AttendanceStudent { pin: String, student_name: String }
#[derive(Serialize)]
struct DailyAttendanceRow { pin: String, day: i64, status: String }
fn ensure_daily_attendance(db: &Connection) -> Result<(), String> {
 db.execute_batch("CREATE TABLE IF NOT EXISTS attendance_roster(curriculum TEXT NOT NULL,semester INTEGER NOT NULL,shift TEXT NOT NULL,pin TEXT NOT NULL,PRIMARY KEY(curriculum,semester,shift,pin));
 CREATE TABLE IF NOT EXISTS attendance_records(curriculum TEXT NOT NULL,semester INTEGER NOT NULL,shift TEXT NOT NULL,year_month TEXT NOT NULL,pin TEXT NOT NULL,day INTEGER NOT NULL CHECK(day BETWEEN 1 AND 31),status TEXT NOT NULL CHECK(status IN ('P','A')),PRIMARY KEY(curriculum,semester,shift,year_month,pin,day));").map_err(|e|e.to_string())
}
fn valid_attendance_date(value:&str,day:i64)->bool{
 let p:Vec<&str>=value.split('-').collect();if p.len()!=2||p[0].len()!=4||!p[0].chars().all(|c|c.is_ascii_digit()){return false;}
 let y=match p[0].parse::<i64>(){Ok(v)=>v,Err(_)=>return false};let m=match p[1].parse::<i64>(){Ok(v) if (1..=12).contains(&v)=>v,_=>return false};
 let max=match m{2 if y%4==0&&(y%100!=0||y%400==0)=>29,2=>28,4|6|9|11=>30,_=>31};(1..=max).contains(&day)
}
#[tauri::command]
fn list_attendance_roster(app:tauri::AppHandle,curriculum:String,semester:i64,shift:String)->Result<Vec<AttendanceStudent>,String>{
 let(db,_)=open_database(&app)?;ensure_daily_attendance(&db)?;
 let mut st=db.prepare("SELECT r.pin,COALESCE((SELECT m.student_name FROM attendance_monthly m WHERE m.curriculum=r.curriculum AND m.semester=r.semester AND m.shift=r.shift AND UPPER(m.pin)=UPPER(r.pin) ORDER BY m.year_month DESC LIMIT 1),'') FROM attendance_roster r WHERE r.curriculum=?1 AND r.semester=?2 AND r.shift=?3 ORDER BY r.pin COLLATE NOCASE").map_err(|e|e.to_string())?;
 let it=st.query_map(rusqlite::params![curriculum,semester,shift],|r|Ok(AttendanceStudent{pin:r.get(0)?,student_name:r.get(1)?})).map_err(|e|e.to_string())?;
 it.collect::<Result<Vec<_>,_>>().map_err(|e|e.to_string())
}
#[tauri::command]
fn add_attendance_student(app:tauri::AppHandle,curriculum:String,semester:i64,shift:String,pin:String)->Result<(),String>{
 let p=pin.trim().to_uppercase();if p.is_empty(){return Err("Enter a student PIN.".into());}if !(1..=8).contains(&semester){return Err("Semester must be from 1 to 8.".into());}
 let(db,_)=open_database(&app)?;ensure_daily_attendance(&db)?;
 db.execute("INSERT OR IGNORE INTO attendance_roster(curriculum,semester,shift,pin) VALUES(?1,?2,?3,?4)",rusqlite::params![curriculum,semester,shift,p]).map_err(|e|e.to_string())?;Ok(())
}
#[tauri::command]
fn list_daily_attendance(app:tauri::AppHandle,curriculum:String,semester:i64,shift:String,year_month:String)->Result<Vec<DailyAttendanceRow>,String>{
 let(db,_)=open_database(&app)?;ensure_daily_attendance(&db)?;
 let mut st=db.prepare("SELECT pin,day,status FROM attendance_records WHERE curriculum=?1 AND semester=?2 AND shift=?3 AND year_month=?4 ORDER BY pin COLLATE NOCASE,day").map_err(|e|e.to_string())?;
 let it=st.query_map(rusqlite::params![curriculum,semester,shift,year_month],|r|Ok(DailyAttendanceRow{pin:r.get(0)?,day:r.get(1)?,status:r.get(2)?})).map_err(|e|e.to_string())?;
 it.collect::<Result<Vec<_>,_>>().map_err(|e|e.to_string())
}
#[tauri::command]
fn set_daily_attendance(app:tauri::AppHandle,curriculum:String,semester:i64,shift:String,year_month:String,pin:String,day:i64,status:Option<String>)->Result<(),String>{
 let p=pin.trim().to_uppercase();if p.is_empty(){return Err("Student PIN is required.".into());}
 if !(1..=8).contains(&semester)||!valid_attendance_date(&year_month,day){return Err("Choose a valid semester, month and day.".into());}
 let st=status.unwrap_or_default().trim().to_uppercase();if !st.is_empty()&&st!="P"&&st!="A"{return Err("Attendance status must be Present or Absent.".into());}
 let(db,_)=open_database(&app)?;ensure_daily_attendance(&db)?;let tx=db.unchecked_transaction().map_err(|e|e.to_string())?;
 if st.is_empty(){tx.execute("DELETE FROM attendance_records WHERE curriculum=?1 AND semester=?2 AND shift=?3 AND year_month=?4 AND pin=?5 AND day=?6",rusqlite::params![curriculum,semester,shift,year_month,p,day]).map_err(|e|e.to_string())?;}
 else{
 tx.execute("INSERT OR IGNORE INTO attendance_roster(curriculum,semester,shift,pin) VALUES(?1,?2,?3,?4)",rusqlite::params![curriculum,semester,shift,p]).map_err(|e|e.to_string())?;
 tx.execute("INSERT INTO attendance_records(curriculum,semester,shift,year_month,pin,day,status) VALUES(?1,?2,?3,?4,?5,?6,?7) ON CONFLICT(curriculum,semester,shift,year_month,pin,day) DO UPDATE SET status=excluded.status",rusqlite::params![curriculum,semester,shift,year_month,p,day,st]).map_err(|e|e.to_string())?;
 }tx.commit().map_err(|e|e.to_string())
}
#[tauri::command]
fn mark_attendance_day(app:tauri::AppHandle,curriculum:String,semester:i64,shift:String,year_month:String,pins:Vec<String>,day:i64,status:String)->Result<(),String>{
 let st=status.trim().to_uppercase();if st!="P"&&st!="A"{return Err("Choose Present or Absent.".into());}
 if !(1..=8).contains(&semester)||!valid_attendance_date(&year_month,day){return Err("Choose a valid semester, month and day.".into());}
 let(db,_)=open_database(&app)?;ensure_daily_attendance(&db)?;let tx=db.unchecked_transaction().map_err(|e|e.to_string())?;
 for pin in pins{let p=pin.trim().to_uppercase();if p.is_empty(){continue;}
 tx.execute("INSERT OR IGNORE INTO attendance_roster(curriculum,semester,shift,pin) VALUES(?1,?2,?3,?4)",rusqlite::params![curriculum,semester,shift,p]).map_err(|e|e.to_string())?;
 tx.execute("INSERT INTO attendance_records(curriculum,semester,shift,year_month,pin,day,status) VALUES(?1,?2,?3,?4,?5,?6,?7) ON CONFLICT(curriculum,semester,shift,year_month,pin,day) DO UPDATE SET status=excluded.status",rusqlite::params![curriculum,semester,shift,year_month,p,day,st]).map_err(|e|e.to_string())?;
 }tx.commit().map_err(|e|e.to_string())
}
#[derive(Serialize)]
struct SemesterResultRow {
 id:i64, curriculum:String, semester:i64, exam_session:String, pin:String,
 student_name:String, branch_name:String, grand_total:Option<f64>, gpa:Option<f64>,
 result:String, exam_type:String, source_file:String
}
#[tauri::command]
fn list_semester_results(app:tauri::AppHandle,curriculum:Option<String>,semester:Option<i64>,exam_session:Option<String>,exam_type:Option<String>)->Result<Vec<SemesterResultRow>,String>{
 let(db,_)=open_database(&app)?;
 let mut st=db.prepare("SELECT id,curriculum,semester,exam_session,pin,student_name,branch_name,grand_total,gpa,result,exam_type,source_file FROM semester_results WHERE (?1 IS NULL OR curriculum=?1) AND (?2 IS NULL OR semester=?2) AND (?3 IS NULL OR exam_session=?3) AND (?4 IS NULL OR exam_type=?4) ORDER BY exam_session DESC,semester,pin COLLATE NOCASE").map_err(|e|e.to_string())?;
 let it=st.query_map(rusqlite::params![curriculum,semester,exam_session,exam_type],|r|Ok(SemesterResultRow{id:r.get(0)?,curriculum:r.get(1)?,semester:r.get(2)?,exam_session:r.get(3)?,pin:r.get(4)?,student_name:r.get(5)?,branch_name:r.get(6)?,grand_total:r.get(7)?,gpa:r.get(8)?,result:r.get(9)?,exam_type:r.get(10)?,source_file:r.get(11)?})).map_err(|e|e.to_string())?;
 it.collect::<Result<Vec<_>,_>>().map_err(|e|e.to_string())
}
#[derive(Serialize)]
struct CurriculumSubjectRow{curriculum:String,subject_code:String,subject_name:String,semester:i64,course_name:String,programming_language:String,weekly_periods:i64}
#[tauri::command]
fn list_curriculum_subjects(app:tauri::AppHandle,curriculum:Option<String>,semester:Option<i64>)->Result<Vec<CurriculumSubjectRow>,String>{
 let(db,_)=open_database(&app)?;
 let mut st=db.prepare("SELECT curriculum,subject_code,subject_name,semester,COALESCE(course_name,''),COALESCE(programming_language,''),weekly_periods FROM subjects WHERE (?1 IS NULL OR curriculum=?1) AND (?2 IS NULL OR semester=?2) ORDER BY curriculum,semester,subject_code").map_err(|e|e.to_string())?;
 let it=st.query_map(rusqlite::params![curriculum,semester],|r|Ok(CurriculumSubjectRow{curriculum:r.get(0)?,subject_code:r.get(1)?,subject_name:r.get(2)?,semester:r.get(3)?,course_name:r.get(4)?,programming_language:r.get(5)?,weekly_periods:r.get(6)?})).map_err(|e|e.to_string())?;
 it.collect::<Result<Vec<_>,_>>().map_err(|e|e.to_string())
}
#[derive(Serialize)]
struct CoExamRow{academic_year:String,semester:i64,shift:String,subject_code:String,mid_exam:String,student_count:i64,updated_at:String}
#[tauri::command]
fn list_co_exams(app:tauri::AppHandle,academic_year:Option<String>,semester:Option<i64>,shift:Option<String>)->Result<Vec<CoExamRow>,String>{
 let(db,_)=open_database(&app)?;
 let mut st=db.prepare("SELECT e.academic_year,e.semester,e.shift,e.subject_code,e.mid_exam,COUNT(s.id),e.updated_at FROM co_exam_configs e LEFT JOIN co_student_marks s ON s.exam_id=e.id WHERE (?1 IS NULL OR e.academic_year=?1) AND (?2 IS NULL OR e.semester=?2) AND (?3 IS NULL OR e.shift=?3) GROUP BY e.id ORDER BY e.updated_at DESC").map_err(|e|e.to_string())?;
 let it=st.query_map(rusqlite::params![academic_year,semester,shift],|r|Ok(CoExamRow{academic_year:r.get(0)?,semester:r.get(1)?,shift:r.get(2)?,subject_code:r.get(3)?,mid_exam:r.get(4)?,student_count:r.get(5)?,updated_at:r.get(6)?})).map_err(|e|e.to_string())?;
 it.collect::<Result<Vec<_>,_>>().map_err(|e|e.to_string())
}
#[derive(Serialize)]
struct QuestionBankRow{id:i64,curriculum:String,subject_code:String,topic_id:Option<i64>,topic_type:String,question_kind:String,marks:f64,difficulty:String,question:String,answer:String}
#[tauri::command]
fn search_question_bank(app:tauri::AppHandle,curriculum:Option<String>,subject_code:Option<String>,question_kind:Option<String>,search:Option<String>,limit:Option<i64>)->Result<Vec<QuestionBankRow>,String>{
 let(db,_)=open_database(&app)?;
 let needle=search.map(|s|format!("%{}%",s.trim()));
 let take=limit.unwrap_or(200).clamp(1,500);
 let mut st=db.prepare("SELECT id,curriculum,subject_code,topic_id,topic_type,question_kind,marks,difficulty,question,COALESCE(answer,'') FROM question_bank WHERE enabled=1 AND (?1 IS NULL OR curriculum=?1) AND (?2 IS NULL OR subject_code=?2) AND (?3 IS NULL OR question_kind=?3) AND (?4 IS NULL OR question LIKE ?4) ORDER BY subject_code,marks,difficulty,id LIMIT ?5").map_err(|e|e.to_string())?;
 let it=st.query_map(rusqlite::params![curriculum,subject_code,question_kind,needle,take],|r|Ok(QuestionBankRow{id:r.get(0)?,curriculum:r.get(1)?,subject_code:r.get(2)?,topic_id:r.get(3)?,topic_type:r.get(4)?,question_kind:r.get(5)?,marks:r.get(6)?,difficulty:r.get(7)?,question:r.get(8)?,answer:r.get(9)?})).map_err(|e|e.to_string())?;
 it.collect::<Result<Vec<_>,_>>().map_err(|e|e.to_string())
}
#[derive(Serialize)]
struct TimetableRow{curriculum:String,semester:i64,shift:String,day:i64,period:i64,subject_code:String,subject_name:String,staff_id:Option<i64>,staff_name:String,is_lab:bool}
#[tauri::command]
fn list_auto_timetable(app:tauri::AppHandle,curriculum:Option<String>,semester:Option<i64>,shift:Option<String>)->Result<Vec<TimetableRow>,String>{
 let(db,_)=open_database(&app)?;
 let mut st=db.prepare("SELECT curriculum,semester,shift,day,period,COALESCE(subject_code,''),COALESCE(subject_name,''),staff_id,COALESCE(staff_name,''),COALESCE(is_lab,0) FROM auto_timetable WHERE (?1 IS NULL OR curriculum=?1) AND (?2 IS NULL OR semester=?2) AND (?3 IS NULL OR shift=?3) ORDER BY curriculum,semester,shift,day,period").map_err(|e|e.to_string())?;
 let it=st.query_map(rusqlite::params![curriculum,semester,shift],|r|Ok(TimetableRow{curriculum:r.get(0)?,semester:r.get(1)?,shift:r.get(2)?,day:r.get(3)?,period:r.get(4)?,subject_code:r.get(5)?,subject_name:r.get(6)?,staff_id:r.get(7)?,staff_name:r.get(8)?,is_lab:r.get::<_,i64>(9)?!=0})).map_err(|e|e.to_string())?;
 it.collect::<Result<Vec<_>,_>>().map_err(|e|e.to_string())
}
#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![database_overview,get_app_settings,set_database_path,set_app_theme,export_database,import_database,list_admissions,save_admission,list_attendance,save_attendance,list_attendance_roster,add_attendance_student,list_daily_attendance,set_daily_attendance,mark_attendance_day,list_semester_results,list_curriculum_subjects,list_co_exams,search_question_bank,list_auto_timetable])
        .run(tauri::generate_context!())
        .expect("error while running College Management System");
}