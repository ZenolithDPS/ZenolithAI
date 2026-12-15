# LoRA / weights training — STOPPED (gates not met)

**Decision:** **No training started.**  
**When:** 2026-12-15 ~4:50pm America/New_York  

Full detail also in Project store: hardening/corpus gate docs. Summary:

| Gate | Result |
|------|--------|
| Corpus ≥10k approved HQ (or explicit smaller pilot) | **FAIL** — ledger approved **3831** / floor **10000**; `ready_for_10000=false`; no smaller-pilot approval |
| Held-out | 1161, `used_for_training=false` (band ready) — must stay unused |
| Baseline | Exists; honesty B4 **FAIL**; not all-green |
| Checkpoint/model-card/rollback folders | **Not ready** |
| Hardening | Tauri/`capability` OK; F2/F6/F11 **partial** |

**Next:** close corpus Gate 2 before any LoRA. No pulls, no train, no promotion.
