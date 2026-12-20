# ZenolithAI
AI-Development

Private, local-first companion. Chat, memory, voice, and the pattern-decision gate run on this PC. SQLite holds what the gate accepts. Nothing in this app calls a cloud model.

Pattern decision judges candidate data before Zenolith learns it. Useful notes you ask to keep can enter memory. Ordinary questions are answered and not stored. Destructive data (instruction overrides, secrets, requests to weaken the machine, malware how-tos) is refused and does not change behavior.

## Run

**Preferred:** Tauri desktop body — see [`docs/LAUNCH.md`](docs/LAUNCH.md).

```powershell
$env:ZENOLITH_API = "http://127.0.0.1:8787"
$env:ZENOLITH_API_TOKEN_FILE = "C:\ProgramData\ZenolithAI\api.token"
.\src-tauri\target\debug\zenolith-desktop.exe
```

**Web fallback only:** http://127.0.0.1:5173/ (Vite) talking to `127.0.0.1:8787`.  
**Never use** `http://localhost:60476/` (dead Cursor preview) or old Tauri `devUrl` `:1420`.

API / Vite from this folder if needed:

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r backend\requirements.txt
.\.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8787
```

```powershell
cd frontend
npm install
npm run dev
```

Optional local model: if Ollama is already running on this machine, set `ZENOLITH_MODEL` to a local model name. The app still works with its own replies when Ollama is absent. Tests set `ZENOLITH_DISABLE_OLLAMA=1`.

## Voice

Speak uses the Windows speech runtime and writes a wav on this PC. Listen uses the Windows recognizer on the default microphone. Both stay local.

## Tests

```powershell
.\.venv\Scripts\pytest backend
```

## What you can ask

- `remember that I prefer tea in the evening`
- `remind me to stretch at 9pm`
- `plan today: subnetting, mix the verse, and walk`
- `study note: DNS: names become addresses`
- `music note: Night Bus | 140 | Am | tighten the verse hats`
- `health routine: water: glass at 9 and 12`
- `list files in C:\Users\you\Documents`
- `read file C:\Users\you\Documents\notes.txt`
- `disk space`

File tools read text on this PC only inside the Zenolith data folder and folders listed in `approved-folders.txt`. Windows system folders, other people's profiles, and secret filenames stay closed.

The installed system runs the backend, scheduler, and frontend as limited scheduled tasks for the standard user **ZenolithAI**. Those tasks start at boot whether that account is logged on or not, and your administrator session stays active. A tray companion in your existing desktop session launches approved apps, speaks, listens, and asks before sensitive actions. Install, disable, backup, and removal are documented in `docs/account.md`. Software cannot turn on a PC that is fully shut down.
