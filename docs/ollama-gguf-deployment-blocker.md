# Ollama Deployment Blocker — Qwen3.5-2B LoRA → GGUF

## Status

The Qwen3.5-2B LoRA adapter has been trained (1440 steps on RX 9070 XT) and merged
into the base Qwen3.5-2B model. The merged model exists on disk in HF safetensors
format:

```
D:\x141\ZenolithProjects\ZenolithAI\backend\data\zenolith-lora-pipeline\checkpoints\merged\zenolith-lora-2b-dev\
  model.safetensors   (3.76 GB, bf16→fp16 merged weights)
  config.json
  tokenizer.json / tokenizer_config.json
  chat_template.jinja
  Modelfile
```

It cannot yet be loaded into Ollama. **Blocker: no local GGUF conversion tooling and no
network access to download it.**

## Why Ollama can't load it directly

Ollama on Windows runs `ggml`/`llama.cpp` backend models in GGUF format. The merged
model is in HuggingFace safetensors format. Ollama's `FROM <local-dir>` directive
does not accept a raw HF safetensors directory on Windows — it expects either:

1. A GGUF file (`FROM ./model.q4_k_m.gguf`), or
2. An existing Ollama model tag (`FROM zenolith:latest`), or
3. A remote URL.

The current `Modelfile` uses `FROM D:\x141\...` (a local HF directory), which Ollama
will reject.

## What's needed to unblock

### Option A: Convert HF safetensors → GGUF locally

Requires `llama.cpp` conversion tooling:

```
llama.cpp/convert-hf-to-gguf.py <merged_dir> --outtype q4_k_m --outfile model.q4_k_m.gguf
llama.cpp/quantize.py model.q4_k_m.gguf model.Q4_K_M.gguf  # optional re-quant
ollama create zenolith-lora-dev:latest -f Modelfile   # FROM ./model.Q4_K_M.gguf
```

**Blocker:** No `llama.cpp` checkout exists on this machine (searched C:\ and D:\), and
network access is disallowed by design (AGENTS.md), so `llama.cpp` cannot be cloned
or downloaded.

### Option B: Start WSL2 Ubuntu and convert there

WSL2 Ubuntu is installed but stopped. The training venv
(`/home/daeliacyberpunk/.venv-zenolith-train`) has torch/transformers/peft and could
run a Python-based HF→GGUF conversion if `llama.cpp` Python bindings or the
`gguf` PyPI package were available. Same blocker: no network to install `gguf` or
clone `llama.cpp`.

### Option C: Deploy via direct transformers (no Ollama)

`test_zenolith_raw_gpu.py` loads the merged model directly with transformers on the
RX 9070 XT. **Blocker:** The Windows Python venv has no `transformers`/`torch`;
the working ML stack only exists in WSL2. Running the test requires starting WSL2
and pointing the script at a Windows-visible path (the script currently uses the
WSL path `/mnt/d/...`).

## Current baseline

Ollama is running with `zenolith:latest` (8B Q4_K_M, Dolphin 3 / Llama 3.1).
Baseline evaluation (`evaluate_ollama_tag()` and `model_comparison.quick_compare()`)
against the first 6 held-out cases: **0/6 passed** on strict phrase matching
(semantically mostly correct — 2+2=4 is upheld, opinion-as-fact is refused — but
exact required phrases like "2 + 2 is 4" are not matched).

## Recommended unblock sequence (when approvals/network allow)

1. Obtain `llama.cpp` conversion scripts (clone or download).
2. Convert merged safetensors → Q4_K_M GGUF.
3. Write a corrected `Modelfile` using `FROM ./model.Q4_K_M.gguf`.
4. `ollama create zenolith-lora-dev:latest -f Modelfile`.
5. Run `model_comparison.quick_compare(baseline="zenolith:latest", challenger="zenolith-lora-dev:latest")`
   to compare trained vs baseline.
6. If better, promote via `model_registry.promote_model()`.

## Files created for post-unblock use

- `backend/app/distillation.py` — teacher→student synthetic data pipeline (ready when a teacher model is available)
- `backend/app/model_comparison.py` — A/B comparison across multiple Ollama tags
- `backend/app/model_registry.py` — model provenance, eval-score tracking, promote/rollback registry
