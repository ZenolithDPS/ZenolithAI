"""LoRA adapter training. Held-out rows never enter the training file, and a short dataset cannot start a run."""

from __future__ import annotations

import json
from pathlib import Path

from .training_milestones import (
    HELD_OUT_MAX,
    HELD_OUT_MIN,
    LORA_PLAN,
    TRAINING_FLOOR,
    report,
)
from .vault import store_root


def candidate_dir() -> Path:
    return store_root() / "training-data" / "adapters" / "candidate"


def train_export_path() -> Path:
    return candidate_dir() / "train.jsonl"


def run_record_path() -> Path:
    return candidate_dir() / "run.json"


def _approved_rows() -> tuple[list[dict], list[dict]]:
    from .training_milestones import _read

    data = _read()
    training = []
    held = []
    for item in data.get("examples") or []:
        if not isinstance(item, dict):
            continue
        if item.get("split") == "held-out":
            held.append(item)
        elif item.get("split") == "training" and item.get("human_reviewed"):
            training.append(item)
    return training, held


def _message_row(item: dict) -> dict:
    return {
        "id": item.get("id"),
        "messages": [
            {"role": "system", "content": str(item.get("system") or "")},
            {"role": "user", "content": str(item.get("user") or "")},
            {"role": "assistant", "content": str(item.get("assistant") or item.get("text") or "")},
        ],
    }


def export_training_file() -> dict:
    """Write approved training rows only. The poor reply and the held-out file stay out."""
    training, held = _approved_rows()
    held_ids = {str(item.get("id")) for item in held}
    rows = []
    for item in training:
        if str(item.get("id")) in held_ids:
            continue
        row = _message_row(item)
        blob = json.dumps(row)
        if "poor_response" in blob or item.get("split") == "held-out":
            continue
        rows.append(row)
    path = train_export_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    return {"path": str(path), "rows": len(rows), "held_out_excluded": len(held_ids)}


def _libraries_ready() -> bool:
    try:
        import peft  # noqa: F401
        import torch  # noqa: F401
        import transformers  # noqa: F401
    except ImportError:
        return False
    return True


def _mask_labels(prompt_ids: list[int], full_ids: list[int]) -> list[int]:
    labels = list(full_ids)
    cutoff = min(len(prompt_ids), len(labels))
    for index in range(cutoff):
        labels[index] = -100
    return labels


def train_qlora(base: Path, train_file: Path, output: Path, config: dict) -> dict:
    """Fit a LoRA adapter on a local base. This does not download weights and does not score the model."""
    import torch
    from peft import LoraConfig, TaskType, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer, Trainer, TrainingArguments

    tokenizer = AutoTokenizer.from_pretrained(base, local_files_only=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    dtype = torch.float16 if torch.cuda.is_available() else torch.float32
    model = AutoModelForCausalLM.from_pretrained(base, local_files_only=True, torch_dtype=dtype)
    model = get_peft_model(
        model,
        LoraConfig(
            r=int(config["rank"]),
            lora_alpha=int(config["alpha"]),
            lora_dropout=float(config["dropout"]),
            target_modules=list(config["target_modules"]),
            bias="none",
            task_type=TaskType.CAUSAL_LM,
        ),
    )
    features = {"input_ids": [], "attention_mask": [], "labels": []}
    for line in train_file.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        messages = item.get("messages") or []
        by_role = {msg.get("role"): msg.get("content") or "" for msg in messages}
        prompt = f"System: {by_role.get('system', '')}\nUser: {by_role.get('user', '')}\nAssistant:"
        full = prompt + " " + str(by_role.get("assistant") or "")
        prompt_ids = tokenizer(prompt, add_special_tokens=True)["input_ids"]
        encoded = tokenizer(full, add_special_tokens=True, truncation=True, max_length=1024)
        features["input_ids"].append(encoded["input_ids"])
        features["attention_mask"].append(encoded["attention_mask"])
        features["labels"].append(_mask_labels(prompt_ids, encoded["input_ids"]))

    class TextSet(torch.utils.data.Dataset):
        def __len__(self):
            return len(features["input_ids"])

        def __getitem__(self, index):
            return {key: torch.tensor(values[index]) for key, values in features.items()}

    output.mkdir(parents=True, exist_ok=True)
    trainer = Trainer(
        model=model,
        args=TrainingArguments(
            output_dir=str(output),
            num_train_epochs=int(config["epochs"]),
            learning_rate=float(config["learning_rate"]),
            per_device_train_batch_size=1,
            logging_steps=50,
            save_strategy="no",
            report_to=[],
        ),
        train_dataset=TextSet(),
    )
    trainer.train()
    model.save_pretrained(output)
    return {
        "weight_update": True,
        "adapter_dir": str(output),
        "base_left_untouched": True,
        "scores": None,
        "device": "cuda" if torch.cuda.is_available() else "cpu",
    }


def start_lora(base_path: Path | None = None, train_fn=None) -> dict:
    """Prepare the export and start LoRA only when the milestone gate and a local base are both present."""
    body = report()
    ready = body["dataset_readiness"]
    milestone = body["milestones"][0]
    problems = []
    if int(ready["approved_training_examples"]) < TRAINING_FLOOR:
        problems.append(
            f"Approved training examples are {ready['approved_training_examples']} of {TRAINING_FLOOR}."
        )
    held = int(ready["held_out_examples"])
    if not HELD_OUT_MIN <= held <= HELD_OUT_MAX:
        problems.append(f"Held-out examples are {held}. The separate set must stay between {HELD_OUT_MIN} and {HELD_OUT_MAX}.")
    if milestone.get("missing_categories") or milestone.get("missing_topics"):
        problems.append("Category or topic coverage is still incomplete.")
    base = Path(base_path) if base_path else None
    if base is None or not base.exists():
        problems.append("No local base checkpoint is available for the LoRA adapter.")
    if train_fn is None and not _libraries_ready():
        problems.append("LoRA libraries are not installed. torch, transformers, and peft are required.")
    exported = export_training_file()
    record = {
        "method": LORA_PLAN["method"],
        "configuration": dict(LORA_PLAN),
        "dataset_checksum": ready["dataset_checksum"],
        "dataset_version": body["preservation"]["dataset_version"],
        "train_file": exported["path"],
        "train_rows": exported["rows"],
        "held_out_excluded": exported["held_out_excluded"],
        "held_out_used_for_training": False,
        "adapter_version": None,
        "scores": None,
        "weight_update": False,
        "started": False,
        "base": str(base) if base else None,
        "problems": problems,
        "locked_adapter_promoted": False,
    }
    if problems:
        _write_run(record)
        return record
    output = candidate_dir() / "adapter"
    runner = train_fn or train_qlora
    trained = runner(base, train_export_path(), output, dict(LORA_PLAN))
    record["started"] = True
    record["weight_update"] = bool(trained.get("weight_update"))
    record["adapter_dir"] = trained.get("adapter_dir")
    record["scores"] = None
    record["device"] = trained.get("device")
    _write_run(record)
    return record


def _write_run(record: dict) -> None:
    path = run_record_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2), encoding="utf-8")
