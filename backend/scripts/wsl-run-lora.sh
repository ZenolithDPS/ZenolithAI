#!/usr/bin/env bash
set -euo pipefail
ROOT="/mnt/d/x141/ZenolithProjects/ZenolithAI"
VENV="$HOME/.venv-zenolith-train"
SITE="$VENV/lib/python3.12/site-packages"
export LD_LIBRARY_PATH="$SITE/_rocm_sdk_core/lib:$SITE/_rocm_sdk_core/lib/rocm_sysdeps/lib:$SITE/_rocm_sdk_core/lib/host-math/lib:$SITE/_rocm_sdk_libraries/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export TORCH_BLAS_PREFER_HIPBLASLT=0
export HSA_ENABLE_SDMA=0
export HSA_DISABLE_GFX12_STRICT=1
export PYTHONPATH="$ROOT/backend"
cd "$ROOT/backend"
exec "$VENV/bin/python" -m app.lora_pipeline_cli "$@"
