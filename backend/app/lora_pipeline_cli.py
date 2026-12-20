"""CLI for ZenolithAI LoRA pipeline (db / validate / gpu / capacity / dry-run / train / eval / merge).

Examples:
  python -m app.lora_pipeline_cli db-sync
  python -m app.lora_pipeline_cli db-stats
  python -m app.lora_pipeline_cli capacity
  python -m app.lora_pipeline_cli dry-run
  python -m app.lora_pipeline_cli validate
  python -m app.lora_pipeline_cli gpu
  python -m app.lora_pipeline_cli refuse-check
  python -m app.lora_pipeline_cli eval-ollama --tag zenolith:latest
  python -m app.lora_pipeline_cli train --base <LOCAL_BASE_DIR> --force-attempt --execute
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import lora_runner, training_db
from .lora_pipeline import (
    CHECKPOINTS,
    FIXTURES,
    gate_check,
    load_config,
    refuse_or_start_real_train,
    run_dry_verification,
    select_gpu,
    validate_dataset,
)


def _print(data: dict) -> None:
    print(json.dumps(data, indent=2))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="lora_pipeline_cli")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("db-sync", help="Sync governed staged/approved/held-out rows into training_dataset.db")
    sub.add_parser("db-stats", help="Show SQLite training_dataset.db counts and recent runs")
    sub.add_parser("capacity", help="Show RX 9070 XT VRAM + system RAM capacity estimates for 2B/8B/15B")
    sub.add_parser("dry-run", help="Full dry verification; never trains")
    sub.add_parser("validate", help="Dataset validation only")
    sub.add_parser("gpu", help="GPU/ROCm visibility + selection")
    sub.add_parser("gates", help="Gate check (governed HQ, leakage, disk)")
    sub.add_parser("refuse-check", help="Prove real train is refused under current gates")

    eval_cmd = sub.add_parser("eval-ollama", help="Evaluate an Ollama model tag on held-out rule cases")
    eval_cmd.add_argument("--tag", default="zenolith:latest", help="Local Ollama tag to evaluate")
    eval_cmd.add_argument("--limit", type=int, default=10, help="Number of evaluation cases to run")

    merge_cmd = sub.add_parser("merge-ollama", help="Merge a trained LoRA adapter with its base and write an Ollama Modelfile")
    merge_cmd.add_argument("--base", required=True, help="Local HF base model directory")
    merge_cmd.add_argument("--adapter", required=True, help="Trained LoRA adapter directory")
    merge_cmd.add_argument("--out", default=None, help="Merged output directory")
    merge_cmd.add_argument("--tag", default="zenolith-lora-dev:latest", help="Suggested Ollama model tag")

    train = sub.add_parser("train", help="Real train entry (gated; refuses by default)")
    train.add_argument("--base", required=True, help="Local base model directory (no pull)")
    train.add_argument("--config", default=None, help="Optional config JSON path")
    train.add_argument("--output", default=None, help="Optional LoRA adapter output directory")
    train.add_argument("--execute", action="store_true", help="Actually invoke the LoRA trainer once gates pass")
    train.add_argument("--4bit", dest="use_4bit", action="store_true", help="Use 4-bit QLoRA (requires bitsandbytes)")
    train.add_argument("--max-steps", type=int, default=-1, help="Optional step cap (default -1 = full epochs)")
    train.add_argument(
        "--dry-fixture",
        action="store_true",
        help="Run a 1-step synthetic fixture smoke adapter test (never updates Zenolith weights)",
    )
    train.add_argument(
        "--force-attempt",
        action="store_true",
        help="Required along with --execute after gates pass",
    )

    args = parser.parse_args(argv)

    if args.cmd == "db-sync":
        _print(training_db.sync_from_corpus())
        return 0
    if args.cmd == "db-stats":
        _print(training_db.stats())
        return 0
    if args.cmd == "capacity":
        _print(lora_runner.estimate_capacity())
        return 0
    if args.cmd == "dry-run":
        _print(run_dry_verification())
        return 0
    if args.cmd == "validate":
        _print(validate_dataset(for_training=True))
        return 0
    if args.cmd == "gpu":
        _print(select_gpu())
        return 0
    if args.cmd == "gates":
        _print(gate_check())
        return 0
    if args.cmd == "refuse-check":
        _print(refuse_or_start_real_train(force_attempt=False))
        return 0
    if args.cmd == "eval-ollama":
        _print(lora_runner.evaluate_ollama_tag(tag=args.tag, limit=args.limit))
        return 0
    if args.cmd == "merge-ollama":
        out_dir = Path(args.out) if args.out else (CHECKPOINTS / "merged" / Path(args.adapter).name)
        _print(
            lora_runner.merge_adapter_for_ollama(
                base_dir=Path(args.base),
                adapter_dir=Path(args.adapter),
                merged_dir=out_dir,
                ollama_tag=args.tag,
            )
        )
        return 0
    if args.cmd == "train":
        if args.dry_fixture:
            cfg = load_config(Path(args.config) if args.config else None)
            fixture = FIXTURES / "dry-run-synth.jsonl"
            smoke_out = Path(args.output) if args.output else (FIXTURES / "smoke_adapter")
            result = lora_runner.run_lora_train(
                base_dir=Path(args.base),
                train_jsonl=fixture,
                output_dir=smoke_out,
                config=cfg,
                run_id="dry-fixture-smoke",
                is_fixture=True,
                load_in_4bit=bool(args.use_4bit),
                max_steps=args.max_steps if args.max_steps > 0 else 1,
            )
            _print(result)
            return 0

        result = refuse_or_start_real_train(
            base_path=args.base,
            force_attempt=bool(args.force_attempt),
            execute_train=bool(args.execute),
            load_in_4bit=bool(args.use_4bit),
            max_steps=int(args.max_steps),
            output_dir=args.output,
            config_path=args.config,
        )
        _print(result)
        allowed = bool((result.get("gates") or {}).get("allow_real_train"))
        if result.get("refused") or not allowed:
            return 2
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
