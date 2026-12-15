"""One-step 4-bit LoRA on the RX 9070 XT. This does not train Zenolith and does not record a score."""

from __future__ import annotations

import os
import sys

# Device 0 on this PC is the other AMD GPU. Device 1 is the RX 9070 XT.
os.environ["CUDA_VISIBLE_DEVICES"] = "1"

OUT = sys.argv[1] if len(sys.argv) > 1 else "stack-check-adapter"
MODEL = sys.argv[2] if len(sys.argv) > 2 else (
    r"C:\Users\DaeliaCyberPunk\.cache\huggingface\hub\models--unsloth--Qwen3.5-2B"
    r"\snapshots\fffbc0d8711cf87df6d1f97938c5e50ef94aadc7"
)


def main() -> int:
    import torch
    from unsloth import FastLanguageModel

    name = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "none"
    if "9070" not in name:
        print("expected the RX 9070 XT, saw", name)
        return 2
    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=MODEL,
        max_seq_length=256,
        load_in_4bit=True,
        dtype=None,
    )
    model = FastLanguageModel.get_peft_model(
        model,
        r=8,
        lora_alpha=16,
        lora_dropout=0,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
        bias="none",
        use_gradient_checkpointing="unsloth",
    )
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    texts = [
        "User: Say hello locally.\nAssistant: Hello. I am here on this PC.",
        "User: What is a checksum?\nAssistant: A checksum is a short hash of the bytes.",
    ]
    batch = tokenizer(texts, padding=True, truncation=True, max_length=256, return_tensors="pt")
    batch = {key: value.to(model.device) for key, value in batch.items()}
    labels = batch["input_ids"].clone()
    labels[labels == tokenizer.pad_token_id] = -100
    batch["labels"] = labels
    model.train()
    loss = model(**batch).loss
    loss.backward()
    print("device", name)
    print("quantized", True)
    print("loss", float(loss.detach().cpu()))
    print("zenolith_trained", False)
    print("scores", None)
    os.makedirs(OUT, exist_ok=True)
    model.save_pretrained(OUT)
    print("adapter", os.path.abspath(OUT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
