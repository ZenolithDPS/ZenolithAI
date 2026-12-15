# Resume report

Audit date: 2026-12-13. Read-only except for this report and later project-code edits. No administrator action, permission change, profile deletion, or service registration was performed.

## Account and session

| Check | Evidence |
|---|---|
| Account ZenolithAI | Enabled. SID `S-1-5-21-753463051-200629888-41630664-1005`. |
| Groups | In Users. Not in Administrators. |
| Profile | `C:\Users\ZenolithAI` exists. `NTUSER.DAT` exists. ProfileList State is 4 (new local profile, not the temporary-profile flag 256). |
| Interactive session | `daeliacyberpunk` is the only session, console session 1, active. ZenolithAI is not signed in. |
| Automatic sign-in | `AutoAdminLogon`, `DefaultUserName`, `ForceAutoLogon`, and `DefaultPassword` are absent. `AutoLogonSID` is `...1001`, which is `C:\Users\DaeliaCyberPunk`, not ZenolithAI. Last logged-on user is `.\DaeliaCyberPunk`. |

## Profile inventory

Top-level real folders: AppData, Desktop, Documents, Downloads, Favorites, Links, Music, Pictures, Saved Games, Videos.

Documents was written at 19:56 on 2026-12-13. Its only contents are the Windows junctions My Music, My Pictures, and My Videos. No personal files. It stays untouched until a later approved plan.

Favorites, Links, and Saved Games are empty. 3D Objects, Searches, Contacts, and OneDrive are absent. Compatibility junctions (Application Data, Cookies, Local Settings, My Documents, NetHood, PrintHood, Recent, SendTo, Start Menu, Templates) are present, hidden, and system. They are not removal candidates.

AppData\Local contains Microsoft, Temp, and an empty ZenolithAI directory. AppData\Roaming contains Microsoft. No LocalLow folder yet.

Profile root ACL grants SYSTEM, Administrators, ZenolithAI, and DaeliaCyberPunk full control. The unelevated token cannot read `AppData\Local\ZenolithAI` (access denied). That directory is empty.

## Runtime

| Component | Class | Evidence |
|---|---|---|
| Dev API on 127.0.0.1:8787 | Working, wrong account | python PID 17720, started 19:27 as the interactive user, not as ZenolithAI. Left running. |
| Vite on 127.0.0.1:5173 | Working, dev only | node PID 10024, same start time. Left running. |
| Scheduled tasks | Not started | No `\ZenolithAI\` tasks. |
| WSL for ZenolithAI | Not started | This Windows user has Ubuntu and docker-desktop, both stopped, WSL2. Those distros are not ZenolithAI's. |
| Model weights | Not started | No checkpoint, tokenizer, or adapter files. |
| Git | Not started | `D:\x141\ZenolithProjects\ZenolithAI` is not a git repository. |
| Pytest | Working | 57 passed on this audit. |

## Project code

Working: pattern-decision, local chat, SQLite memory, reminders, plans, study, music, health, file policy, voice queue, cron scheduler, service guard, tray protocol, account plan, and the web UI.

Incomplete: model card, sentience form, Dæo relationship record, knowledge retrieval, domain corpora, vault enforcement, evaluation thresholds, presence, Game Focus, Dream mode, sub-agents, skills, Moltbook, phone access, and GPU quantization measurements.

Unsafe to rerun: `services/account/install.ps1` grants `SeBatchLogonRight` with LSA access `0x00000800 | 0x00000008` (`POLICY_TRUST_ADMIN`), which Windows denied. The existing-account branch also replaces the password and prints it. Do not run that script again until those lines are corrected. This audit does not run it.

Duplicated design, not duplicated processes: `services/supervisor.py` starts backend, frontend, and scheduler together, while `run-backend.cmd`, `run-scheduler.cmd`, and `run-frontend.cmd` start them separately. Registering both would double-bind ports and double-fire jobs. Tasks are not registered, so this is latent.

## Progress after the audit

Project code now keeps long-term personal notes as proposals for Dæo. Direct writes to identity, model files, and training-data originals are refused by the API. Knowledge search returns a short sourced excerpt. Tests: 69 passed. Windows permissions for those folders are still not applied. That waits for approval.

## Milestone order

1. Identity, model card, and tests that do not need administrator rights.
2. Canonical storage map and proposal rules in the API, still without changing the Windows profile.
3. Evaluation suite and flaw log. Thresholds wait for approval before the goal can be called complete.
4. Administrator setup, profile customization, WSL, and ACLs only after a separate approval of the exact changes.
