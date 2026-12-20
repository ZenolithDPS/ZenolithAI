import os
os.environ["TORCH_BLAS_PREFER_HIPBLASLT"] = "0"
os.environ["HIP_VISIBLE_DEVICES"] = "1"
os.environ.pop("HF_TOKEN", None)
os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"

import sys
sys.path.insert(0, "/mnt/d/x141/ZenolithProjects/ZenolithAI/backend")

from app.lora_pipeline import refuse_or_start_real_train

result = refuse_or_start_real_train(
    base_path="/mnt/c/Users/DaeliaCyberPunk/.cache/huggingface/hub/models--unsloth--Qwen3.5-2B/snapshots/fffbc0d8711cf87df6d1f97938c5e50ef94aadc7",
    config_path="/mnt/d/x141/ZenolithProjects/ZenolithAI/backend/data/zenolith-lora-pipeline/training/configs/lora-default.json",
    force_attempt=True,
    execute_train=True,
    load_in_4bit=False,
    max_steps=-1,
    output_dir="/mnt/d/x141/ZenolithProjects/ZenolithAI/backend/data/zenolith-lora-pipeline/checkpoints/lora/zenolith-lora-2b-dev",
)

import json
print(json.dumps(result, indent=2, default=str))
