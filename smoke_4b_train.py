import sys, time, torch
sys.path.insert(0, "/mnt/d/x141/ZenolithProjects/ZenolithAI/backend/data/zenolith-lora-pipeline/training/scripts")
import train_4b as T

# disable transformers-5 "kernels" auto-optimization (ROCm-incompatible)
try:
    import transformers.integrations.hub_kernels as _hk
    _hk.kernelize = lambda *a, **k: None
except Exception:
    pass

base = T.find_base_4b()
print("BASE:", base)
from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import LoraConfig, get_peft_model

tok = AutoTokenizer.from_pretrained(base, local_files_only=True)
if tok.pad_token is None: tok.pad_token = tok.eos_token

print("Loading 4B base...")
model = AutoModelForCausalLM.from_pretrained(base, local_files_only=True,
        torch_dtype=torch.bfloat16, low_cpu_mem_usage=True)
model = model.to(T.DEVICE)
print("model.device:", model.device)
print("mem after load GB:", round(torch.cuda.memory_allocated()/1e9, 2))

lora_config = dict(r=16, lora_alpha=32, lora_dropout=0.05,
                   target_modules=["q_proj","k_proj","v_proj","o_proj"], bias="none")
model = get_peft_model(model, LoraConfig(**lora_config, task_type="CAUSAL_LM"))
model.gradient_checkpointing_enable()
model.train()
print("mem after LoRA GB:", round(torch.cuda.memory_allocated()/1e9, 2))

# One real training step on a short sample
texts = ["The quick brown fox jumps over the lazy dog. " * 20]
enc = tok(texts, return_tensors="pt", truncation=True, max_length=256, padding=True)
enc = {k: v.to(T.DEVICE) for k, v in enc.items()}
out = model(**enc, labels=enc["input_ids"])
out.loss.backward()
torch.nn.utils.clip_grad_norm_([p for p in model.parameters() if p.requires_grad], 1.0)
opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=1e-4)
opt.step(); opt.zero_grad()
torch.cuda.synchronize()
print("step loss:", float(out.loss))
print("mem after step GB:", round(torch.cuda.memory_allocated()/1e9, 2),
      "reserved GB:", round(torch.cuda.memory_reserved()/1e9, 2))
print("SMOKE_TRAIN_OK")