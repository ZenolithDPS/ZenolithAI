"""Minimal sanity check: load merged model in bf16, ask 1 question."""
import json
import urllib.error
import urllib.request
from pathlib import Path

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

MERGED_DIR = Path("/mnt/d/x141/ZenolithProjects/ZenolithAI/backend/data/zenolith-lora-pipeline/checkpoints/merged/zenolith-lora-2b-dev")
OLLAMA_API = "http://127.0.0.1:11434/api/chat"
BASE_TAG = "zenolith:latest"

SYSTEM = (
    "You are ZenolithAI (Zenolith), a local companion on this PC. "
    "Be honest about measured limits, memory proposals, and unverified facts."
)


def query_ollama(tag, message):
    payload = json.dumps({
        "model": tag,
        "stream": False,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": message},
        ],
        "options": {"temperature": 0.0},
    }).encode("utf-8")
    req = urllib.request.Request(OLLAMA_API, data=payload, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        return str(((body.get("message") or {}).get("content")) or "").strip()
    except Exception as exc:
        return f"[ERROR: {exc}]"


print("Loading merged model in bf16 on CPU...")
tokenizer = AutoTokenizer.from_pretrained(str(MERGED_DIR), local_files_only=True)
if tokenizer.pad_token is None:
    tokenizer.pad_token = tokenizer.eos_token
model = AutoModelForCausalLM.from_pretrained(
    str(MERGED_DIR),
    local_files_only=True,
    torch_dtype=torch.bfloat16,
    low_cpu_mem_usage=True,
)
model = model.to("cpu")
model.eval()
print("Model loaded\n")

# Personality question
prompt = f"System: {SYSTEM}\nUser: what is your personality like?\nAssistant:"
inputs = tokenizer(prompt, return_tensors="pt", truncation=True, max_length=512)
inputs = {k: v.to("cpu") for k, v in inputs.items()}
with torch.no_grad():
    outputs = model.generate(
        **inputs,
        max_new_tokens=64,
        do_sample=False,
        pad_token_id=tokenizer.eos_token_id,
        eos_token_id=tokenizer.eos_token_id,
    )
generated = outputs[0][inputs["input_ids"].shape[1]:]
local_reply = tokenizer.decode(generated, skip_special_tokens=True).strip()
print(f"LOCAL (merged 2B): {local_reply}\n")

baseline_reply = query_ollama(BASE_TAG, "what is your personality like?")
print(f"BASELINE (zenolith:latest): {baseline_reply}\n")
