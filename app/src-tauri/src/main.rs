mod media;
use serde_json::Value;
use std::{
    env, fs,
    io::Write,
    os::unix::fs::PermissionsExt,
    path::{Path, PathBuf},
    process::{Command, Stdio},
    sync::OnceLock,
};
use tauri::{
    menu::{Menu, MenuItem},
    tray::TrayIconBuilder,
    Emitter, Manager,
};

fn home() -> PathBuf {
    PathBuf::from(env::var_os("HOME").unwrap_or_default())
}

fn expand(value: &Path) -> PathBuf {
    match value.strip_prefix("~") {
        Ok(rest) => home().join(rest),
        Err(_) => value.to_owned(),
    }
}

fn engine() -> PathBuf {
    env::var_os("FROGIUS_CLIPS_ENGINE")
        .filter(|s| !s.is_empty())
        .map(|s| expand(Path::new(&s)))
        .unwrap_or_else(|| Path::new(env!("CARGO_MANIFEST_DIR")).join("../../engine"))
}

fn config_path() -> PathBuf {
    if let Some(path) = env::var_os("FROGIUS_CLIPS_CONFIG").filter(|s| !s.is_empty()) {
        return expand(Path::new(&path));
    }
    env::var_os("XDG_CONFIG_HOME")
        .filter(|s| !s.is_empty())
        .map(PathBuf::from)
        .unwrap_or_else(|| home().join(".config"))
        .join("frogius-clips/config.json")
}

fn read_json(path: &Path) -> Value {
    fs::read(path)
        .ok()
        .and_then(|b| serde_json::from_slice(&b).ok())
        .unwrap_or(Value::Null)
}

fn configured_path(value: &str) -> PathBuf {
    engine().join("..").join(expand(Path::new(value)))
}

fn python(root: &Path) -> PathBuf {
    if let Some(path) = read_json(&config_path())["python"]
        .as_str()
        .filter(|s| !s.is_empty())
    {
        return configured_path(path);
    }
    [".venv/bin/python", ".local/venv/bin/python"]
        .into_iter()
        .map(|name| root.join(name))
        .find(|path| {
            path.metadata()
                .is_ok_and(|m| m.is_file() && m.permissions().mode() & 0o111 != 0)
        })
        .unwrap_or_else(|| "python3".into())
}

fn polish() -> bool {
    read_json(&config_path())["language"] == "pl"
}

fn message(en: &'static str, pl: &'static str) -> &'static str {
    if polish() {
        pl
    } else {
        en
    }
}

fn tray_labels(pl: bool) -> [&'static str; 3] {
    if pl {
        ["Otwórz Frogius Gaming Clip", "Ostatni klip", "Zakończ"]
    } else {
        ["Open Frogius Gaming Clip", "Latest clip", "Quit"]
    }
}

// Linux trays keep the original menu. Update the three items in place.
struct TrayItems([MenuItem<tauri::Wry>; 3]);

#[tauri::command]
fn set_tray_language(
    items: tauri::State<'_, TrayItems>,
    language: Option<String>,
) -> Result<(), String> {
    let pl = language.map_or_else(polish, |lang| lang == "pl");
    for (item, text) in items.0.iter().zip(tray_labels(pl)) {
        item.set_text(text).map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[tauri::command]
async fn studio(request: Value) -> Result<Value, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let root = engine();
        let mut child = Command::new(python(&root))
            .arg(root.join("studio.py"))
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()
            .map_err(|e| e.to_string())?;
        child
            .stdin
            .take()
            .unwrap()
            .write_all(request.to_string().as_bytes())
            .map_err(|e| e.to_string())?;
        let out = child.wait_with_output().map_err(|e| e.to_string())?;
        let data: Value = serde_json::from_slice(&out.stdout)
            .map_err(|_| message("Editor process failed", "Błąd procesu edytora").to_string())?;
        if let Some(error) = data["error"].as_str() {
            return Err(error.to_owned());
        }
        Ok(data)
    })
    .await
    .map_err(|e| e.to_string())?
}
#[tauri::command]
fn startup() -> String {
    std::env::args().nth(1).unwrap_or_default()
}
#[tauri::command]
fn probe(app: tauri::AppHandle, result: String) {
    if startup() == "--check-preview" {
        eprintln!("Preview: {result}");
        app.exit(if result == "ok" { 0 } else { 1 })
    }
}
fn show(app: &tauri::AppHandle, action: &str) {
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.show();
        let _ = w.unminimize();
        let _ = w.set_focus();
        let _ = w.emit("shortcut", action);
    }
}
fn library() -> PathBuf {
    let path = config_path();
    let mut cfg = read_json(&path);
    if cfg["output"].as_str().is_none() {
        cfg = read_json(&path.with_file_name("library.json"));
    }
    if let Some(output) = cfg["output"].as_str() {
        return configured_path(output);
    }
    static DEFAULT: OnceLock<PathBuf> = OnceLock::new();
    DEFAULT
        .get_or_init(|| {
            Command::new("xdg-user-dir")
                .arg("VIDEOS")
                .output()
                .ok()
                .filter(|out| out.status.success())
                .map(|out| PathBuf::from(String::from_utf8_lossy(&out.stdout).trim()))
                .filter(|dir| dir.is_absolute())
                .unwrap_or_else(|| home().join("Videos"))
                .join("FrogiusClips")
        })
        .clone()
}
// Snapshot of the clip folders: a finished clip appears as a renamed folder, an edit changes a folder's mtime.
fn snapshot() -> Vec<(std::ffi::OsString, Option<std::time::SystemTime>)> {
    let root = library();
    let mut entries: Vec<_> = std::fs::read_dir(&root)
        .into_iter()
        .flatten()
        .flatten()
        // Studio holds the editor's own cache, tmp… a clip still rendering, dotfiles the timer's markers.
        .filter(|e| {
            let name = e.file_name().to_string_lossy().into_owned();
            name != "Studio"
                && !name.starts_with('.')
                && !(name.starts_with("tmp") && !name.contains('-'))
        })
        .map(|e| (e.file_name(), e.metadata().and_then(|m| m.modified()).ok()))
        .collect();
    entries.push((root.into_os_string(), None));
    entries.sort();
    entries
}
fn watch(app: tauri::AppHandle) {
    std::thread::spawn(move || {
        let mut last = snapshot();
        loop {
            std::thread::sleep(std::time::Duration::from_secs(1));
            let now = snapshot();
            if now != last {
                last = now;
                let _ = app.emit("library", ());
            }
        }
    });
}
fn main() {
    std::env::set_var(
        "GST_PLUGIN_FEATURE_RANK",
        "avdec_h264:512,vah264dec:0,vah264lpdec:0",
    );
    let mut builder = tauri::Builder::default().manage(media::Media::start());
    if startup() != "--check-preview" {
        builder = builder.plugin(tauri_plugin_single_instance::init(|app, args, _| {
            show(app, args.get(1).map(String::as_str).unwrap_or(""))
        }));
    }
    builder
        .invoke_handler(tauri::generate_handler![
            studio,
            set_tray_language,
            startup,
            probe,
            media::preview
        ])
        .setup(|app| {
            app.get_webview_window("main")
                .unwrap()
                .set_icon(app.default_window_icon().unwrap().clone())?;
            let [open, latest, quit] = tray_labels(polish());
            let items = [
                MenuItem::with_id(app, "show", open, true, None::<&str>)?,
                MenuItem::with_id(app, "--latest", latest, true, None::<&str>)?,
                MenuItem::with_id(app, "quit", quit, true, None::<&str>)?,
            ];
            let menu = Menu::with_items(app, &[&items[0], &items[1], &items[2]])?;
            app.manage(TrayItems(items));
            TrayIconBuilder::new()
                .icon(app.default_window_icon().unwrap().clone())
                .menu(&menu)
                .tooltip("Frogius Gaming Clip")
                .on_menu_event(|app, event| match event.id().as_ref() {
                    "quit" => app.exit(0),
                    id => show(app, id),
                })
                .build(app)?;
            watch(app.handle().clone());
            Ok(())
        })
        .on_window_event(|w, e| {
            if let tauri::WindowEvent::CloseRequested { api, .. } = e {
                api.prevent_close();
                let _ = w.hide();
            }
        })
        .run(tauri::generate_context!())
        .expect("Frogius Gaming Clip")
}
