# ZenolithAI — Project State

Updated: 2026-12-15 (America/New_York)  
Root: `D:\x141\ZenolithProjects\ZenolithAI`  
Evidence: `gpu_probe.json`, `training_env_report.json`, tree inventory, Windows queries.

## Verified facts

- Measured model on this PC: **8B Q4_K_M** (Ollama tag; parent `dolphin3:8b`; RX 9070 XT).
- **No 15B weights** present (`zenolithai_1_1_15b_weights_present: false`).
- **No checkpoint downloaded** (`checkpoint_downloaded: false`).
- **Training not started** (`training_started: false`).
- Dataset examples are currently embedded in `backend/app/training_wave*.py` (and related wave modules), not a separate corpus tree.
- **No** top-level `training/`, `dataset/`, `corpus/`, `evaluation/`, or `checkpoints/` directories.
- Windows account **ZenolithAI** exists and is enabled.
- **No** ZenolithAI scheduled tasks found.
- Git repository exists with **zero commits**.
- **Music-production remains excluded.**
- ZenolithAI must run in the background under its own standard account **without** logging Daelia out, switching her desktop, or replacing her signed-in session.
- Automatic sign-in for ZenolithAI remains **off**.
- Identity, core memory, ACLs, services, scheduled tasks, checkpoint downloads, and training require Daelia’s **separate approval**.
- `C:\Users\ZenolithAI\AppData\Local\ZenolithAI` is left **opaque** (do not list or change).

## What exists (code)

- FastAPI backend under `backend/` with companion, vault, policy, identity modules, evaluation code, and training-wave modules.
- Vite/React frontend under `frontend/` (source + generated `dist/`).
- Services: tray, supervisor, worker, account install scripts under `services/`.
- Local skills under `skills/`.
- Thin in-tree docs under `docs/`.

## What does not exist yet (ops)

- First git commit (prepared only; not made).
- ZenolithAI scheduled tasks / background install (approval-gated).
- Measured 15B or larger weights; training run; separate dataset/corpus directories.
