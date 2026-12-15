# Hardening & consolidation result

**Completed:** 2026-12-15 ~4:50pm America/New_York  
**Tree:** `D:\x141\ZenolithProjects\ZenolithAI`  
**Worker:** hardening (desktop/Tauri/docs); greeting re-fix `bc-54d6bb3e` owns `runtime_grounding.py` / `companion.py` identity paths and `:8787` restarts — this pass did not edit those or restart the API.

---

## Root cause — Tauri ERR_CONNECTION_REFUSED

**Stale Tauri `devUrl` `http://127.0.0.1:1420`**, not Cursor preview `:60476`.

Debug `zenolith-desktop` previously loaded WebView from `:1420` with nothing listening → Edge ERR_CONNECTION_REFUSED. Ambient `:60476` can still listen on this PC but is **not** what the binary uses.

**Fix (already in tree + re-verified):** `tauri.conf.json` has no `devUrl`; `frontendDist: ../desktop` → `tauri://localhost`. Rebuilt exe: `tauri://localhost` present; `http://127.0.0.1:1420` and `localhost:60476` absent.

---

## Files changed (this hardening pass)

| Path | Change |
|------|--------|
| `desktop/main.js` | Recovery overlay auto-poll every 8s while services down |
| `docs/LAUNCH.md` | **One** launch path — Tauri first; `:5173` fallback; ban `:60476` / `:1420` |
| `README.md` | Run section → Tauri first + dead-address ban |
| `FILE_MAP.md` | Desktop/Tauri primary + launch map + forbidden ports |
| Store `docs/flaw-report.md` | F2/F6/F11 stay **partial**; add F15–F18 |
| Store `docs/hardening-consolidation-result.md` | This report |

**Not edited (coordination):** `backend/app/runtime_grounding.py`, `backend/app/companion.py`.

---

## Tests / smoke (exact)

| Check | Result |
|-------|--------|
| `pytest backend/tests/test_capability_architecture_routing.py` | **7 passed** (~0.93s) |
| Earlier this session: capability + identity grounding focused | **52 passed** (~1.27s) |
| `zenolith-desktop.exe --smoke` | **ok=True**, suite `first-slice`, `token_value_exposed=false` |
| `zenolith-desktop.exe --smoke-capability` | **ok=True**, suite `capability-architecture`, no source dump |
| Ports | `:8787` listen, `:5173` listen, `:11434` listen, `:1420` down, `:60476` ambient Cursor (unused) |
| `ollama list` | `zenolith:latest` present (no pull) |

Controlled backend-down recovery UI **not** force-broken while greeting worker owns `:8787`.

---

## Service health / wake order

1. **Ollama** (optional for model replies; Tauri does **not** pull models)  
2. **Local API** `127.0.0.1:8787` — Tauri `ensure_local_services` starts under Daelia session only if down  
3. **Tauri shell** loads bundled `desktop/` (`tauri://localhost`)  
4. Optional web fallback **Vite** `http://127.0.0.1:5173/`  
5. If API stays down → Zenolith recovery overlay (failed services, restart, logs, health) + 8s auto-poll — not raw Edge refuse page  

Bind remains localhost. No Windows service/task/ACL apply.

---

## Capability routing (verify-only)

Architecture-tier replies for file touch / independent programming / no-Cursor / app-services / sub-agents-skills. Live smoke preview: “Measured right now…”, `bad_source_dump: false`. No regression introduced by this pass.

---

## Retrieval cleanup

Provenance/source dumps stay gated to explicit source asks (`full_provenance` / `is_source_provenance_ask`). Capability path skips knowledge cards. Ordinary chat should not paste raw study metadata — verify-only here; no classifier edits while greeting worker live.

---

## Project cleanup / Git / backup

- Launch docs consolidated; dead preview banned in README + `docs/LAUNCH.md` + FILE_MAP.  
- **First Git commit: blocked** — repo still **0 commits**; Daelia approval required; tree full of untracked `.pytest-*.txt` noise; shared tree also hosts greeting-worker branch `cursor/greeting-identity-dump-fix-0e73`. Secret pattern scan on source extensions: **0 hits**; `api.token` not in tree (lives under ProgramData).  
- Backup path exists: `services/account/backup.ps1` → copies ProgramData + opaque ZenolithAI AppData roots only (`docs/account.md`). Restore verification still plan-only (flaw report untested).

---

## Corpus / training blockers (no train)

From `training_milestones.report()`:

| Metric | Value |
|--------|-------|
| `training_started` | **false** |
| Ledger `approved_training_examples` | 3831 |
| `held_out.count` | 1161 (ready band; `used_for_training: false`) |
| `ready_for_10000` | **false** |
| `dataset_readiness.blocked` | **true** |
| Trained weights / LoRA | **none** |

Blockers before baseline + first training: governed HQ quality / F8 staging honesty vs ledger labels, music-production exclusion hygiene, seed-sheet paths missing on disk, Daelia row-level approval, held-out separation preserved, baseline measurement, **explicit Daelia train approval**. No LoRA/weight training in this pass.

---

## Brain-activity prep (ZP-20)

Design remains **adaptive cycles**, not repetitive cognitive cron (`brain_activity.py` header + first-slice docs). Rest valid; anti-repetition; approval boundaries; no sentience claim. Autonomy not expanded this pass. ZP-21 parked.

---

## Flaw report status

| ID | Status |
|----|--------|
| F2 / F6 / F11 | **Partial** (pattern gates, not trained) |
| F12–F14 | Fixed (live) |
| F15 Tauri `:1420` refuse | **Fixed (measured)** |
| F16 capability Source dump | **Fixed (verify-only)** |
| F17 dead `:60476` | **Mitigated** (docs + binary; ambient port may remain) |
| F18 wake/recovery | **Partial** (code live; force-down UI deferred) |

---

## Storage footprint (approx walk)

| Path | Size |
|------|------|
| Project tree walk | ~3.9 GB (includes build artifacts / caches) |
| `src-tauri/target/debug` walk | large (Rust target) |
| `zenolith-desktop.exe` | ~17.4 MB |
| `desktop/` | small source UI |
| `backend/` | ~9.8 MB |
| ProgramData ZenolithAI | `api.token` only (listed names; value never printed) |
| ZenolithAI AppData | opaque — not listed |

---

## Confirmations (did **not** occur)

- No cloud / second model  
- No model or embedding pulls  
- No LoRA / weight training  
- No bearer / secret printing or commit of `api.token`  
- No dependence on `localhost:60476` as a Zenolith address  
- No unapproved Windows service/task/ACL/firewall/AutoAdminLogon apply  
- No `:8787` restart by this worker (greeting worker may have reloaded; PID observed later as 728)  
- No AGI / sentience claim  
