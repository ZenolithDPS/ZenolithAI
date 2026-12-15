#!/usr/bin/env bash
set -euo pipefail
ROOT="/mnt/d/x141/ZenolithProjects/ZenolithAI"
VENV="$HOME/.venv-zenolith-train"
SITE="$VENV/lib/python3.12/site-packages"
export LD_LIBRARY_PATH="$SITE/_rocm_sdk_core/lib:$SITE/_rocm_sdk_core/lib/rocm_sysdeps/lib:$SITE/_rocm_sdk_core/lib/host-math/lib:$SITE/_rocm_sdk_libraries/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export TORCH_BLAS_PREFER_HIPBLASLT=0
export HSA_ENABLE_SDMA=0
export HSA_DISABLE_GFX12_STRICT=1
export ZENOLITH_GPU_DRIVER="32.0.32029.2010"
export ZENOLITH_TRAIN_REPORT="$ROOT/backend/app/training_env_report.json"
export PATH="$VENV/bin:$PATH"
"$VENV/bin/python" "$ROOT/backend/scripts/verify_train_env.py"
