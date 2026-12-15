"""CLI for ZenolithAI LoRA pipeline (validate / gpu / dry-run / refuse-train / train-gated).

Examples:
  python -m app.lora_pipeline_cli dry-run
  python -m app.lora_pipeline_cli validate
  python -m app.lora_pipeline_cli gpu
  python -m app.lora_pipeline_cli refuse-check
  python -m app.lora_pipeline_cli train --base D:\\path\\to\\local\\base

Real train refuses unless governed approved HQ >= 10_000 or
ZENOLITH_ALLOW_SMALLER_PILOT=DAELIA_EXPLICIT_YES.
"""

from __future__ import annotations

import argparse
import json
import sys

from .lora_pipeline import (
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

    sub.add_parser("dry-run", help="Full dry verification; never trains")
    sub.add_parser("validate", help="Dataset validation only")
    sub.add_parser("gpu", help="GPU/ROCm visibility + selection")
    sub.add_parser("gates", help="Gate check (governed HQ, leakage, disk)")
    sub.add_parser("refuse-check", help="Prove real train is refused under current gates")
    train = sub.add_parser("train", help="Real train entry (gated; refuses by default)")
    train.add_argument("--base", required=True, help="Local base model directory (no pull)")
    train.add_argument(
        "--config",
        default=None,
        help="Optional config JSON path",
    )
    train.add_argument(
        "--force-attempt",
        action="store_true",
        help="Only after gates pass; still does not silently train weights in this CLI slice",
    )

    args = parser.parse_args(argv)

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
    if args.cmd == "train":
        if args.config:
            from pathlib import Path

            load_config(Path(args.config))
        result = refuse_or_start_real_train(base_path=args.base, force_attempt=bool(args.force_attempt))
        _print(result)
        # Fail closed unless gates allow and caller forced attempt
        allowed = bool((result.get("gates") or {}).get("allow_real_train"))
        if result.get("refused") or not allowed:
            return 2
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
