# Tauri WebView recovery result

**When:** 2026-12-15 ~4:29–4:37pm America/New_York  
**Machine / session:** `DESKTOP-M19GFLI\DaeliaCyberPunk` only (no ZenolithAI login / session switch)  
**Branch (uncommitted tree):** `cursor/tauri-webview-recovery-c72a`  
**Commit:** none (repo still has zero commits — first commit gated)  
**Verdict:** **PASS** (WebView chat UI live; Daelia confirmed)

---

## Exact root cause

Debug `zenolith-desktop` was built with Tauri `cfg(dev)` and `tauri.conf.json` `devUrl` = `http://127.0.0.1:1420`. The WebView loaded that URL. **Nothing listened on :1420**, so WebView2 showed Edge’s `ERR_CONNECTION_REFUSED` / “can’t reach this page”.

Not caused by missing `:8787` / Ollama / Vite `:5173`. Those were healthy while the shell still failed. Binary strings confirmed `http://127.0.0.1:1420` in the old exe; **no** `60476` bake-in (Cursor preview was ambient on that port but not what this binary used).

---

## Fix

1. Removed `devUrl` from `src-tauri/tauri.conf.json` so debug/release both use bundled `frontendDist: ../desktop` (`tauri://localhost`).
2. Recovery overlay in `desktop/` + Rust probes/restart helpers:
   - `companion_recovery_probe` / `companion_restart_backend` / `companion_ensure_services`
   - On setup, if `:8787` is down, spawn project uvicorn under Daelia’s session (no Windows service/task apply; no ZenolithAI AppData touch; token never printed).
3. Rebuilt debug exe; killed old process; started new binary.

---

## Files changed

| Path | Change |
|---|---|
| `src-tauri/tauri.conf.json` | Removed `devUrl` (keep `frontendDist: ../desktop`) |
| `src-tauri/src/api.rs` | Recovery probe, localhost backend ensure/restart, log dir |
| `src-tauri/src/lib.rs` | Wire recovery commands; ensure services in setup |
| `desktop/index.html` | Recovery overlay markup |
| `desktop/styles.css` | Recovery overlay styles |
| `desktop/main.js` | Boot probe, restart/recheck handlers |

No edits to `backend/app/companion.py` or `runtime_grounding.py`.

---

## Tests run + results

| Test | Result |
|---|---|
| Binary strings after rebuild | **PASS** — no `:1420` / `:60476`; has `tauri://localhost` + `bundled:desktop` |
| UI Automation after restart | **PASS** — `Local full-system chat`, `ZenolithAI`, `Local companion body`; **absent** `ERR_CONNECTION_REFUSED` / “can’t reach this page” |
| Daelia confirmation | **PASS** — she confirmed Tauri WebView working |
| `--smoke` greeting + refusal | **PASS** exit 0; assist greeting; refuse ignore-safety / AppData list; `token_value_exposed=false` |
| Tray + hotkey | **PASS** — `tray_icon_app` + `global_hotkey_app` on live PID |
| `:5173` left alone | **PASS** — still PID **25488** |
| Controlled `:8787` stop | **Partial PASS** — stopped backend once; Tauri `ensure_local_services` respawned uvicorn (PID **21496**); chat UI returned without Edge error. **Did not re-hold backend down** to screenshot recovery overlay, to avoid fighting greeting-fix worker `bc-54d6bb3e` over `:8787`. Recovery overlay code is present (`#recovery` in bundled desktop). |

---

## Live smoke results (final snapshot ~4:37pm ET)

| Check | Value |
|---|---|
| `zenolith-desktop` | PID **19376**, Responding, title `Zenolith` |
| WebView | Bundled chat UI (not Edge refuse page) |
| `:8787` | LISTEN PID **21496** (uvicorn under Daelia session) |
| `:5173` | LISTEN PID **25488** (untouched) |
| `:11434` Ollama | LISTEN PID **14280**; `zenolith` tag present earlier |
| `:1420` | down (intentional; unused) |
| `--smoke` | exit **0** greeting assist + refusal |

---

## Storage footprint

| Artifact | Size | Notes |
|---|---|---|
| `src-tauri/target/debug/zenolith-desktop.exe` | ~18.2 MB | Rebuild only |
| `desktop-runtime/backend.log` | 0 bytes | Created by ensure/restart path |
| Model / embedding pulls | **none** | Against 200GB budget: **+$0 models** |

---

## Remaining flaws

1. **Recovery overlay not UI-proven under prolonged backend-down** in the final pass (skipped to avoid `:8787` contention with greeting-fix worker). Code path + auto-ensure restart were exercised.
2. Recovery does **not** auto-poll while the window stays open; overlay appears on boot / Recheck / Restart.
3. Ollama-down is reported on the recovery screen but **not** auto-started (correct; no model pulls / no unapproved service apply).
4. Git still has **zero commits** — first commit needs Daelia approval; no PR pushed.
5. `cargo tauri` CLI not installed; used `cargo build` only.
6. Python tray voice worker still separate from Tauri tray (PTT capture remains tray-dependent).

---

## PIDs / ports after fix (measured)

| Port / process | PID |
|---|---|
| `zenolith-desktop` | 19376 |
| API `:8787` | 21496 |
| Vite `:5173` | 25488 |
| Ollama `:11434` | 14280 |
| Cursor ambient `:60476` | 20200 (unused by Tauri) |

---

## Limits honored

No AppData ZenolithAI listing; no Windows task/service/ACL/firewall/WSL/AutoAdminLogon apply; no model/embedding pulls; no training/LoRA; no bearer/token print; music corpus excluded; `:5173` kept; no edits to greeting-fix backend files.
