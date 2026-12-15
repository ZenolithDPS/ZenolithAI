# ZenolithAI — one clear launch path

**Updated:** 2026-12-15 (America/New_York)

## Primary: Tauri desktop body (Daelia session)

```powershell
$env:ZENOLITH_API = "http://127.0.0.1:8787"
$env:ZENOLITH_API_TOKEN_FILE = "C:\ProgramData\ZenolithAI\api.token"
D:\x141\ZenolithProjects\ZenolithAI\src-tauri\target\debug\zenolith-desktop.exe
```

- Loads **bundled** `desktop/` UI (`tauri://localhost`) — not a browser preview.
- On open, probes/starts local API on `127.0.0.1:8787` if down (Daelia session spawn only).
- If services stay down, shows ZenolithAI **recovery** overlay (not Edge ERR_CONNECTION_REFUSED).
- Tray + **Ctrl+Shift+Space** open chat. Bearer never printed.

## Web fallback (optional)

```powershell
# Terminal A — API
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8787

# Terminal B — Vite UI
cd frontend
npm run dev
```

Open **only**: http://127.0.0.1:5173/

## Forbidden / dead addresses

| Address | Status |
|---------|--------|
| `http://localhost:60476/` | **Dead Cursor preview** — never a ZenolithAI address |
| `http://127.0.0.1:1420` | Old Tauri `devUrl` — removed; do not use |
| Cloud / Grok Build / Cursor chat as the companion | Not the local nervous system |

## Service order (wake)

1. Ollama (if you want model replies; not auto-pulled by Tauri)
2. Backend `127.0.0.1:8787`
3. Tauri shell (or Vite `:5173` fallback)
4. Optional Python tray (voice confirm/launch)

## Smoke helpers

```powershell
zenolith-desktop.exe --smoke
zenolith-desktop.exe --smoke-capability
zenolith-desktop.exe --smoke-full
```
