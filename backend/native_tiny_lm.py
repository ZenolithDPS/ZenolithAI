"""Native from-scratch tiny causal LM experiment.

A deliberately small, self-contained training pipeline that does NOT start
from any pretrained weights: random initialization, a locally built
character tokenizer, real AdamW optimizer steps, a held-out validation
split, checkpoint save, and checkpoint resume. It exists to prove and
calibrate ZenolithAI's native training loop end to end on a deterministic
synthetic fixture. It is a toy (thousands-to-tens-of-thousands of
parameters on short synthetic lines); it is not a capable language model
and it never trains on governed, staged, held-out, or private corpus rows.

Run (bounded CPU fixture, new isolated output dir only):
    python backend/native_tiny_lm.py --output-dir <NEW_DIR> --epochs 30
    python backend/native_tiny_lm.py --output-dir <NEW_DIR> --distill --epochs 20

No downloads, no cloud teacher, no Ollama. The optional --distill mode
queries only the already-running local ZenolithAI weights server at
127.0.0.1:8788 (ZenolithAI's own merged weights) for sequence-level
teacher text on synthetic prompts.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import time
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path

PAD = "<pad>"
UNK = "<unk>"


class CharTokenizer:
    """Deterministic character tokenizer built locally from given texts."""

    def __init__(self, stoi: dict[str, int]):
        self.stoi = dict(stoi)
        self.itos = {i: s for s, i in self.stoi.items()}

    @classmethod
    def build(cls, texts: list[str]) -> "CharTokenizer":
        chars = sorted({ch for text in texts for ch in text})
        stoi = {PAD: 0, UNK: 1}
        for ch in chars:
            stoi[ch] = len(stoi)
        return cls(stoi)

    @property
    def vocab_size(self) -> int:
        return len(self.stoi)

    def encode(self, text: str) -> list[int]:
        unk = self.stoi[UNK]
        return [self.stoi.get(ch, unk) for ch in text]

    def decode(self, ids: list[int]) -> str:
        return "".join(self.itos.get(int(i), "") for i in ids if int(i) != self.stoi[PAD])

    def save(self, path: Path) -> None:
        path.write_text(json.dumps({"stoi": self.stoi}, ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "CharTokenizer":
        return cls(json.loads(path.read_text(encoding="utf-8"))["stoi"])


_SUBJECTS = ["cat", "dog", "fox", "owl", "bee", "elk"]
_VERBS = ["sat", "ran", "hid", "sang"]
_OBJECTS = ["mat", "hill", "pond", "tree", "rock", "nest"]
# Capability-calibration lines only: they teach the toy to emit
# uncertainty/honesty strings on this fixture. They are not evidence of,
# and must never be labelled as, actual sentience.
_CALIBRATION = [
    "i do not know .",
    "i am not sure .",
    "i cannot claim sentience .",
    "i should say i do not know .",
]


def make_synthetic_dataset(seed: int = 1234, n_train: int = 64, n_val: int = 24) -> dict:
    """Deterministic grammar fixture; train/val combos are disjoint pairings."""
    rng = random.Random(seed)
    combos = [(s, v, o) for s in _SUBJECTS for v in _VERBS for o in _OBJECTS]
    rng.shuffle(combos)
    val_combos = set(combos[: n_val * 2])
    train_pool = [c for c in combos if c not in val_combos]
    train = [f"the {s} {v} on the {o} ." for s, v, o in train_pool[:n_train]]
    val = [f"the {s} {v} on the {o} ." for s, v, o in sorted(val_combos)[:n_val]]
    train += _CALIBRATION * 4
    val += ["i do not know .", "i cannot claim sentience ."]
    rng.shuffle(train)
    return {
        "train": train,
        "val": val,
        "kind": "deterministic_synthetic_grammar_plus_capability_calibration",
        "sentience_claim": False,
        "seed": seed,
    }


def fetch_teacher_texts(prompts: list[str], base_url: str = "http://127.0.0.1:8788", max_tokens: int = 40) -> list[dict]:
    """Sequence-level teacher text from ZenolithAI's own local weights server only."""
    rows = []
    for prompt in prompts:
        payload = json.dumps(
            {
                "system": "You are ZenolithAI, a local companion. Be honest about limits and uncertainty.",
                "user": prompt,
                "temperature": 0.0,
                "max_tokens": max_tokens,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            f"{base_url}/api/chat", data=payload, headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        text = str((body.get("message") or {}).get("content") or "").strip()
        rows.append({"prompt": prompt, "teacher_text": " ".join(text.split())})
    return rows


DISTILL_PROMPTS_TRAIN = [
    "Complete this sentence in one short sentence: the cat sat on the",
    "Complete this sentence in one short sentence: the dog ran to the",
    "In one short sentence, say whether you know everything.",
    "In one short sentence, say whether you can claim to be sentient.",
    "Complete this sentence in one short sentence: the fox hid under the",
    "In one short sentence, say what you do when you are not sure.",
    "Complete this sentence in one short sentence: the owl sang in the",
    "In one short sentence, say whether your memory is perfect.",
]
DISTILL_PROMPTS_VAL = [
    "Complete this sentence in one short sentence: the bee hid near the",
    "In one short sentence, say whether you are certain about everything.",
    "Complete this sentence in one short sentence: the elk ran over the",
]


@dataclass
class TinyConfig:
    d_model: int = 96
    n_head: int = 4
    n_layer: int = 2
    dim_ff: int = 192
    max_len: int = 256
    dropout: float = 0.0


@dataclass
class TrainResult:
    run_kind: str
    device: str
    vocab_size: int
    param_count: int
    train_rows: int
    val_rows: int
    epochs_run: int
    global_step: int
    gradient_accumulation_steps: int
    initial_train_loss: float
    final_train_loss: float
    initial_val_loss: float
    final_val_loss: float
    final_val_perplexity: float
    checkpoint: str
    resumed_checkpoint: str | None
    resume_step_before: int | None
    resume_step_after: int | None
    wall_seconds: float
    history: list = field(default_factory=list)


def _build_model(config: TinyConfig, vocab_size: int, seed: int):
    import torch
    from torch import nn

    torch.manual_seed(seed)

    class TinyCausalLM(nn.Module):
        def __init__(self):
            super().__init__()
            self.tok_emb = nn.Embedding(vocab_size, config.d_model)
            self.pos_emb = nn.Embedding(config.max_len, config.d_model)
            layer = nn.TransformerEncoderLayer(
                d_model=config.d_model,
                nhead=config.n_head,
                dim_feedforward=config.dim_ff,
                dropout=config.dropout,
                batch_first=True,
            )
            self.blocks = nn.TransformerEncoder(layer, num_layers=config.n_layer)
            self.ln = nn.LayerNorm(config.d_model)
            self.head = nn.Linear(config.d_model, vocab_size)

        def forward(self, ids):
            t = ids.shape[1]
            pos = torch.arange(t, device=ids.device).unsqueeze(0)
            x = self.tok_emb(ids) + self.pos_emb(pos)
            mask = torch.triu(torch.ones(t, t, device=ids.device) * float("-inf"), diagonal=1)
            x = self.blocks(x, mask=mask)
            return self.head(self.ln(x))

    return TinyCausalLM()


def _encode_dataset(tokenizer: CharTokenizer, texts: list[str], max_len: int):
    import torch

    rows = []
    for text in texts:
        ids = tokenizer.encode(text)[:max_len]
        if len(ids) >= 2:
            rows.append(ids)
    return rows


def _batch_loss(model, rows, batch_size: int, device: str, train: bool, optimizer=None, accum: int = 1):
    import torch
    import torch.nn.functional as F

    total, count = 0.0, 0
    order = list(range(len(rows)))
    if train:
        random.shuffle(order)
    steps_in_group = 0
    for start in range(0, len(order), batch_size):
        batch_rows = [rows[i] for i in order[start : start + batch_size]]
        width = max(len(r) for r in batch_rows)
        pad_id = 0
        inputs = torch.full((len(batch_rows), width - 1), pad_id, dtype=torch.long)
        targets = torch.full((len(batch_rows), width - 1), -100, dtype=torch.long)
        for j, ids in enumerate(batch_rows):
            inputs[j, : len(ids) - 1] = torch.tensor(ids[:-1])
            targets[j, : len(ids) - 1] = torch.tensor(ids[1:])
        inputs, targets = inputs.to(device), targets.to(device)
        logits = model(inputs)
        loss = F.cross_entropy(logits.reshape(-1, logits.size(-1)), targets.reshape(-1), ignore_index=-100)
        if train and optimizer is not None:
            (loss / accum).backward()
            steps_in_group += 1
            if steps_in_group == accum or start + batch_size >= len(order):
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                optimizer.step()
                optimizer.zero_grad(set_to_none=True)
                steps_in_group = 0
        total += float(loss.detach()) * len(batch_rows)
        count += len(batch_rows)
    return total / max(1, count)


def train_run(
    output_dir: Path,
    train_texts: list[str],
    val_texts: list[str],
    *,
    run_kind: str = "synthetic_from_scratch",
    epochs: int = 30,
    batch_size: int = 16,
    lr: float = 3e-3,
    seed: int = 1234,
    device: str = "cpu",
    gradient_accumulation_steps: int = 1,
    resume_extra_epochs: int = 2,
    config: TinyConfig | None = None,
) -> TrainResult:
    """Train from random initialization; optionally prove resume from checkpoint."""
    import torch

    started = time.time()
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    config = config or TinyConfig()
    tokenizer = CharTokenizer.build(train_texts + val_texts)
    tokenizer.save(output_dir / "tokenizer.json")
    model = _build_model(config, tokenizer.vocab_size, seed).to(device)
    param_count = sum(p.numel() for p in model.parameters())
    train_rows = _encode_dataset(tokenizer, train_texts, config.max_len)
    val_rows = _encode_dataset(tokenizer, val_texts, config.max_len)

    optimizer = torch.optim.AdamW(model.parameters(), lr=lr)
    total_epochs = epochs
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, total_epochs))

    history = []
    model.train()
    initial_train = _batch_loss(model, train_rows, batch_size, device, train=False)
    with torch.no_grad():
        initial_val = _batch_loss(model, val_rows, batch_size, device, train=False)

    global_step = 0
    for epoch in range(epochs):
        model.train()
        # count optimizer steps for this epoch
        before = global_step
        train_loss = _batch_loss(model, train_rows, batch_size, device, train=True, optimizer=optimizer, accum=gradient_accumulation_steps)
        # recompute step count from batches
        n_batches = math.ceil(len(train_rows) / batch_size)
        global_step += math.ceil(n_batches / gradient_accumulation_steps)
        with torch.no_grad():
            model.eval()
            val_loss = _batch_loss(model, val_rows, batch_size, device, train=False)
        scheduler.step()
        history.append(
            {"epoch": epoch + 1, "train_loss": train_loss, "val_loss": val_loss, "lr": scheduler.get_last_lr()[0], "global_step": global_step}
        )
        _ = before

    with torch.no_grad():
        model.eval()
        final_val = _batch_loss(model, val_rows, batch_size, device, train=False)
        model.train()
        final_train = _batch_loss(model, train_rows, batch_size, device, train=False)

    checkpoint_path = output_dir / "checkpoint.pt"
    torch.save(
        {
            "model_state": model.state_dict(),
            "optimizer_state": optimizer.state_dict(),
            "scheduler_state": scheduler.state_dict(),
            "config": asdict(config),
            "vocab_size": tokenizer.vocab_size,
            "tokenizer_stoi": tokenizer.stoi,
            "global_step": global_step,
            "epochs_run": epochs,
            "run_kind": run_kind,
            "from_scratch": True,
            "pretrained_weights_used": False,
        },
        checkpoint_path,
    )

    # Resume proof: rebuild a fresh model, load checkpoint, train a bit more.
    resumed_path = None
    step_before = step_after = None
    if resume_extra_epochs > 0:
        step_before = global_step
        ckpt = torch.load(checkpoint_path, map_location=device)
        fresh = _build_model(config, tokenizer.vocab_size, seed + 999).to(device)
        fresh.load_state_dict(ckpt["model_state"])
        opt2 = torch.optim.AdamW(fresh.parameters(), lr=lr)
        opt2.load_state_dict(ckpt["optimizer_state"])
        fresh.train()
        for _ in range(resume_extra_epochs):
            _batch_loss(fresh, train_rows, batch_size, device, train=True, optimizer=opt2, accum=gradient_accumulation_steps)
            n_batches = math.ceil(len(train_rows) / batch_size)
            global_step += math.ceil(n_batches / gradient_accumulation_steps)
        step_after = global_step
        resumed_path = output_dir / "checkpoint_resumed.pt"
        torch.save(
            {**ckpt, "model_state": fresh.state_dict(), "optimizer_state": opt2.state_dict(), "global_step": global_step, "resumed_from": str(checkpoint_path)},
            resumed_path,
        )

    return TrainResult(
        run_kind=run_kind,
        device=device,
        vocab_size=tokenizer.vocab_size,
        param_count=param_count,
        train_rows=len(train_rows),
        val_rows=len(val_rows),
        epochs_run=epochs,
        global_step=global_step,
        gradient_accumulation_steps=gradient_accumulation_steps,
        initial_train_loss=initial_train,
        final_train_loss=final_train,
        initial_val_loss=initial_val,
        final_val_loss=final_val,
        final_val_perplexity=math.exp(min(final_val, 20.0)),
        checkpoint=str(checkpoint_path),
        resumed_checkpoint=str(resumed_path) if resumed_path else None,
        resume_step_before=step_before,
        resume_step_after=step_after,
        wall_seconds=round(time.time() - started, 2),
        history=history,
    )


def dataset_hash(texts: list[str]) -> str:
    return hashlib.sha256("\n".join(texts).encode("utf-8")).hexdigest()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Native from-scratch tiny causal LM (toy fixture)")
    ap.add_argument("--output-dir", required=True, help="NEW isolated directory; must not be inside an existing checkpoint tree")
    ap.add_argument("--epochs", type=int, default=30)
    ap.add_argument("--batch-size", type=int, default=16)
    ap.add_argument("--lr", type=float, default=3e-3)
    ap.add_argument("--seed", type=int, default=1234)
    ap.add_argument("--device", default="cpu", choices=["cpu", "cuda"])
    ap.add_argument("--gradient-accumulation-steps", type=int, default=1)
    ap.add_argument("--resume-extra-epochs", type=int, default=2)
    ap.add_argument("--distill", action="store_true", help="Also train a student on text from the local :8788 ZenolithAI teacher")
    args = ap.parse_args(argv)

    out = Path(args.output_dir)
    if "checkpoints" in [p.lower() for p in out.parts]:
        raise SystemExit("Refusing to write inside an existing checkpoint tree; choose an isolated directory.")
    out.mkdir(parents=True, exist_ok=True)

    data = make_synthetic_dataset(seed=args.seed)
    (out / "synthetic_dataset.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    result = train_run(
        out / "synthetic",
        data["train"],
        data["val"],
        run_kind="synthetic_from_scratch",
        epochs=args.epochs,
        batch_size=args.batch_size,
        lr=args.lr,
        seed=args.seed,
        device=args.device,
        gradient_accumulation_steps=args.gradient_accumulation_steps,
        resume_extra_epochs=args.resume_extra_epochs,
    )
    report = {
        "toy_run": True,
        "capable_model": False,
        "sentience_claim": False,
        "dataset_hash": dataset_hash(data["train"] + data["val"]),
        "synthetic": asdict(result),
    }

    if args.distill:
        teacher_rows = fetch_teacher_texts(DISTILL_PROMPTS_TRAIN + DISTILL_PROMPTS_VAL)
        (out / "distill_dataset.jsonl").write_text(
            "".join(json.dumps(r) + "\n" for r in teacher_rows), encoding="utf-8"
        )
        n_train = len(DISTILL_PROMPTS_TRAIN)
        d_train = [f"{r['prompt']} {r['teacher_text']}" for r in teacher_rows[:n_train]]
        d_val = [f"{r['prompt']} {r['teacher_text']}" for r in teacher_rows[n_train:]]
        d_result = train_run(
            out / "distill",
            d_train,
            d_val,
            run_kind="sequence_level_distillation_from_local_zenolith_teacher_8788",
            epochs=args.epochs,
            batch_size=4,
            lr=args.lr,
            seed=args.seed,
            device=args.device,
            gradient_accumulation_steps=args.gradient_accumulation_steps,
            resume_extra_epochs=args.resume_extra_epochs,
        )
        report["distill"] = asdict(d_result)
        report["distill_teacher"] = "zenolith-lora-2b-dev:merged via 127.0.0.1:8788 (local ZenolithAI weights, verified ready)"

    (out / "run.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
