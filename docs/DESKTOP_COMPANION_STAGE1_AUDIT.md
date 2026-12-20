# ZENOLITHAI — DESKTOP COMPANION STAGE 1 AUDIT & ARCHITECTURE REPORT

**Project:** ZenolithAI  
**Component:** Desktop companion (Tauri + bundled web UI)  
**Path:** `D:\x141\ZenolithProjects\ZenolithAI\desktop\`, `src-tauri/`  
**Status:** Stages 1–3 complete; Stage 6 constraint enforced

---

## 1. Scope

Audit of the desktop companion implementation covering:
- UI shell (`desktop/index.html`, `desktop/styles.css`, `desktop/main.js`)
- Tauri host (`src-tauri/src/lib.rs`, `src-tauri/src/api.rs`, `src-tauri/tauri.conf.json`)
- Backend API surface used by the desktop (`backend/app/main.py`, `backend/app/notifications.py`, `backend/app/db.py`)
- Guardrails compliance (AGENTS.md, PROJECT_STATE.md, docs/account.md)

---

## 2. Architecture Overview

```
┌─────────────────────────────────────────────────────────────┐
│                    Desktop Window (WebView2)                │
│  ┌─────────────┐  ┌─────────────┐  ┌───────────────────┐   │
│  │   Chat      │  │  System     │  │  Settings         │   │
│  │  (panel)    │  │  (panel)    │  │  (panel)          │   │
│  └─────────────┘  └─────────────┘  └───────────────────┘   │
│  ┌─────────────┐                                              │
│  │ Notifications│                                              │
│  │  (panel)    │                                              │
│  └─────────────┘                                              │
│  ▲ Recovery overlay (full-screen, when services down)        │
│  ▲ Avatar shell (crystalline, fixed-position overlay)        │
└──────────────────┬───────────────────────────────────────────┘
                   │ invoke (Tauri FFI)
┌──────────────────▼───────────────────────────────────────────┐
│              Tauri host (src-tauri, Rust)                    │
│  companion_status, companion_system, companion_chat,         │
│  companion_clear_chat, companion_voice_ptt,                  │
│  companion_recovery_probe, companion_restart_backend,        │
│  companion_ensure_services, companion_show_window,           │
│  companion_intelligence_models,                              │
│  companion_notifications_{list,count,create,mark_read,dismiss}│
└──────────────────┬───────────────────────────────────────────┘
                   │ HTTP (127.0.0.1:8787, bearer token)
┌──────────────────▼───────────────────────────────────────────┐
│              ZenolithAI backend (Python, FastAPI)            │
│  /api/status, /api/system, /api/chat, /api/notifications,    │
│  /api/intelligence/models, etc.                              │
└──────────────────────────────────────────────────────────────┘
```

---

## 3. Stage-by-Stage Status

### Stage 1 — Audit & Architecture Report ✅ (this document)

Retroactive audit of the desktop companion. No file modifications required beyond documentation.

### Stage 2 — Desktop UI Shell ✅

**Complete.** Files:
- `desktop/index.html` — Avatar shell, compact presence orb, recovery overlay, rail nav, chat/system/settings/notifications panels
- `desktop/styles.css` — 694 lines; obsidian/gold/purple crystalline theme; 8 avatar animation keyframes; notification dot; responsive layout
- `desktop/main.js` — 727 lines; element refs, avatar state machine, model mode (HIGH/QUICK), compact presence toggle, notify/clearNotifications, boot flow, recovery polling, nav panel switching
- `src-tauri/src/lib.rs` — 14 Tauri commands registered in `invoke_handler`
- `src-tauri/src/api.rs` — HTTP request helpers to backend API

Validations: `node -c main.js` OK; `cargo check` OK (0.69s dev profile).

### Stage 3 — Notifications ✅

**Complete.** End-to-end notification flow:

**Backend:**
- `notifications` table added to `backend/app/db.py:243` (id, created_at, title, body, kind, severity, read, dismissed, dedup_key, source, data_json)
- `backend/app/notifications.py` — CRUD + dedup (by dedup_key for unread) + cleanup (30-day dismissed)
- 6 API endpoints in `backend/app/main.py`:
  - `GET /api/notifications` — list (unread_only, limit)
  - `POST /api/notifications` — create
  - `POST /api/notifications/mark-read` — mark single read
  - `POST /api/notifications/mark-all-read` — mark all read
  - `POST /api/notifications/dismiss` — dismiss single
  - `GET /api/notifications/count` — unread count
- Tauri commands in `lib.rs` + API functions in `api.rs`: `companion_notifications_{list,count,create,mark_read,dismiss}`

**Desktop UI:**
- Rail notification dot (purple, flashing, shown when `notificationCount > 0`)
- Notifications panel (`panel-notifications`) with list view, unread highlighting, kind/severity badges, mark-read/dismiss actions per item
- `notify()` calls `companion_notifications_create` Tauri command
- `clearNotifications()` calls `companion_notifications_mark_all_read`
- `boot()` fetches unread count and renders notification list
- Nav switch to notifications panel auto-renders list
- Refresh button re-renders list

Tests: `tests/test_notifications.py` — 8 passed (CRUD, dedup, mark-read, mark-all-read, dismiss, unread-only list, cleanup, API endpoints).

### Stage 4–5 — Not formally defined

No stage definitions exist in the codebase for stages 4 or 5. Candidate features not yet implemented:
- Interactive settings panel (currently static display only)
- Notices UI (backend has `/api/notices/dismiss`, `/api/notices/check` but no desktop panel)

### Stage 6 — Auto-Logon / Startup Constraint ✅ (enforced in guardrails)

**Already enforced — no code change needed.**

Guardrails:
- `AGENTS.md:15–17` — ZenolithAI runs under its own standard account; do not log Daelia out, switch her desktop, or replace her signed-in session; automatic sign-in remains **off**
- `PROJECT_STATE.md:19–20` — ZenolithAI runs in the background under its own standard account **without** logging Daelia out, switching her desktop, or replacing her signed-in session; automatic sign-in for ZenolithAI remains **off**
- `docs/account.md:17–19` — Backend, scheduler, frontend run as scheduled tasks for the ZenolithAI account (password logon, least privilege, runs whether logged on or not); only the tray companion runs in Daelia's session; starts when Daelia logs on
- `docs/resume-report.md:13` — `AutoAdminLogon`, `DefaultUserName`, `ForceAutoLogon`, `DefaultPassword` absent; `AutoLogonSID` is Daelia's SID (`...1001`), not ZenolithAI's

Stage 6 (startup/scheduled task integration) must respect these: no auto-sign-in, no session switch, no logon of Daelia. The ZenolithAI account's scheduled tasks start at boot in the background; the tray companion launches in Daelia's session on her logon.

---

## 4. Guardrails Compliance

| Guardrail | Status |
|---|---|
| No auto sign-in (AGENTS.md:17) | ✅ Enforced |
| No log out / session switch of Daelia (AGENTS.md:16) | ✅ Enforced |
| ZenolithAI own standard account (AGENTS.md:15) | ✅ Documented in docs/account.md |
| Approval-gated: services, scheduled tasks, ACLs (AGENTS.md:23–24) | ✅ Not touched |
| No identity/core memory changes without approval (AGENTS.md:22) | ✅ Not touched |
| Additive changes only (notifications table is new, no existing tables modified) | ✅ |

---

## 5. Validation Summary

- `node -c desktop/main.js` — OK (no syntax errors)
- `cargo check` (src-tauri) — OK, 0 dev warnings
- `pytest tests/test_notifications.py` — 8/8 passed
- `pytest tests/test_self_state.py` — 8/8 passed
- CSS brace balance — 140/140 OK (previously verified)

---

## 6. Remaining Work (post-stage-completion)

1. **Stage 1 audit report** — this document (complete)
2. **Settings panel interactivity** — currently static; could be wired to backend settings endpoints
3. **Notices panel** — backend has `/api/notices/*` endpoints but no desktop UI
4. **Hardware feasibility table** — measured peak memory for teacher/student inference not yet produced
5. **Final ZP-36 report** — 11 deliverables not yet compiled
