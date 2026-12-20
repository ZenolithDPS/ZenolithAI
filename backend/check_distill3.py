import json

path = "/mnt/d/x141/ZenolithProjects/ZenolithAI/backend/data/zenolith-lora-pipeline/distillation/synthetic/synthetic-20261218T193629Z.jsonl"
for line in open(path, encoding="utf-8"):
    if not line.strip():
        continue
    item = json.loads(line)
    pr = item.get("poor_response", "")
    asst = item.get("assistant", "")
    print(f"ID: {item['id']} | poor: {pr[:80]} | asst: {asst[:80]}")
