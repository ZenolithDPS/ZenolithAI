import sys, time
sys.path.insert(0, "/mnt/d/x141/ZenolithProjects/ZenolithAI/backend/data/zenolith-lora-pipeline/training/scripts")
import train_4b as T

print("Finding 4B base...")
base = T.find_base_4b()
print("BASE:", base)
if not base:
    print("NO BASE FOUND"); sys.exit(2)

# Quick tokenizer check
from transformers import AutoTokenizer
tok = AutoTokenizer.from_pretrained(base, local_files_only=True)
print("tokenizer OK, vocab:", len(tok))

# Quick model load + memory check (no training yet)
import torch
from transformers import AutoModelForCausalLM
print("Loading 4B base for memory check...")
t0 = time.time()
model = AutoModelForCausalLM.from_pretrained(base, local_files_only=True,
        torch_dtype=torch.bfloat16, low_cpu_mem_usage=True)
model = model.to(T.DEVICE)
torch.cuda.synchronize()
print(f"Loaded in {time.time()-t0:.0f}s")
print("GPU mem allocated GB:", round(torch.cuda.memory_allocated()/1e9, 2))
print("GPU mem reserved GB:", round(torch.cuda.memory_reserved()/1e9, 2))
print("Params:", sum(p.numel() for p in model.parameters())/1e9, "B")
del model
torch.cuda.empty_cache()
print("SMOKE_OK")