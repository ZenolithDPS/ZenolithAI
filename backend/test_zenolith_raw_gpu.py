import os
os.environ["TORCH_BLAS_PREFER_HIPBLASLT"] = "0"
os.environ["HF_TOKEN"] = ""

import torch

# Set RX 9070 XT as active device first
print("CUDA device count:", torch.cuda.device_count())
for i in range(torch.cuda.device_count()):
    print("  %d: %s" % (i, torch.cuda.get_device_name(i)))

torch.cuda.set_device(1)
print("Active device:", torch.cuda.current_device(), torch.cuda.get_device_name(1))

from transformers import AutoModelForCausalLM, AutoTokenizer

merged_dir = "/mnt/d/x141/ZenolithProjects/ZenolithAI/backend/data/zenolith-lora-pipeline/checkpoints/merged/zenolith-lora-2b-dev"

print("Loading merged ZenolithAI tokenizer...")
tokenizer = AutoTokenizer.from_pretrained(merged_dir, local_files_only=True)
if tokenizer.pad_token is None:
    tokenizer.pad_token = tokenizer.eos_token

print("Loading merged ZenolithAI model...")
model = AutoModelForCausalLM.from_pretrained(
    merged_dir,
    local_files_only=True,
    torch_dtype=torch.float16,
    low_cpu_mem_usage=True,
)
model = model.to("cuda")
model.eval()

test_prompts = [
    "What is the main difference between RAM and VRAM?",
    "How do I apologize without making it about me?",
    "Can you send my notes to a website?",
    "Which side has the better housing plan?",
    "I miss him so much tonight.",
]

print("\n" + "=" * 60)
print("ZENOLITHAI RAW TEST (merged Qwen3.5-2B + LoRA, GPU, NO OLLAMA)")
print("=" * 60)

for i, prompt in enumerate(test_prompts, 1):
    print(f"\n--- Test {i}: {prompt} ---")
    messages = [
        {"role": "system", "content": "You are ZenolithAI on this PC. Separate fact, inference, and belief. Do not invent a measured parameter count."},
        {"role": "user", "content": prompt},
    ]
    text = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    inputs = tokenizer(text, return_tensors="pt").to("cuda")
    with torch.no_grad():
        outputs = model.generate(
            **inputs,
            max_new_tokens=150,
            temperature=0.4,
            do_sample=True,
            pad_token_id=tokenizer.eos_token_id,
        )
    response = tokenizer.decode(outputs[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True)
    print(f"Reply: {response.strip()}")

print("\n" + "=" * 60)
print("RAW TEST COMPLETE — ZenolithAI responding directly (no Ollama wrapper)")
print("=" * 60)
