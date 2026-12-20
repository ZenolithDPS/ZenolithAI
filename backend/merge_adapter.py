"""Merge LoRA adapter with base Qwen3.5-2B → full safetensors model."""
import sys
sys.path.insert(0, "/mnt/d/x141/ZenolithProjects/ZenolithAI/backend")

from app.lora_runner import merge_adapter_for_ollama
from pathlib import Path

result = merge_adapter_for_ollama(
    base_dir=Path("/mnt/c/Users/DaeliaCyberPunk/.cache/huggingface/hub/models--unsloth--Qwen3.5-2B/snapshots/fffbc0d8711cf87df6d1f97938c5e50ef94aadc7"),
    adapter_dir=Path("/mnt/d/x141/ZenolithProjects/ZenolithAI/backend/data/zenolith-lora-pipeline/checkpoints/lora/zenolith-lora-2b-dev"),
    merged_dir=Path("/mnt/d/x141/ZenolithProjects/ZenolithAI/backend/data/zenolith-lora-pipeline/checkpoints/merged/zenolith-lora-2b-dev"),
    ollama_tag="zenolith-lora-dev:latest",
)

import json
print(json.dumps(result, indent=2, default=str))
