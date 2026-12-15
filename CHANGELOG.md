# Changelog

## 2026-12-15 — Recovery slice (controls only)

Approved narrow recovery on this PC. No training, no checkpoint download, no ACL/service/task changes, no AppData Local ZenolithAI inspection, no first git commit.

### Done

- Project Library resume updated from verified inventory (stale “no machine access” claim removed).
- Backend pytest run (report counts only; failures not fixed).
- Added root control docs: `PROJECT_STATE.md`, `FILE_MAP.md`, `AGENTS.md`, `CHANGELOG.md`.
- Wrote/expanded `.gitignore` for a clean proposed first commit; dry-run audit + secret scan only.

### Verified state recorded

- Measured **8B Q4_K_M**; no 15B weights; no checkpoint; training not started.
- Dataset examples in `training_wave*.py`; no top-level training/dataset/corpus/evaluation/checkpoints dirs.
- ZenolithAI Windows account exists; no ZenolithAI scheduled tasks; git has 0 commits.
- Music-production excluded; AppData Local ZenolithAI left opaque.
- Background-under-own-account rule; auto sign-in off; identity/core memory/ACLs/services/tasks/checkpoints/training need separate approval.
