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

#[tauri::command]
fn companion_show_window(app: AppHandle) -> Result<(), String> {
    show_chat_window(&app);
    Ok(())
}

#[tauri::command]
fn companion_intelligence_models() -> Result<serde_json::Value, String> {
    api::intelligence_models()
}

#[tauri::command]
fn companion_notifications_list() -> Result<serde_json::Value, String> {
    api::notifications_list()
}

#[tauri::command]
fn companion_notifications_count() -> Result<serde_json::Value, String> {
    api::notifications_count()
}

#[tauri::command]
fn companion_notifications_create(title: String, body: String, kind: String, severity: String) -> Result<serde_json::Value, String> {
    api::notifications_create(&title, &body, &kind, &severity)
}

#[tauri::command]
fn companion_notifications_mark_read(notification_id: u64) -> Result<serde_json::Value, String> {
    api::notifications_mark_read(notification_id)
}

#[tauri::command]
fn companion_notifications_dismiss(notification_id: u64) -> Result<serde_json::Value, String> {
    api::notifications_dismiss(notification_id)
}

// --- Autonomy supervisor commands ---

#[tauri::command]
fn companion_autonomy_create_task(
    objective: String,
    reason: String,
    expected_result: String,
    required_capabilities: String,
    resource_requirements: String,
    permission_level: i64,
    dedup_key: Option<String>,
    source: Option<String>,
) -> Result<serde_json::Value, String> {
    api::autonomy_create_task(
        &objective, &reason, &expected_result,
        &required_capabilities, &resource_requirements,
        permission_level, dedup_key.as_deref(), source.as_deref(),
    )
}

#[tauri::command]
fn companion_autonomy_list_tasks(
    status: Option<String>,
    permission_level: Option<i64>,
    limit: Option<i64>,
) -> Result<serde_json::Value, String> {
    api::autonomy_list_tasks(status.as_deref(), permission_level, limit)
}

#[tauri::command]
fn companion_autonomy_get_task(task_id: u64) -> Result<serde_json::Value, String> {
    api::autonomy_get_task(task_id)
}

#[tauri::command]
fn companion_autonomy_update_task(
    task_id: u64,
    status: Option<String>,
    result: Option<String>,
    verification_evidence: Option<String>,
    approved_by: Option<String>,
    approved_at: Option<String>,
    executed_at: Option<String>,
    completed_at: Option<String>,
) -> Result<serde_json::Value, String> {
    api::autonomy_update_task(
        task_id, status.as_deref(), result.as_deref(),
        verification_evidence.as_deref(), approved_by.as_deref(),
        approved_at.as_deref(), executed_at.as_deref(), completed_at.as_deref(),
    )
}

#[tauri::command]
fn companion_autonomy_cancel_task(task_id: u64) -> Result<serde_json::Value, String> {
    api::autonomy_cancel_task(task_id)
}

#[tauri::command]
fn companion_autonomy_execute_task(
    task_id: u64,
    mode: String,
    quiet_hours: bool,
) -> Result<serde_json::Value, String> {
    api::autonomy_execute_task(task_id, &mode, quiet_hours)
}

#[tauri::command]
fn companion_autonomy_permission_check(
    action_name: String,
    permission_level: i64,
    mode: String,
    quiet_hours: bool,
) -> Result<serde_json::Value, String> {
    api::autonomy_permission_check(&action_name, permission_level, &mode, quiet_hours)
}

#[tauri::command]
fn companion_autonomy_create_proposal(
    problem_description: String,
    affected_subsystem: String,
    proposed_change: String,
    expected_benefit: String,
    verification_procedure: String,
    rollback_procedure: String,
    supporting_evidence: Option<String>,
    potential_regressions: Option<String>,
    required_permissions: Option<String>,
    proposal_id: Option<String>,
) -> Result<serde_json::Value, String> {
    api::autonomy_create_proposal(
        &problem_description, &affected_subsystem, &proposed_change,
        &expected_benefit, &verification_procedure, &rollback_procedure,
        supporting_evidence.as_deref(), potential_regressions.as_deref(),
        required_permissions.as_deref(), proposal_id.as_deref(),
    )
}

#[tauri::command]
fn companion_autonomy_list_proposals(
    status: Option<String>,
    limit: Option<i64>,
) -> Result<serde_json::Value, String> {
    api::autonomy_list_proposals(status.as_deref(), limit)
}

#[tauri::command]
fn companion_autonomy_decide_proposal(
    proposal_id: String,
    decision: String,
    decided_by: String,
) -> Result<serde_json::Value, String> {
    api::autonomy_decide_proposal(&proposal_id, &decision, &decided_by)
}

#[tauri::command]
fn companion_autonomy_record_cycle(
    wake_reason: String,
    attended: String,
    skipped: String,
    focus: String,
    phase: String,
    action_kind: String,
    goal_origin: String,
    evidence_fingerprint: String,
    state_fingerprint: String,
    outcome: String,
    useful: i64,
    repeated_without_evidence: i64,
    needs_approval: i64,
    approval_kind: String,
    explanation: String,
    detail: Option<String>,
) -> Result<serde_json::Value, String> {
    api::autonomy_record_cycle(
        &wake_reason, &attended, &skipped, &focus, &phase, &action_kind,
        &goal_origin, &evidence_fingerprint, &state_fingerprint, &outcome,
        useful, repeated_without_evidence, needs_approval,
        &approval_kind, &explanation, detail.as_deref(),
    )
}

#[tauri::command]
fn companion_autonomy_list_cycles(limit: Option<i64>) -> Result<serde_json::Value, String> {
    api::autonomy_list_cycles(limit)
}

#[tauri::command]
fn companion_autonomy_notify(
    title: String,
    body: String,
    dedup_key: Option<String>,
    severity: String,
) -> Result<serde_json::Value, String> {
    api::autonomy_notify(&title, &body, dedup_key.as_deref(), &severity)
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
            companion_ensure_services,
            companion_show_window,
            companion_intelligence_models,
            companion_notifications_list,
            companion_notifications_count,
            companion_notifications_create,
            companion_notifications_mark_read,
            companion_notifications_dismiss,
            companion_autonomy_create_task,
            companion_autonomy_list_tasks,
            companion_autonomy_get_task,
            companion_autonomy_update_task,
            companion_autonomy_cancel_task,
            companion_autonomy_execute_task,
            companion_autonomy_permission_check,
            companion_autonomy_create_proposal,
            companion_autonomy_list_proposals,
            companion_autonomy_decide_proposal,
            companion_autonomy_record_cycle,
            companion_autonomy_list_cycles,
            companion_autonomy_notify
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
