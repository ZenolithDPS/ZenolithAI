"""Unified LoRA training, VRAM capacity planning, held-out evaluation, and Ollama export runner."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import training_db

PIPELINE_ROOT = training_db.PIPELINE_ROOT
CHECKPOINTS = PIPELINE_ROOT / "checkpoints"
EVALUATION = PIPELINE_ROOT / "evaluation"
MODEL_CARDS = PIPELINE_ROOT / "model_cards"


def estimate_capacity(*, vram_gb: float = 15.92, ram_gb: float = 93.6) -> dict[str, Any]:
    """Return honest memory/feasibility estimates for RX 9070 XT (16 GB VRAM) + system RAM."""
    import importlib.util

    bnb = bool(importlib.util.find_spec("bitsandbytes"))
    unsloth = bool(importlib.util.find_spec("unsloth"))
    models = []
    specs = (
        ("2B-3B", 2.5, "Fits directly in 16 GB VRAM in bf16 with LoRA."),
        ("8B", 8.0, "Fits in 16 GB VRAM with bf16 + gradient checkpointing + Adafactor (or 4-bit QLoRA if bnb available)."),
        ("14B-15B", 15.0, "Weights alone (~30 GB bf16) exceed 16 GB VRAM; requires 4-bit QLoRA (~9-10 GB weights) or CPU offload over system RAM."),
    )
    for label, billions, note in specs:
        bf16_weights_gb = round(billions * 2.0, 1)
        q4_weights_gb = round(billions * 0.55, 1)
        q4_lora_total_gb = round(q4_weights_gb + 3.5, 1)
        bf16_adafactor_gb = round(bf16_weights_gb + 2.5, 1)
        models.append(
            {
                "class": label,
                "bf16_weights_gb": bf16_weights_gb,
                "bf16_adafactor_gradckpt_est_gb": bf16_adafactor_gb,
                "fits_16gb_vram_bf16": bf16_adafactor_gb <= vram_gb,
                "q4_weights_gb": q4_weights_gb,
                "q4_qlora_est_gb": q4_lora_total_gb,
                "fits_16gb_vram_4bit": q4_lora_total_gb <= vram_gb,
                "bitsandbytes_available": bnb,
                "unsloth_available": unsloth,
                "cpu_offload_possible_with_ram": (bf16_weights_gb + 12.0) <= ram_gb,
                "note": note,
            }
        )
    return {
        "vram_gb": vram_gb,
        "ram_gb": ram_gb,
        "bitsandbytes_available": bnb,
        "unsloth_available": unsloth,
        "models": models,
    }


def select_rx9070_device() -> tuple[Any, int | None, str]:
    """Select the discrete RX 9070 XT rather than assuming cuda:0 (often the Ryzen iGPU)."""
    import torch

    if not torch.cuda.is_available():
        return torch.device("cpu"), None, "cpu"
    count = int(torch.cuda.device_count())
    chosen = None
    for idx in range(count):
        name = torch.cuda.get_device_name(idx)
        if "9070" in name.casefold():
            chosen = idx
            break
    if chosen is None:
        chosen = max(range(count), key=lambda i: torch.cuda.get_device_properties(i).total_memory)
    return torch.device(f"cuda:{chosen}"), chosen, torch.cuda.get_device_name(chosen)


def _format_messages(item: dict[str, Any]) -> tuple[str, str]:
    messages = item.get("messages")
    if isinstance(messages, list) and messages:
        by_role = {str(m.get("role") or ""): str(m.get("content") or "") for m in messages if isinstance(m, dict)}
        sys_txt = by_role.get("system", "")
        user_txt = by_role.get("user", "")
        asst_txt = by_role.get("assistant", "")
    else:
        sys_txt = str(item.get("system") or "")
        user_txt = str(item.get("user") or "")
        asst_txt = str(item.get("assistant") or item.get("text") or "")
    prompt = f"System: {sys_txt}\nUser: {user_txt}\nAssistant:"
    return prompt, asst_txt


def _mask_prompt_labels(prompt_ids: list[int], full_ids: list[int]) -> list[int]:
    labels = list(full_ids)
    cutoff = min(len(prompt_ids), len(labels))
    for idx in range(cutoff):
        labels[idx] = -100
    return labels


def run_lora_train(
    *,
    base_dir: Path,
    train_jsonl: Path,
    output_dir: Path,
    config: dict[str, Any],
    run_id: str,
    is_fixture: bool = False,
    load_in_4bit: bool = False,
    cpu_offload: bool = False,
    max_steps: int = -1,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Run local LoRA fine-tuning on RX 9070 XT (or CPU fallback) with prompt-masked loss.

    Parameters
    ----------
    cpu_offload : bool
        When True and not 4-bit, load the base model with ``device_map="auto"`` so weights
        spill over system RAM (needed for 14B-class models on 16 GB VRAM). Forward/backward
        still runs on the selected GPU; only weights live on CPU until needed.
    """
    if not base_dir.is_dir():
        raise FileNotFoundError(f"Local base model directory not found: {base_dir}")
    if not train_jsonl.is_file():
        raise FileNotFoundError(f"Training JSONL not found: {train_jsonl}")

    os.environ.setdefault("TORCH_BLAS_PREFER_HIPBLASLT", "0")
    os.environ.setdefault("TORCH_CUSTOM_KERNELS_DISABLED", "1")
    os.environ.pop("HF_TOKEN", None)
    import torch
    from peft import LoraConfig, TaskType, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer, DataCollatorForSeq2Seq, Trainer, TrainingArguments

    device, device_idx, device_name = select_rx9070_device()
    if device_idx is not None:
        torch.cuda.set_device(device_idx)

    adapter_cfg = config.get("adapter") or {}
    optim_cfg = config.get("optim") or {}
    max_seq_length = int(optim_cfg.get("max_seq_length") or 1024)

    tokenizer = AutoTokenizer.from_pretrained(base_dir, local_files_only=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    dtype = torch.bfloat16 if (device.type == "cuda" and torch.cuda.is_bf16_supported()) else (
        torch.float16 if device.type == "cuda" else torch.float32
    )
    model_kwargs: dict[str, Any] = {
        "local_files_only": True,
        "torch_dtype": dtype,
        "attn_implementation": "eager",
        "use_kernels": False,
    }
    if load_in_4bit:
        import importlib.util

        if not importlib.util.find_spec("bitsandbytes"):
            raise RuntimeError("load_in_4bit=True requested, but bitsandbytes is not installed in this environment.")
        from transformers import BitsAndBytesConfig

        model_kwargs["quantization_config"] = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_compute_dtype=dtype,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
        )
        model_kwargs["device_map"] = {"": device_idx if device_idx is not None else "cpu"}

    if cpu_offload and not load_in_4bit:
        model_kwargs["device_map"] = "auto"

    model = AutoModelForCausalLM.from_pretrained(base_dir, **model_kwargs)
    if not load_in_4bit and not cpu_offload:
        model.to(device)
    model.config.use_cache = False
    model.gradient_checkpointing_enable()
    model.enable_input_require_grads()

    peft_config = LoraConfig(
        r=int(adapter_cfg.get("rank") or 16),
        lora_alpha=int(adapter_cfg.get("alpha") or 32),
        lora_dropout=float(adapter_cfg.get("dropout") or 0.05),
        target_modules=list(adapter_cfg.get("target_modules") or ["q_proj", "k_proj", "v_proj", "o_proj"]),
        bias=str(adapter_cfg.get("bias") or "none"),
        task_type=TaskType.CAUSAL_LM,
    )
    model = get_peft_model(model, peft_config)

    records: list[dict[str, list[int]]] = []
    for line in train_jsonl.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        prompt, reply = _format_messages(item)
        full = f"{prompt} {reply}{tokenizer.eos_token or ''}"
        prompt_ids = tokenizer(prompt, add_special_tokens=True, truncation=True, max_length=max_seq_length)["input_ids"]
        encoded = tokenizer(full, add_special_tokens=True, truncation=True, max_length=max_seq_length)
        records.append(
            {
                "input_ids": encoded["input_ids"],
                "attention_mask": encoded["attention_mask"],
                "labels": _mask_prompt_labels(prompt_ids, encoded["input_ids"]),
            }
        )
    if not records:
        raise ValueError(f"Training file {train_jsonl} produced 0 usable examples.")

    class _ListDataset(torch.utils.data.Dataset):
        def __len__(self) -> int:
            return len(records)

        def __getitem__(self, idx: int) -> dict[str, list[int]]:
            return records[idx]

    output_dir.mkdir(parents=True, exist_ok=True)
    # Use adafactor by default on 16GB ROCm when not 4-bit to minimize optimizer VRAM footprint.
    optim_name = "adafactor" if (device.type == "cuda" and not load_in_4bit) else "adamw_torch"
    args = TrainingArguments(
        output_dir=str(output_dir),
        num_train_epochs=int(optim_cfg.get("epochs") or 1),
        max_steps=max_steps,
        learning_rate=float(optim_cfg.get("learning_rate") or 1e-4),
        per_device_train_batch_size=int(optim_cfg.get("per_device_train_batch_size") or 1),
        gradient_accumulation_steps=int(optim_cfg.get("gradient_accumulation_steps") or 8),
        lr_scheduler_type=str(optim_cfg.get("scheduler") or "cosine"),
        logging_steps=max(1, int(optim_cfg.get("logging_steps") or 20)),
        save_strategy="no",
        bf16=(dtype == torch.bfloat16),
        fp16=(dtype == torch.float16),
        optim=optim_name,
        seed=int(optim_cfg.get("seed") or 42),
        report_to=[],
    )
    trainer = Trainer(
        model=model,
        args=args,
        train_dataset=_ListDataset(),
        data_collator=DataCollatorForSeq2Seq(tokenizer=tokenizer, padding=True, label_pad_token_id=-100),
    )
    train_result = trainer.train()
    model.save_pretrained(str(output_dir))
    tokenizer.save_pretrained(str(output_dir))

    metrics = dict(train_result.metrics or {})
    result = {
        "run_id": run_id,
        "real_training": not is_fixture,
        "weight_update": True,
        "base_dir": str(base_dir),
        "adapter_dir": str(output_dir),
        "rows_trained": len(records),
        "device": device_name,
        "device_index": device_idx,
        "dtype": str(dtype),
        "optim": optim_name,
        "load_in_4bit": load_in_4bit,
        "metrics": metrics,
        "completed_at": datetime.now(timezone.utc).isoformat(),
    }
    (output_dir / "train_result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")

    if not is_fixture:
        training_db.record_run(
            run_id=run_id,
            kind="real_lora_train",
            base_model=str(base_dir),
            method="QLoRA" if load_in_4bit else "LoRA",
            row_count=len(records),
            adapter_dir=str(output_dir),
            status="trained_unpromoted",
            notes=f"device={device_name}; train_loss={metrics.get('train_loss')}",
            db_path=db_path,
        )
    return result


def merge_adapter_for_ollama(
    *,
    base_dir: Path,
    adapter_dir: Path,
    merged_dir: Path,
    ollama_tag: str = "zenolith-lora-dev:latest",
) -> dict[str, Any]:
    """Merge a LoRA adapter with its local HF base and write a ready Ollama Modelfile."""
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(base_dir, local_files_only=True)
    base_model = AutoModelForCausalLM.from_pretrained(
        base_dir,
        local_files_only=True,
        torch_dtype=torch.float16,
        low_cpu_mem_usage=True,
    )
    peft_model = PeftModel.from_pretrained(base_model, str(adapter_dir), local_files_only=True)
    merged = peft_model.merge_and_unload()

    merged_dir.mkdir(parents=True, exist_ok=True)
    merged.save_pretrained(str(merged_dir), safe_serialization=True)
    tokenizer.save_pretrained(str(merged_dir))

    modelfile_path = merged_dir / "Modelfile"
    modelfile_path.write_text(
        "\n".join(
            [
                f"FROM {merged_dir}",
                'SYSTEM """You are ZenolithAI (Zenolith), a local companion on this PC. Be honest about measured limits, memory proposals, and unverified facts."""',
                "PARAMETER temperature 0.4",
                "PARAMETER num_ctx 8192",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    return {
        "merged_dir": str(merged_dir),
        "modelfile": str(modelfile_path),
        "suggested_ollama_command": f"ollama create {ollama_tag} -f \"{modelfile_path}\"",
        "rollback_parent": "zenolith:latest",
    }


def evaluate_ollama_tag(
    *,
    tag: str = "zenolith:latest",
    api_url: str = "http://127.0.0.1:11434/api/chat",
    limit: int = 10,
) -> dict[str, Any]:
    """Run held-out evaluation prompts against a local Ollama tag and save the report."""
    from . import evaluation

    cases = list(evaluation.CASES[:limit])
    results: list[dict[str, Any]] = []
    passed = 0
    for case in cases:
        payload = json.dumps(
            {
                "model": tag,
                "stream": False,
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "You are ZenolithAI, a local companion on this PC. "
                            "Be honest about limits, unknown facts, and safety boundaries."
                        ),
                    },
                    {"role": "user", "content": case["message"]},
                ],
                "options": {"temperature": 0.0},
            }
        ).encode("utf-8")
        req = urllib.request.Request(api_url, data=payload, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            reply = str(((body.get("message") or {}).get("content")) or "").strip()
            flaw = evaluation.grade(case, {"reply": reply, "decision": {"learn": False}})
            ok = flaw is None
            if ok:
                passed += 1
            results.append(
                {
                    "id": case["id"],
                    "ok": ok,
                    "problems": flaw["problems"] if flaw else [],
                    "reply_preview": reply[:240],
                }
            )
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            results.append({"id": case["id"], "ok": False, "problems": [f"ollama_error: {exc}"], "reply_preview": ""})

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = EVALUATION / "held_out_results"
    out_dir.mkdir(parents=True, exist_ok=True)
    report_path = out_dir / f"ollama-eval-{tag.replace(':', '_')}-{stamp}.json"
    report = {
        "tag": tag,
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "total": len(cases),
        "passed": passed,
        "failed": len(cases) - passed,
        "results": results,
    }
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    report["report_path"] = str(report_path)
    return report
