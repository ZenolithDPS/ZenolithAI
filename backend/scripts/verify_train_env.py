"""Verify the dedicated WSL training environment. Does not download a model."""

import json
import os
import platform
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, version

os.environ["TORCH_BLAS_PREFER_HIPBLASLT"] = "0"

IMPORTS = [
    "torch",
    "transformers",
    "peft",
    "accelerate",
    "datasets",
    "trl",
    "safetensors",
    "sentencepiece",
    "huggingface_hub",
]
PACKAGES = [
    "torch",
    "transformers",
    "peft",
    "accelerate",
    "datasets",
    "trl",
    "safetensors",
    "sentencepiece",
    "huggingface-hub",
]


def pkg(name):
    try:
        return version(name)
    except PackageNotFoundError as exc:
        return f"missing: {exc}"


def installed(name):
    try:
        version(name)
    except PackageNotFoundError:
        return False
    return True


import_errors = {}
for module in IMPORTS:
    try:
        __import__(module)
    except Exception as exc:
        import_errors[module] = f"{type(exc).__name__}: {exc}"

import torch

gpu_name = None
device_names = []
gfx = None
matmul_ok = False
backward_ok = False
error = None
try:
    if not torch.cuda.is_available():
        raise RuntimeError("torch.cuda.is_available() is false")
    chosen = None
    for index in range(torch.cuda.device_count()):
        name = torch.cuda.get_device_name(index)
        device_names.append(name)
        if "9070" in name:
            chosen = index
    if chosen is None:
        raise RuntimeError(f"RX 9070 XT was not visible. Devices: {device_names}")
    gpu_name = device_names[chosen]
    props = torch.cuda.get_device_properties(chosen)
    gfx = getattr(props, "gcnArchName", None)
    device = torch.device(f"cuda:{chosen}")
    torch.manual_seed(0)
    left = torch.randn(64, 64, device=device, dtype=torch.float32, requires_grad=True)
    right = torch.randn(64, 64, device=device, dtype=torch.float32)
    product = left @ right
    loss = product.square().mean()
    loss.backward()
    matmul_ok = bool(torch.isfinite(product).all().item())
    backward_ok = left.grad is not None and bool(torch.isfinite(left.grad).all().item())
except Exception as exc:
    error = f"{type(exc).__name__}: {exc}"

rocminfo = ""
wheel_rocminfo = os.path.expanduser(
    "~/.venv-zenolith-train/lib/python3.12/site-packages/_rocm_sdk_core/bin/rocminfo"
)
try:
    rocminfo = subprocess.check_output(
        [wheel_rocminfo], text=True, stderr=subprocess.STDOUT, timeout=60
    )
except Exception as exc:
    rocminfo = str(exc)

driver = None
rocm = None
marketing = None
for line in rocminfo.splitlines():
    if "Runtime Version" in line and rocm is None:
        rocm = line.split(":", 1)[-1].strip()
    if gfx is None and "gfx" in line:
        gfx = line.strip()
    if "Marketing Name" in line and "9070" in line:
        marketing = line.split(":", 1)[-1].strip()
    if driver is None and "Driver Version" in line:
        driver = line.split(":", 1)[-1].strip()

pip_check = subprocess.run(
    [sys.executable, "-m", "pip", "check"],
    text=True,
    capture_output=True,
    timeout=120,
)

os_release = open("/etc/os-release", encoding="utf-8").read()
report = {
    "os": platform.platform(),
    "os_release": next(
        (line.split("=", 1)[1].strip().strip('"') for line in os_release.splitlines() if line.startswith("PRETTY_NAME=")),
        None,
    ),
    "wsl": True,
    "python": sys.version,
    "venv": os.environ.get("VIRTUAL_ENV") or os.path.expanduser("~/.venv-zenolith-train"),
    "shared_with_windows_venv": False,
    "driver_version": os.environ.get("ZENOLITH_GPU_DRIVER") or driver,
    "rocm_runtime_version": rocm,
    "rocm_wheel": torch.__version__.split("+", 1)[-1],
    "gfx": gfx,
    "torch": torch.__version__,
    "hip": getattr(torch.version, "hip", None),
    "gpu_name": marketing or gpu_name,
    "device_names": device_names,
    "cuda_available": bool(torch.cuda.is_available()),
    "device_count": torch.cuda.device_count() if torch.cuda.is_available() else 0,
    "torch_blas_prefer_hipblaslt": os.environ.get("TORCH_BLAS_PREFER_HIPBLASLT"),
    "hsa_enable_sdma": os.environ.get("HSA_ENABLE_SDMA"),
    "hsa_disable_gfx12_strict": os.environ.get("HSA_DISABLE_GFX12_STRICT"),
    "ld_library_path": os.environ.get("LD_LIBRARY_PATH"),
    "imports_ok": import_errors == {},
    "import_errors": import_errors,
    "pip_check_ok": pip_check.returncode == 0,
    "pip_check": (pip_check.stdout + pip_check.stderr).strip(),
    "matmul_ok": matmul_ok,
    "backward_ok": backward_ok,
    "error": error,
    "packages": {name: pkg(name) for name in PACKAGES},
    "rocm_10_2_0_result": "failed: WSL HSA_STATUS_ERROR_MEMORY_APERTURE_VIOLATION while the Ryzen iGPU is also visible. HIP_VISIBLE_DEVICES does not avoid it. torch 2.17.0a0+rocm10.4.0a20261213 includes the queue-allocation fix.",
    "bitsandbytes_installed": installed("bitsandbytes"),
    "checkpoint_downloaded": False,
    "training_started": False,
}
path = os.environ["ZENOLITH_TRAIN_REPORT"]
with open(path, "w", encoding="utf-8") as handle:
    json.dump(report, handle, indent=2)
    handle.write("\n")
print(json.dumps(report, indent=2))
if import_errors or not (pip_check.returncode == 0 and matmul_ok and backward_ok):
    raise SystemExit(1)
