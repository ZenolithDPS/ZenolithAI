import json
from pathlib import Path

path = Path("/mnt/d/x141/ZenolithProjects/ZenolithAI/backend/data/zenolith-lora-pipeline/distillation/synthetic/synthetic-20261218T193441Z.jsonl")
for line in path.read_text(encoding="utf-8").splitlines():
    if not line.strip():
        continue
    item = json.loads(line)
    print(f"ID: {item['id']}")
    print(f"  Passed: {item['filter_passed']}")
    print(f"  Reasons: {item['filter_reasons']}")
    print(f"  Reply: {item['assistant'][:200]}")
    print()
