mod api;

use tauri::{
    menu::{Menu, MenuItem},
    tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent},
    AppHandle, Manager,
};
use tauri_plugin_global_shortcut::{Code, GlobalShortcutExt, Modifiers, Shortcut, ShortcutState};

#[tauri::command]
fn companion_status() -> Result<serde_json::Value, String> {
    api::get_status()
}

#[tauri::command]
fn companion_bootstrap() -> Result<serde_json::Value, String> {
    api::get_bootstrap()
}

#[tauri::command]
fn companion_system() -> Result<serde_json::Value, String> {
    api::system_snapshot()
}

#[tauri::command]
fn companion_clear_chat() -> Result<serde_json::Value, String> {
    api::clear_chat()
}

#[tauri::command]
fn companion_chat(message: String) -> Result<serde_json::Value, String> {
    api::send_chat(&message)
}

#[tauri::command]
fn companion_voice_ptt() -> Result<serde_json::Value, String> {
    // Short poll: without the Python tray, stay fail-closed and never open the mic here.
    api::voice_ptt_probe(2500)
}

#[tauri::command]
fn companion_recovery_probe() -> Result<serde_json::Value, String> {
    api::recovery_probe()
}

#[tauri::command]
fn companion_restart_backend() -> Result<serde_json::Value, String> {
    api::restart_local_backend()
}

#[tauri::command]
fn companion_ensure_services() -> Result<serde_json::Value, String> {
    api::ensure_local_services()
}

fn show_chat_window(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
    }
}

fn setup_tray(app: &AppHandle) -> tauri::Result<()> {
    let show = MenuItem::with_id(app, "show", "Open chat", true, None::<&str>)?;
    let hide = MenuItem::with_id(app, "hide", "Hide chat", true, None::<&str>)?;
    let quit = MenuItem::with_id(app, "quit", "Quit Zenolith UI", true, None::<&str>)?;
    let menu = Menu::with_items(app, &[&show, &hide, &quit])?;

    let icon = app
        .default_window_icon()
        .cloned()
        .ok_or_else(|| tauri::Error::FailedToReceiveMessage)?;

    let _tray = TrayIconBuilder::new()
        .icon(icon)
        .menu(&menu)
        .tooltip("ZenolithAI — local companion")
        .on_menu_event(|app, event| match event.id.as_ref() {
            "show" => show_chat_window(app),
            "hide" => {
                if let Some(window) = app.get_webview_window("main") {
                    let _ = window.hide();
                }
            }
            "quit" => {
                app.exit(0);
            }
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                show_chat_window(tray.app_handle());
            }
        })
        .build(app)?;
    Ok(())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let args: Vec<String> = std::env::args().collect();
    if args.iter().any(|a| a == "--smoke-full") {
        match api::run_smoke_full() {
            Ok(value) => {
                println!("{}", serde_json::to_string_pretty(&value).unwrap_or_default());
                std::process::exit(0);
            }
            Err(err) => {
                eprintln!("smoke-full failed: {err}");
                std::process::exit(1);
            }
        }
    }
    if args.iter().any(|a| a == "--smoke-voice") {
        match api::run_smoke_voice() {
            Ok(value) => {
                let ok = value.get("ok").and_then(|v| v.as_bool()).unwrap_or(false);
                println!("{}", serde_json::to_string_pretty(&value).unwrap_or_default());
                std::process::exit(if ok { 0 } else { 1 });
            }
            Err(err) => {
                eprintln!("smoke-voice failed: {err}");
                std::process::exit(1);
            }
        }
    }
    if args.iter().any(|a| a == "--smoke-capability") {
        match api::run_smoke_capability() {
            Ok(value) => {
                let ok = value.get("ok").and_then(|v| v.as_bool()).unwrap_or(false);
                println!("{}", serde_json::to_string_pretty(&value).unwrap_or_default());
                std::process::exit(if ok { 0 } else { 1 });
            }
            Err(err) => {
                eprintln!("smoke-capability failed: {err}");
                std::process::exit(1);
            }
        }
    }
    if args.iter().any(|a| a == "--smoke") {
        match api::run_smoke() {
            Ok(value) => {
                println!("{}", serde_json::to_string_pretty(&value).unwrap_or_default());
                std::process::exit(0);
            }
            Err(err) => {
                eprintln!("smoke failed: {err}");
                std::process::exit(1);
            }
        }
    }

    let open_chat = Shortcut::new(Some(Modifiers::CONTROL | Modifiers::SHIFT), Code::Space);

    tauri::Builder::default()
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(|app, shortcut, event| {
                    if event.state == ShortcutState::Pressed
                        && shortcut.matches(Modifiers::CONTROL | Modifiers::SHIFT, Code::Space)
                    {
                        show_chat_window(app);
                    }
                })
                .build(),
        )
        .invoke_handler(tauri::generate_handler![
            companion_status,
            companion_bootstrap,
            companion_system,
            companion_clear_chat,
            companion_chat,
            companion_voice_ptt,
            companion_recovery_probe,
            companion_restart_backend,
            companion_ensure_services
        ])
        .setup(move |app| {
            // Best-effort: if :8787 is down, start the project API under this session.
            // Never touches Windows services/tasks or ZenolithAI AppData.
            if let Err(err) = api::ensure_local_services() {
                eprintln!("local service ensure skipped: {err}");
            }
            setup_tray(app.handle())?;
            if let Err(err) = app.global_shortcut().register(open_chat) {
                eprintln!("open-chat hotkey not registered: {err}");
            }
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("error while running Zenolith desktop");
}
