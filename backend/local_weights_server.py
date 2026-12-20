"""Local weights server for ZenolithAI merged 2B model.
Serves /api/chat for the backend's try_local_weights() call.
No Ollama dependency — serves ZenolithAI's own trained weights only.
"""
from __future__ import annotations

import os
import json
import torch
from fastapi import FastAPI
from pydantic import BaseModel
from transformers import AutoModelForCausalLM, AutoTokenizer
from pathlib import Path

# Disable torchao GPU probing (causes ROCm launch failure on this system)
os.environ["TORCHINDUCTOR_COMPILE_THREADS"] = "1"

# Try GPU, fall back to CPU if ROCm launch fails
device = "cpu"
if torch.cuda.is_available():
    try:
        _ = torch.zeros(1, device="cuda")
        device = "cuda"
    except Exception:
        device = "cpu"
print(f"Using device: {device}")

MERGED_DIR = Path(
    os.environ.get(
        "ZENOLITH_MERGED_DIR",
        r"D:\x141\ZenolithProjects\ZenolithAI\backend\data\zenolith-lora-pipeline\checkpoints\merged\zenolith-lora-2b-dev",
    )
)

app = FastAPI(title="ZenolithAI Local Weights Server")

tokenizer: AutoTokenizer | None = None
model: AutoModelForCausalLM | None = None
device = "cpu"


class ChatRequest(BaseModel):
    system: str
    user: str
    temperature: float = 0.0
    max_tokens: int = 150


@app.on_event("startup")
def load_model() -> None:
    global tokenizer, model
    print(f"Loading merged model from {MERGED_DIR} on {device}...")
    tokenizer = AutoTokenizer.from_pretrained(str(MERGED_DIR), local_files_only=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    model = AutoModelForCausalLM.from_pretrained(
        str(MERGED_DIR),
        local_files_only=True,
        dtype=torch.float16 if device == "cuda" else torch.float32,
        low_cpu_mem_usage=True,
    )
    model = model.to(device)
    model.eval()
    print("Model loaded successfully.")


@app.get("/api/weights/status")
def weights_status():
    if tokenizer is None or model is None:
        return {"status": "loading", "model": None, "device": device}
    return {
        "status": "ready",
        "model": "zenolith-lora-2b-dev:merged",
        "device": device,
    }


@app.post("/api/chat")
def chat(req: ChatRequest):
    if tokenizer is None or model is None:
        return {"error": "model not loaded"}, 503

    prompt = f"{req.system}\nUser: {req.user}\nAssistant:"
    inputs = tokenizer(
        prompt, return_tensors="pt", truncation=True, max_length=1024
    )
    inputs = {k: v.to(device) for k, v in inputs.items()}

    with torch.no_grad():
        outputs = model.generate(
            **inputs,
            max_new_tokens=req.max_tokens,
            do_sample=req.temperature > 0,
            temperature=req.temperature if req.temperature > 0 else None,
            pad_token_id=tokenizer.eos_token_id,
            eos_token_id=tokenizer.eos_token_id,
        )

    generated = outputs[0][inputs["input_ids"].shape[1]:]
    text = tokenizer.decode(generated, skip_special_tokens=True).strip()

    return {"message": {"content": text}}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8788)
