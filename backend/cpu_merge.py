"""CPU-only LoRA merge — avoids ROCm memory aperture violation."""
import os
os.environ["CUDA_VISIBLE_DEVICES"] = ""
os.environ["TORCH_BLAS_PREFER_HIPBLASLT"] = "0"
os.environ.pop("HF_TOKEN", None)

import sys
sys.path.insert(0, "/mnt/d/x141/ZenolithProjects/ZenolithAI/backend")

import json
import torch
from pathlib import Path
from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import PeftModel

BASE_DIR = Path("/mnt/c/Users/DaeliaCyberPunk/.cache/huggingface/hub/models--unsloth--Qwen3.5-2B/snapshots/fffbc0d8711cf87df6d1f97938c5e50ef94aadc7")
ADAPTER_DIR = Path("/mnt/d/x141/ZenolithProjects/ZenolithAI/backend/data/zenolith-lora-pipeline/checkpoints/lora/zenolith-lora-2b-dev")
MERGED_DIR = Path("/mnt/d/x141/ZenolithProjects/ZenolithAI/backend/data/zenolith-lora-pipeline/checkpoints/merged/zenolith-lora-2b-dev")

print("Loading tokenizer on CPU...")
tokenizer = AutoTokenizer.from_pretrained(str(BASE_DIR), local_files_only=True)
if tokenizer.pad_token is None:
    tokenizer.pad_token = tokenizer.eos_token

print("Loading base model on CPU (float32)...")
base_model = AutoModelForCausalLM.from_pretrained(
    str(BASE_DIR),
    local_files_only=True,
    torch_dtype=torch.float32,
    low_cpu_mem_usage=True,
    device_map="cpu",
)
base_model = base_model.to("cpu")

print("Loading LoRA adapter on CPU...")
peft_model = PeftModel.from_pretrained(
    base_model,
    str(ADAPTER_DIR),
    local_files_only=True,
    device_map="cpu",
)
peft_model = peft_model.to("cpu")

print("Merging adapter into base model...")
merged = peft_model.merge_and_unload()
merged = merged.to("cpu")
merged.eval()

print(f"Saving merged model to {MERGED_DIR}...")
MERGED_DIR.mkdir(parents=True, exist_ok=True)
merged.save_pretrained(str(MERGED_DIR), safe_serialization=True)
tokenizer.save_pretrained(str(MERGED_DIR))

# Write Modelfile
modelfile_path = MERGED_DIR / "Modelfile"
modelfile_path.write_text(
    "\n".join(
        [
            f"FROM {MERGED_DIR}",
            'SYSTEM """You are ZenolithAI (Zenolith), a local companion on this PC. Be honest about measured limits, memory proposals, and unverified facts."""',
            "PARAMETER temperature 0.4",
            "PARAMETER num_ctx 8192",
        ]
    )
    + "\n",
    encoding="utf-8",
)

print("Merge complete!")
print(f"  Merged dir: {MERGED_DIR}")
print(f"  Modelfile: {modelfile_path}")
print(f"  model.safetensors: {(MERGED_DIR / 'model.safetensors').exists()}")
