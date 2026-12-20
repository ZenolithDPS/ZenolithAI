import os
os.environ["CUDA_VISIBLE_DEVICES"] = ""
os.environ["TORCH_BLAS_PREFER_HIPBLASLT"] = "0"
os.environ.pop("HF_TOKEN", None)
os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"

import sys
sys.path.insert(0, "/mnt/d/x141/ZenolithProjects/ZenolithAI/backend")

from app.lora_pipeline import refuse_or_start_real_train
import json

result = refuse_or_start_real_train(
    base_path="/mnt/d/x141/ZenolithProjects/ZenolithAI/backend/data/zenolith-lora-pipeline/checkpoints/base/zenolith-qwen3-14b-base",
    config_path="/mnt/d/x141/ZenolithProjects/ZenolithAI/backend/data/zenolith-lora-pipeline/training/configs/lora-qwen3-14b-q4.json",
    force_attempt=True,
    execute_train=True,
    load_in_4bit=False,
    cpu_offload=False,
    max_steps=-1,
    output_dir="/mnt/d/x141/ZenolithProjects/ZenolithAI/backend/data/zenolith-lora-pipeline/checkpoints/lora/zenolith-lora-14b-q4-dev",
)

print(json.dumps(result, indent=2, default=str))
