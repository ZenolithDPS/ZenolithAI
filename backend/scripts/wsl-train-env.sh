#!/usr/bin/env bash
# Dedicated WSL training environment. Not the Windows .venv.
# torch 2.15.0+rocm10.2.0 sees the RX 9070 XT but faults the first device
# allocation on WSL while the Ryzen iGPU is also present
# (HSA_STATUS_ERROR_MEMORY_APERTURE_VIOLATION). HIP_VISIBLE_DEVICES does not
# avoid that. The gfx1201 wheel below is the ROCm build that completes a
# matrix multiply and a backward pass on this machine.
set -euo pipefail

ROOT="/mnt/d/x141/ZenolithProjects/ZenolithAI"
VENV="$HOME/.venv-zenolith-train"

mkdir -p "$HOME/.local/bin"
export PATH="$HOME/.local/bin:$PATH"

if ! command -v uv >/dev/null 2>&1; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

uv python install 3.12
if [[ ! -x "$VENV/bin/python" ]]; then
  uv venv --python 3.12 --seed "$VENV"
fi
# shellcheck disable=SC1091
source "$VENV/bin/activate"
python -m ensurepip --upgrade
python -m pip install --upgrade pip setuptools wheel
python -m pip install \
  --index-url https://nightly.repo.amd.com/rocm/whl-next/ \
  --extra-index-url https://pypi.org/simple \
  "torch[device-gfx1201]==2.17.0a0+rocm10.4.0a20261213"
python -m pip install transformers peft accelerate datasets trl safetensors sentencepiece huggingface-hub

SITE="$VENV/lib/python3.12/site-packages"
CORE="$SITE/_rocm_sdk_core/lib"
if [[ -e "$CORE/librocdxg.so.1" && ! -e "$CORE/librocdxg.so" ]]; then
  ln -s librocdxg.so.1 "$CORE/librocdxg.so"
fi

HOOK="$VENV/bin/zenolith-rocm.sh"
cat > "$HOOK" <<EOF
# Source this after activating the training venv.
export LD_LIBRARY_PATH="$CORE:$CORE/rocm_sysdeps/lib:$CORE/host-math/lib:$SITE/_rocm_sdk_libraries/lib\${LD_LIBRARY_PATH:+:\$LD_LIBRARY_PATH}"
export TORCH_BLAS_PREFER_HIPBLASLT=0
export HSA_ENABLE_SDMA=0
export HSA_DISABLE_GFX12_STRICT=1
EOF
if ! grep -q zenolith-rocm.sh "$VENV/bin/activate"; then
  printf '\n# Zenolith ROCm library path\n. "%s"\n' "$HOOK" >> "$VENV/bin/activate"
fi

exec bash "$ROOT/backend/scripts/wsl-verify-train-env.sh"
