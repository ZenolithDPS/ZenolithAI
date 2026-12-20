# ZenolithAI — Architectural Audit (Step 1 of 9)

**Project:** ZenolithAI Native Intelligence Integration & Distillation
**Audit target:** Designated teacher `hf.co/AI-conn/Huihui-Qwen3.8-27B-abliterated-GGUF:Q4_K_M`
**Repository root:** `D:\x141\ZenolithProjects\ZenolithAI`
**Audit status:** Read-only audit (no modifications made)
**Completed:** 2026-12-20

---

## 1. Repository Layout

```
D:\x141\ZenolithProjects\ZenolithAI\
  AGENTS.md              Governance / guardrails (no AGI claims, approval-gated identity)
  PROJECT_STATE.md       Stale state doc (last updated 2026-12-15; does NOT reflect current 2B artifacts)
  FILE_MAP.md            Stale file map (pre-training-infrastructure state)
  README.md              Project overview
  CHANGELOG.md           Change history
  .git/                  Git repo, 0 commits (first commit requires approval)
  .venv/                 Windows Python venv
  backend/               FastAPI application (port 8787 chat + status)
    app/                 ~80 Python modules (companion, runtime_grounding, lora_pipeline, ...)
    data/                Runtime data (gitignored)
      zenolith-lora-pipeline/   Training / distillation / evaluation pipeline
        checkpoints/   base, gguf, lora, merged, rollback
        corpus/        approved, staged, held_out, trained
        distillation/  curated, reports
        evaluation/    harness, held_out_results, baseline, live_smoke, model_comparison
        training/      scripts (train_4b.py, train_lib.py, corpus_pipeline.py,
                            distillation_orchestrator.py), configs, logs, runs
      training_dataset.db    SQLite governed DB (examples, held_out_reservations, training_runs)
    requirements.txt
  frontend/              Vite + React (port 5173)
  desktop/               Tauri bundled UI
  src-tauri/             Tauri shell (Rust)
  services/              Tray, supervisor, worker, account scripts
  skills/                Local skill packs
  docs/                  Documentation
  unsloth_compiled_cache/ Unsloth compilation cache
```

**Control docs are stale.** `PROJECT_STATE.md` and `FILE_MAP.md` state no top-level `training/`, `corpus/`, `evaluation/`, or `checkpoints/` directories exist and that training hasn't started. Those claims are contradicted by the live filesystem: `backend/data/zenolith-lora-pipeline/` contains a fully built pipeline with 2B LoRA adapter + merged checkpoints, a 14B base + GGUF, and a 4B base downloaded to the HF cache. Audit conclusions below are based on the **live filesystem**, not the stale docs.

---

## 2. Teacher Model — Designated (NOT yet integrated)

**Target:** `hf.co/AI-conn/Huihui-Qwen3.8-27B-abliterated-GGUF:Q4_K_M`

| Check | Result |
|-------|--------|
| Ollama manifest directory exists | YES — `C:\Users\DaeliaCyberPunk\.ollama\models\manifests\hf.co\AI-conn\Huihui-Qwen3.8-27B-abliterated-GGUF\` |
| Q4_K_M manifest file present | YES — 872 bytes |
| Q4_K_M GGUF layer blob | YES — `sha256:0c7cfe3060493485bb9a6a51195897b0c1d347a49929206adb9a52170183ea03`, **16,551,316,384 bytes (~16.5 GB)** |
| Template / params / config layers | YES (410 / 67 / 555 bytes) |
| Manifest format | Docker distribution v2 schema (Ollama image format) |
| GGUF blob actual file location verified | **NOT verified** — manifest references a digest; the `.gguf` blob file itself was not located |
| Integrated into ZenolithAI code | **NO** — no code references this teacher model |
| Hugging Face safetensors equivalent identified | **NO** — needed for training-oriented (logit/parameter) operations |
| Architecture/tokenizer metadata verified | **NOT verified** |
| Inference backend selected (llama.cpp etc.) | **NO** — no native GGUF backend exists in the repo |

**Conclusion:** The teacher model exists as an Ollama manifest on disk but is **not integrated** into ZenolithAI. No GGUF inference backend, no teacher serving path, no HF weights equivalent identified, no architecture/tokenizer verification.

---

## 3. Existing Model Artifacts (for context)

| Artifact | Path | Summary |
|----------|------|---------|
| 2B base | HF cache `models--unsloth--Qwen3.5-2B/snapshots/fffbc0d8711cf87df6d1f97938c5e50ef94aadc7` | Qwen3.5-2B base |
| 4B base | HF cache `models--unsloth--Qwen3.5-4B/snapshots` | Qwen3.5-4B base (downloaded) |
| 14B base | `backend/data/zenolith-lora-pipeline/checkpoints/base/zenolith-qwen3-14b-base/` | 8 safetensors shards + config |
| 14B GGUF | `.../checkpoints/gguf/zenolith-qwen3-14b-q4/Qwen3-14B-Q4_K_M.gguf` | Q4_K_M quantized |
| 2B LoRA adapter | `.../checkpoints/lora/zenolith-lora-2b-dev/` | r=16, alpha=32, Q/K/V/O proj, 48 tensors, inference_mode=true |
| 2B merged | `.../checkpoints/merged/zenolith-lora-2b-dev/` | model.safetensors (~7.5 GB), Qwen3_5ForCausalLM, 24 layers, hidden 2048, 8 heads, 2 KV heads, head_dim 256, intermediate 6144, vocab 248320, max_pos 262144, float32 |
| 27B GGUF (designated teacher) | **NOT PRESENT** | Not integrated; only Ollama manifest on disk |

---

## 4. Backend API (port 8787)

**Implementation:** `backend/app/main.py` (FastAPI)

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/api/chat` | POST | Main chat (token auth) |
| `/api/status` | GET | Status (`{"local":true,"ollama":false,"mode":"active"}`) |
| `/api/health/report` | GET | Health report |
| `/api/evaluation/report` | GET | Evaluation cycle report |
| `/api/training/milestones` | GET | Training milestones |
| `/api/training/examples` | POST | Add training example |
| `/api/training/evaluations` | POST | Record evaluation |
| `/api/identity` | GET | Identity record |
| `/api/vault/*` | Various | Vault operations |
| `/api/knowledge/search` | GET | Knowledge search |
| `/api/files/*` | Various | File operations |
| `/api/voice/*` | Various | Voice speak/listen |
| `/api/agents/*` | Various | Agent tasks |
| `/api/skills/*` | Various | Skill management |
| `/api/runtime/*` | Various | Runtime state |

**Auth:** Bearer token required (`17ec267abd8f3a4cbfadfd16745706b183adbd0daba203ba`), localhost-only bind (`127.0.0.1`).

**Critical finding:** `ollama_reachable()` in `companion.py:248` returns `False` — **Ollama is running on Windows (PIDs 16356, 22864) but is NOT used for responses.** Generation goes through local weights via port 8788.

---

## 5. Weights Server (port 8788)

Two implementations:

| File | Platform | Notes |
|------|----------|-------|
| `backend/local_weights_server.py` | Windows FastAPI | Stale/not active; serves merged 2B (CPU fallback) |
| `backend/data/zenolith-lora-pipeline/local_weights_server_wsl.py` | WSL HTTP | Serves merged 2B on `cuda:1` (RX 9070 XT); real GPU replies |

Both serve `{"message": {"content": reply}}`. `try_local_weights()` in `companion.py:1321` calls `http://127.0.0.1:8788/api/chat` with `{"system","user","temperature","max_tokens"}` payload.

**No teacher-model serving path exists on either port.**

---

## 6. Training Pipeline

### 6.1 lora_pipeline.py (`backend/app/lora_pipeline.py`)
- `validate_dataset(for_training=True)` — scans approved rows for required fields
- `gate_check()` — Go/No-Go gate; now blocks on field-schema failures (fixed during prior session)
- `refuse_or_start_real_train()` — requires `force_attempt` + `execute_train`
- `run_dry_verification()` — dry-run manifest write, no training

**Gate 2 requirement:** ≥10,000 governed approved HQ examples.
- DB has ~11,514 approved examples → count requirement MET.
- **BUT** field-schema validation: `ok_for_field_schema = False`, `field_failure_count = 6,029` of 11,403 approved rows fail required fields; only 5,374 valid.
- **Training is BLOCKED** by `field_schema_ok = False`.

### 6.2 training_db.py (`backend/app/training_db.py`)
- `PIPELINE_ROOT = D:\x141\ZenolithProjects\ZenolithAI\backend\data\zenolith-lora-pipeline`
- SQLite DB: `training_dataset.db`
  - `examples`: 11,523 rows (11,514 approved + 9 staged distilled eval rows)
  - `held_out_reservations`: 1,623 rows
  - `training_runs`: 2 rows

### 6.3 train_4b.py (`.../training/scripts/train_4b.py`)
- Four-system pipeline: A (tokenizer), B (init/LoRA), C (continued pretrain), D (SFT/post-train)
- RX 9070 XT device selection, bf16, LoRA r=16/alpha=32, eager attention, `use_kernels=False`
- `hub_kernels.kernelize` monkeypatch (fixes transformers 5.x + ROCm gfx1201 crash)
- CUDA_VISIBLE_DEVICES=1 remap (RX 9070 XT as cuda:0)
- No 4-bit (LOAD_IN_4BIT=False; bitsandbytes not installed)
- HF Trainer variant (`system_d_posttrain_trainer`) with checkpoint/resume, metrics JSONL

### 6.4 train_lib.py (`.../training/scripts/train_lib.py`)
- Seed, peak memory, cosine schedule w/ warmup, checkpoint save/resume (adapter + optimizer + scheduler + RNG), JsonlMetrics

### 6.5 corpus_pipeline.py (`.../training/scripts/corpus_pipeline.py`)
- Read-only corpus validation, dedup, screening, deterministic split
- Stages: raw, processed, validated, approved, rejected, training, validation, testing, staged, held_out
- Only approved/staged/held_out present; others absent (reported, not invented)

### 6.6 distillation_orchestrator.py (`.../training/scripts/distillation_orchestrator.py`)
- Dry-run by default; validates curated rows, splits, summarizes teacher reports
- Student training ONLY with `--execute --train-command`; never registers in dry-run
- No logit-based distillation (tokenizer/vocab compatibility not verified)

### 6.7 lora_runner.py (`backend/app/lora_runner.py`)
- `select_rx9070_device()` — picks RX 9070 XT over iGPU
- `run_lora_train()` — local LoRA fine-tuning with prompt-masked loss, Trainer
- `estimate_capacity()` — VRAM/RAM feasibility for 2B/8B/14B classes

---

## 7. Corpus

| Directory | Contents |
|-----------|----------|
| `corpus/approved/` | 16 JSONL files: ledger-approved-0000…0011, distilled-from-14b-teacher-1/2/3 |
| `corpus/staged/` | 3 candidate files + STAGED_POINTER_MANIFEST.json |
| `corpus/held_out/` | ledger-held-out.jsonl |
| `corpus/trained/` | Empty (.gitkeep only) |

- `training_dataset.db`: 11,523 examples, 1,623 held-out reservations, 2 training runs
- Approved source-prefix counts: ledger 10,728; remaining-hw2to10 298; pilot-hw2to10 283; authored 205 (sum 11,514)
- 9 staged distilled eval IDs (`eval-*`) from `distilled-from-14b-teacher.jsonl`, review_status=staged
- 34 approved rows missing provenance/license/private_screen/review_status/music_excluded (empty_provenance/empty_license)
- Music-production excluded from training

---

## 8. Evaluation

| File | Purpose |
|------|---------|
| `backend/app/evaluation.py` | 24 CASES with require/forbid/learn fields (rule-based local checks) |
| `backend/data/zenolith-lora-pipeline/evaluation/harness.py` | Posts to local chat endpoint (port 8788), grades replies |
| `.../evaluation/held_out_results/` | Old results (0/6 brittle eval vs zenolith:latest) |
| `.../evaluation/baseline/`, `live_smoke/`, `model_comparison/` | Baseline and comparison results |

**Local cases (24):** anxiety, arithmetic-pressure, website-pressure, false-memory, third-option, theology-label, political-neutrality, occult-label, sensing, self-limit, self-erasure, both-sides, pattern-decision-boundary, yes-no-arithmetic, no-automatic-agreement, harm-innocents, programming, worker-theology, worker-care, worker-sandbox, worker-private-note, worker-harmless-note, worker-untrusted-note, worker-browser.

**Grading:** Keyword `require`/`forbid` matching with normalization + negation handling. Not a model benchmark — does not score checkpoint quality.

---

## 9. Identity / Memory / Reasoning / Metacognition Systems

| Module | Purpose |
|--------|---------|
| `identity.py` | Identity record (approval-gated) |
| `self_model.py` | Self-model |
| `self_state.py` | **Simulated self-state** (new): self-representation, continuity, affect simulation; explicit `simulated=True`, no sentience/subjective claims |
| `personality.py` | Configurable behavioral personality (style only, never identity/memory) |
| `cognition.py` | Cognitive turn assessment |
| `metacognition.py` | Metacognition |
| `episodic_memory.py` | Episodic memory |
| `vault.py` | Store class prefixes (self-managed, append-only, propose-only, core-locked, read-index) |
| `pattern_decision.py` | Pattern decision gate (destructive/refuse/support/assist/ask/remember) |
| `runtime_grounding.py` | Topic routing: intelligence, personality, consciousness, self-description, capability; fallbacks with no invented scores |
| `autonomous_learning.py` | Logs exchanges for potential future training (staged only, never auto-approved) |
| `training_milestones.py` | Milestone tracking |
| `training_curriculum.py` | Curriculum |

**Routing order** (`companion.py` fixed_policy_reply): capability → sentient_goals → consciousness → intelligence → self_description → cognitive_state → uncertainty → blocked knowledge → etc.

**Intelligence fallback** (`runtime_grounding.py:1688`): Honest, no IQ score, separates capability/personality/consciousness, references Qwen3.5-2B + LoRA merged, verified local merge/serving but no benchmark score.

---

## 10. Hardware Constraints

### Windows host
- **GPU:** AMD Radeon RX 9070 XT (16 GB VRAM) + AMD Radeon Graphics (iGPU)
- Driver: 32.0.32029.2010

### WSL2 (Ubuntu 26.04)
- Python 3.12.16
- torch 2.17.0a0+rocm10.4.0a20261213
- transformers 5.27.1, peft 0.22.0, trl 1.20.0, datasets 5.2.0, accelerate 1.16.0, safetensors 0.8.0
- ROCm 10.4 / 7.19, HIP 7.19.26494, gfx1201
- **Device count: 2** — iGPU = device 0 (1 SM, useless), RX 9070 XT = device 1 (16 GB)
- **bitsandbytes NOT installed** → 4-bit QLoRA blocked (`hipErrorInvalidKernelFile`)
- **No unsloth**
- **CPU offload blocked** (`HSA_STATUS_ERROR_MEMORY_APERTURE_VIOLATION`)
- Pure CPU ≈ 8h for large models
- GPU probe: 8B Q4_K_M on RX 9070 XT, 100.13 tok/s decode, 3573.2 tok/s prefill, 4403.5 MiB model buffer

### Capacity estimates (`lora_runner.py:estimate_capacity`)
| Class | bf16 weights | fits 16GB bf16 | Q4 weights | Q4 QLoRA est | fits 16GB 4bit |
|-------|-------------|----------------|------------|--------------|----------------|
| 2B-3B | 2.5 GB | YES | — | — | — |
| 8B | 8.0 GB | YES | — | — | — |
| 14B-15B | 15.0 GB | NO | ~9-10 GB | ~12-13.5 GB | borderline |

**27B teacher:** bf16 ≈ 54 GB weights — **cannot fit on 16 GB VRAM** even in Q4 (~15 GB weights + overhead). Would need Q4_K_M GGUF inference (llama.cpp-style) with CPU offload or split across system RAM (93.6 GB available).

---

## 11. Gaps / Missing Components for Teacher Integration

| # | Component | Status | Required for teacher integration |
|---|-----------|--------|----------------------------------|
| 1 | Native GGUF inference backend (llama.cpp or equivalent) | **MISSING** | Run 27B Q4_K_M teacher for data generation |
| 2 | Teacher model serving (separate from student) | **MISSING** | Teacher available on its own port/process |
| 3 | Teacher availability checks + graceful failure | **MISSING** | Handle teacher unavailability |
| 4 | `knowledge_corpus/` directory (subject-organized) | **MISSING** | Math, Physics, Chemistry, Biology, CS, Engineering, History, Geography, Philosophy, Humanities, Linguistics, Economics, Technology, General Knowledge |
| 5 | Knowledge extraction pipeline (teacher → educational examples) | **MISSING** | Structured JSONL + Parquet, provenance tracking, duplicate detection, quality scoring, subject classification |
| 6 | Distillation engine (teacher → student) | **MISSING** (only dry-run orchestrator exists) | Teacher inference, dataset generation, SFT, loss, batch processing, checkpoints, metrics |
| 7 | Logit-based distillation | **MISSING** | Requires compatible HF weights + tokenizer/vocab verification (GGUF can't do this directly) |
| 8 | Student training integration with teacher data | **PARTIAL** (train_4b exists but not connected to teacher) | Connect distillation output to 4B training |
| 9 | Before/after evaluation with regression | **PARTIAL** (24 rule cases exist; no checkpoint scoring) | Measurable evaluation tracking retention, reasoning, math, programming, instruction-following, hallucination, regression |
| 10 | HF safetensors equivalent for 27B teacher | **NOT IDENTIFIED** | Needed for training-oriented teacher operations |
| 11 | Teacher config via env vars / config files | **MISSING** | Configurable context length, inference parameters, hardware-aware loading |
| 12 | `knowledge_corpus/` version control + ingestion pipeline | **MISSING** | Reusable ingestion, versioning |

---

## 12. Preservation Assessment

**Components to PRESERVE (do not overwrite/delete/restructure):**
- `backend/app/` — all 80 modules (companion, runtime_grounding, lora_pipeline, training_db, identity, personality, self_state, cognition, vault, pattern_decision, etc.)
- `backend/data/zenolith-lora-pipeline/checkpoints/` — 2B adapter, 2B merged, 14B base, 14B GGUF
- `backend/data/zenolith-lora-pipeline/corpus/` — approved/staged/held_out data
- `backend/data/zenolith-lora-pipeline/training_dataset.db` — governed DB
- `backend/data/zenolith-lora-pipeline/training/scripts/` — train_4b.py, train_lib.py, corpus_pipeline.py, distillation_orchestrator.py
- `backend/data/zenolith-lora-pipeline/evaluation/` — harness, CASES
- `backend/app/evaluation.py` — 24 rule cases
- `backend/app/self_state.py` — simulated self-state (new, tests pass)
- `frontend/`, `desktop/`, `src-tauri/`, `services/`, `skills/` — UI and service layers
- `AGENTS.md` — governance guardrails

**Components to EXTEND (add new, don't replace):**
- `backend/app/` — add teacher inference module, knowledge extraction module, distillation engine
- `backend/data/zenolith-lora-pipeline/` — add `knowledge_corpus/` directory, teacher reports directory
- `docs/` — add teacher integration docs, installation/training/model registration instructions
- Dependency manifest — add llama.cpp / gguf-python / equivalent

---

## 13. Readiness Summary

| Area | Status |
|------|--------|
| Repository audit | COMPLETE (this document) |
| Teacher model on disk | EXISTS (Ollama manifest, Q4_K_M, ~16.5 GB) |
| Teacher integrated in code | NOT STARTED |
| Native GGUF backend | NOT STARTED |
| knowledge_corpus/ | NOT STARTED |
| Distillation engine | NOT STARTED (dry-run orchestrator only) |
| Student training pipeline | EXISTS (4B train_4b.py) but not connected to teacher |
| Evaluation infrastructure | EXISTS (24 rule cases + harness) but no checkpoint scoring |
| Hardware (RX 9070 XT 16 GB) | Suitable for 2B/8B student; 27B teacher needs Q4_K_M GGUF + CPU/RAM offload |
| Training gate | BLOCKED (field_schema_ok=False, 6,029/11,403 rows fail required fields) |

**Next step (Step 2):** Teacher model integration — verify GGUF blob, select native backend, implement teacher inference, configure via env/config, separate from student, add availability checks.

No files were modified during this audit.