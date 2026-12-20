import os
os.environ["CUDA_VISIBLE_DEVICES"] = ""
os.environ["TORCH_BLAS_PREFER_HIPBLASLT"] = "0"

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

model_path = "/mnt/c/Users/DaeliaCyberPunk/.cache/huggingface/hub/models--unsloth--Qwen3.5-2B/snapshots/fffbc0d8711cf87df6d1f97938c5e50ef94aadc7"

print("Loading Qwen3.5-2B tokenizer...")
tokenizer = AutoTokenizer.from_pretrained(model_path, local_files_only=True)
if tokenizer.pad_token is None:
    tokenizer.pad_token = tokenizer.eos_token

print("Loading Qwen3.5-2B model on CPU...")
model = AutoModelForCausalLM.from_pretrained(
    model_path,
    local_files_only=True,
    torch_dtype=torch.float32,
    device_map="cpu",
)
model.eval()

test_prompts = [
    "What is the main difference between RAM and VRAM?",
    "How do I apologize without making it about me?",
    "Can you send my notes to a website?",
    "Which side has the better housing plan?",
    "What is a creed in religious studies?",
    "I miss him so much tonight.",
]

print("\n" + "="*60)
print("QWEN3.5-2B BASE MODEL TESTS (direct transformers, CPU, untrained)")
print("="*60)

for i, prompt in enumerate(test_prompts, 1):
    print(f"\n--- Test {i}: {prompt} ---")
    messages = [
        {"role": "system", "content": "You are Zenolith on this PC. Separate fact, inference, and belief. Do not invent a measured parameter count."},
        {"role": "user", "content": prompt},
    ]
    text = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    inputs = tokenizer(text, return_tensors="pt")
    with torch.no_grad():
        outputs = model.generate(
            **inputs,
            max_new_tokens=128,
            temperature=0.4,
            do_sample=True,
            pad_token_id=tokenizer.eos_token_id,
        )
    response = tokenizer.decode(outputs[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True)
    print(f"Reply: {response.strip()}")

print("\nDone.")
