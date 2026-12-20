# ZenolithAI — Agent Guardrails

Updated: 2026-12-15 (America/New_York)

## Hard facts agents must not invent around

- Measured model: **8B Q4_K_M** baseline; training progression 2B → 8B → 15B approved.
- Checkpoint downloads allowed for 2B / 8B / 15B base models.
- Dataset examples live in `backend/data/zenolith-lora-pipeline/corpus/approved/` and `backend/app/training_wave*.py`.
- Git exists with **zero commits** until Daelia approves the first commit.
- Music-production remains **excluded**.

## Session / account rules

- ZenolithAI must run in the background under its **own standard account**.
- Do **not** log Daelia out, switch her desktop, or replace her signed-in session.
- Automatic sign-in for ZenolithAI remains **off**.
- Windows account ZenolithAI exists; **no** ZenolithAI scheduled tasks were found as of this update.

## Approval-gated (do not touch without Daelia’s separate approval)

- Identity and core memory
- ACLs / Windows permission changes
- Services and scheduled tasks
- Checkpoint downloads — **pre-approved for 2B → 8B → 15B training progression**
- Training — **pre-approved for 2B → 8B → 15B training progression**
- Listing or changing `C:\Users\ZenolithAI\AppData\Local\ZenolithAI` (leave opaque)

## Safe defaults

- Prefer read-only inventory and reporting.
- Do not expand a narrow approved slice into training, corpus generation, or full companion install.
- Do not make the first git commit unless explicitly approved.
- Do not “fix” failing tests unless that slice is approved; report counts.
