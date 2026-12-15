# ZenolithAI — File Map

Updated: 2026-12-15 (America/New_York)  
Root: `D:\x141\ZenolithProjects\ZenolithAI`

## Control / root

| Path | Role |
|---|---|
| `README.md` | Run/test overview (Tauri first; :5173 fallback) |
| `docs/LAUNCH.md` | **One clear launch path** — Tauri primary; forbid `:60476` / `:1420` |
| `PROJECT_STATE.md` | Verified state (this recovery slice) |
| `FILE_MAP.md` | This map |
| `AGENTS.md` | Agent guardrails |
| `CHANGELOG.md` | Slice changelog |
| `.gitignore` | Ignore rules for proposed first commit |
| `.git/` | Repo present; **0 commits** |

## Backend

| Path | Role |
|---|---|
| `backend/app/main.py` | FastAPI entry |
| `backend/app/companion.py` | Companion chat path |
| `backend/app/vault.py` | Store class prefixes |
| `backend/app/identity.py` | Identity module (approval-gated changes) |
| `backend/app/evaluation.py` | Evaluation code (no top-level `evaluation/` dir) |
| `backend/app/training_wave*.py` | Embedded dataset examples (waves 2–14) |
| `backend/app/gpu_probe.json` | Measured **8B Q4_K_M**; no 15B weights |
| `backend/app/training_env_report.json` | `checkpoint_downloaded: false`, `training_started: false` |
| `backend/tests/` | pytest suite (18 modules) |
| `backend/scripts/` | Wave builders / WSL train-env verify |
| `backend/data/` | Runtime data (gitignored) |
| `backend/pytest.ini` | Pytest config |
| `backend/requirements.txt` | Python deps |

## Desktop body (Tauri) — primary launch

| Path | Role |
|---|---|
| `desktop/` | Bundled chat UI + recovery overlay (`frontendDist`) |
| `src-tauri/` | `zenolith-desktop` shell (tray, Ctrl+Shift+Space, wake/recovery) |
| `src-tauri/target/debug/zenolith-desktop.exe` | Debug body (~17 MB); loads `tauri://localhost` |

## Web fallback

| Path | Role |
|---|---|
| `frontend/src/App.jsx` | Vite UI at http://127.0.0.1:5173/ |
| `frontend/vite.config.js` | Vite config |
| `frontend/package.json` | npm manifest |
| `frontend/dist/` | Generated build (gitignored) |
| `frontend/node_modules/` | Generated (gitignored) |

**Dead / forbidden:** `http://localhost:60476/` (Cursor preview), old Tauri `devUrl` `:1420`.

## Services / skills / docs

| Path | Role |
|---|---|
| `services/tray.py` | Tray companion |
| `services/supervisor.py` | Supervisor |
| `services/worker.py` | Worker |
| `services/account/*.ps1` | Account install/disable/backup (approval-gated) |
| `skills/local-*` | Ten local skill packs |
| `docs/account.md` | Account docs |
| `docs/resume-report.md` | In-tree resume (may lag Project Library) |
| `backups/winlogon-read.txt` | Snapshot note |

## Absent top-level directories

`training/`, `dataset/`, `corpus/`, `evaluation/`, `checkpoints/` — **not present**.

## Generated / opaque (do not treat as source of truth)

- `.venv/`, `unsloth_compiled_cache/`, `__pycache__/`, `.pytest_cache/`
- `C:\Users\ZenolithAI\AppData\Local\ZenolithAI` — **opaque**; do not list or change
