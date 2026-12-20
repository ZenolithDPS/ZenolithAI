"""ZenolithAI LoRA method/pipeline — gate, validate, dry-run. Real train stays blocked until gates pass.

Hard facts:
- Governed Daelia-approved HQ is counted from corpus/approved only (not ledger F8 residue).
- Refuse real train unless governed approved >= 10_000 OR explicit smaller-pilot flag.
- Held-out is evaluation-only; ID/hash leakage blocks training.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .training_milestones import TRAINING_FLOOR

PIPELINE_ROOT = Path(__file__).resolve().parents[1] / "data" / "zenolith-lora-pipeline"
CORPUS = PIPELINE_ROOT / "corpus"
TRAINING = PIPELINE_ROOT / "training"
CHECKPOINTS = PIPELINE_ROOT / "checkpoints"
EVALUATION = PIPELINE_ROOT / "evaluation"
MODEL_CARDS = PIPELINE_ROOT / "model_cards"
BACKUPS = PIPELINE_ROOT / "backups" / "weights"
FIXTURES = PIPELINE_ROOT / "fixtures" / "dry_run"
DEFAULT_CONFIG = TRAINING / "configs" / "lora-default.json"

# Existing governed staged pools (do not invent approvals)
LEGACY_STAGED = [
    Path(__file__).resolve().parents[1] / "data" / "corpus" / "staged" / "pilot-hw2to10-train-candidate.jsonl",
    Path(__file__).resolve().parents[1]
    / "data"
    / "zenolith-training-readiness"
    / "staged-intake"
    / "remaining-hw2to10-train-candidate.jsonl",
    Path(__file__).resolve().parents[1]
    / "data"
    / "zenolith-training-readiness"
    / "staged-intake"
    / "authored-thin-domains-20261215.jsonl",
]
LEGACY_HELD_MANIFEST = (
    Path(__file__).resolve().parents[1] / "data" / "corpus" / "held-out" / "reservation-manifest.json"
)

REQUIRED_FIELDS = (
    "id",
    "provenance",
    "license",
    "category",
    "difficulty",
    "claim_type",
    "private_screen",
    "review_status",
)
MUSIC_BLOCK = frozenset({"music-production", "music_production", "music-creativity-qol"})
SMALLER_PILOT_ENV = "ZENOLITH_ALLOW_SMALLER_PILOT"
SMALLER_PILOT_VALUE = "DAELIA_EXPLICIT_YES"


def pipeline_paths() -> dict[str, str]:
    return {
        "root": str(PIPELINE_ROOT),
        "corpus_approved": str(CORPUS / "approved"),
        "corpus_staged": str(CORPUS / "staged"),
        "corpus_held_out": str(CORPUS / "held_out"),
        "corpus_trained": str(CORPUS / "trained"),
        "training_configs": str(TRAINING / "configs"),
        "training_scripts": str(TRAINING / "scripts"),
        "training_logs": str(TRAINING / "logs"),
        "training_runs": str(TRAINING / "runs"),
        "checkpoints_lora": str(CHECKPOINTS / "lora"),
        "checkpoints_merged": str(CHECKPOINTS / "merged"),
        "checkpoints_rollback": str(CHECKPOINTS / "rollback"),
        "evaluation_baseline": str(EVALUATION / "baseline"),
        "evaluation_held_out_results": str(EVALUATION / "held_out_results"),
        "evaluation_live_smoke": str(EVALUATION / "live_smoke"),
        "model_cards": str(MODEL_CARDS),
        "backups_weights": str(BACKUPS),
        "fixtures_dry_run": str(FIXTURES),
        "default_config": str(DEFAULT_CONFIG),
    }


def ensure_tree() -> dict[str, str]:
    for path in pipeline_paths().values():
        p = Path(path)
        if p.suffix:
            p.parent.mkdir(parents=True, exist_ok=True)
        else:
            p.mkdir(parents=True, exist_ok=True)
    return pipeline_paths()


def load_config(path: Path | None = None) -> dict[str, Any]:
    cfg_path = path or DEFAULT_CONFIG
    return json.loads(cfg_path.read_text(encoding="utf-8"))


def _iter_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        if isinstance(item, dict):
            rows.append(item)
    return rows


def _all_jsonl(folder: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not folder.is_dir():
        return rows
    for path in sorted(folder.glob("*.jsonl")):
        rows.extend(_iter_jsonl(path))
    return rows


def row_hash(row: dict[str, Any]) -> str:
    user = str(row.get("user") or "").strip().casefold()
    assistant = str(row.get("assistant") or row.get("text") or "").strip().casefold()
    blob = f"{row.get('id')}|{user}|{assistant}"
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def count_governed_approved() -> dict[str, Any]:
    """Only corpus/approved (or explicitly approved rows in training_dataset.db) counts. Ledger residue is ignored."""
    from . import training_db

    rows = _all_jsonl(CORPUS / "approved")
    file_approved = [r for r in rows if str(r.get("review_status") or "").strip() == "approved"]
    db_approved = 0
    if training_db.default_db_path().is_file():
        try:
            db_approved = int(training_db.stats().get("governed_approved_hq") or 0)
        except Exception:
            db_approved = 0
    approved_count = max(len(file_approved), db_approved)
    return {
        "governed_approved_hq": approved_count,
        "file_approved_hq": len(file_approved),
        "db_approved_hq": db_approved,
        "files_scanned": len(list((CORPUS / "approved").glob("*.jsonl"))) if (CORPUS / "approved").is_dir() else 0,
        "ledger_residue_ignored": True,
        "note": "Ledger approved_training_examples=3831 is F8 auto-stamp residue and is not counted here.",
    }


def count_staged() -> dict[str, Any]:
    pipeline_staged = _all_jsonl(CORPUS / "staged")
    legacy = []
    for path in LEGACY_STAGED:
        legacy.extend(_iter_jsonl(path))
    # Prefer unique users across pipeline + legacy
    seen: set[str] = set()
    unique = []
    for row in pipeline_staged + legacy:
        key = str(row.get("user") or "").strip().casefold()
        if not key or key in seen:
            continue
        if str(row.get("review_status") or "") != "staged":
            continue
        seen.add(key)
        unique.append(row)
    return {
        "staged_unique": len(unique),
        "pipeline_staged_rows": len(pipeline_staged),
        "legacy_staged_rows": len(legacy),
        "approved": 0,
        "trained": 0,
    }


def sync_staged_pointers() -> dict[str, Any]:
    """Copy lightweight pointer manifests into pipeline corpus/staged (not approvals)."""
    dest = CORPUS / "staged"
    dest.mkdir(parents=True, exist_ok=True)
    written = []
    for src in LEGACY_STAGED:
        if not src.is_file():
            continue
        target = dest / src.name
        shutil.copy2(src, target)
        written.append(str(target))
    manifest = {
        "copied_from_legacy": written,
        "review_status": "staged",
        "governed_approved_hq": 0,
        "synced_at": datetime.now(timezone.utc).isoformat(),
    }
    (dest / "STAGED_POINTER_MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def validate_row(row: dict[str, Any], *, require_approved: bool = False) -> list[str]:
    problems: list[str] = []
    for field in REQUIRED_FIELDS:
        # license may be license or license_status
        if field == "license":
            if not str(row.get("license") or row.get("license_status") or "").strip():
                problems.append("missing_license")
            continue
        if field == "category":
            if not str(row.get("category") or row.get("domain") or "").strip():
                problems.append("missing_category")
            continue
        if field == "claim_type":
            if not str(row.get("claim_type") or row.get("claim_label") or "").strip():
                problems.append("missing_claim_type")
            continue
        if field == "private_screen":
            if "private_screen" not in row and "private_data_screen" not in row:
                problems.append("missing_private_screen")
            continue
        if not str(row.get(field) or "").strip() and row.get(field) is not False:
            problems.append(f"missing_{field}")
    cat = str(row.get("category") or row.get("domain") or "").strip()
    if cat in MUSIC_BLOCK or row.get("music_production") is True:
        problems.append("music_excluded")
    if require_approved and str(row.get("review_status") or "") != "approved":
        problems.append("not_approved")
    if str(row.get("split") or "") in {"held-out", "held_out"}:
        problems.append("held_out_in_train_set")
    return problems


def validate_dataset(*, for_training: bool = False) -> dict[str, Any]:
    approved_rows = _all_jsonl(CORPUS / "approved")
    staged_info = count_staged()
    held_rows = _all_jsonl(CORPUS / "held_out")
    # Also load reservation ids if present
    held_ids: set[str] = {str(r.get("id")) for r in held_rows if r.get("id")}
    held_hashes: set[str] = {row_hash(r) for r in held_rows}
    if LEGACY_HELD_MANIFEST.is_file():
        try:
            manifest = json.loads(LEGACY_HELD_MANIFEST.read_text(encoding="utf-8"))
            reserved = Path(__file__).resolve().parents[1] / "data" / "corpus" / "held-out" / "reserved-ids-c2to10.json"
            if reserved.is_file():
                ids = json.loads(reserved.read_text(encoding="utf-8"))
                if isinstance(ids, list):
                    held_ids.update(str(x) for x in ids)
                elif isinstance(ids, dict) and isinstance(ids.get("ids"), list):
                    held_ids.update(str(x) for x in ids["ids"])
            _ = manifest
        except (OSError, json.JSONDecodeError):
            pass

    field_failures: list[dict[str, Any]] = []
    music = 0
    leak_ids = 0
    leak_hashes = 0
    valid = 0
    for row in approved_rows:
        problems = validate_row(row, require_approved=for_training)
        rid = str(row.get("id") or "")
        rh = row_hash(row)
        if rid and rid in held_ids:
            problems.append("held_out_id_leak")
            leak_ids += 1
        if rh in held_hashes:
            problems.append("held_out_hash_leak")
            leak_hashes += 1
        if "music_excluded" in problems:
            music += 1
        if problems:
            field_failures.append({"id": rid or None, "problems": problems})
        else:
            valid += 1

    governed = count_governed_approved()
    gap = max(0, TRAINING_FLOOR - int(governed["governed_approved_hq"]))
    return {
        "ok_for_field_schema": len(field_failures) == 0,
        "governed_approved_hq": governed["governed_approved_hq"],
        "governed_valid_approved_rows": valid,
        "approved_rows_scanned": len(approved_rows),
        "staged_unique": staged_info["staged_unique"],
        "gap_to_10000": gap,
        "ledger_residue_not_counted": True,
        "music_blocked_rows": music,
        "held_out_id_leaks": leak_ids,
        "held_out_hash_leaks": leak_hashes,
        "field_failure_count": len(field_failures),
        "field_failures_sample": field_failures[:20],
        "training_floor": TRAINING_FLOOR,
    }


def smaller_pilot_approved() -> bool:
    return os.environ.get(SMALLER_PILOT_ENV, "").strip() == SMALLER_PILOT_VALUE


def gate_check() -> dict[str, Any]:
    governed = count_governed_approved()
    staged = count_staged()
    validation = validate_dataset(for_training=True)
    problems: list[str] = []
    hq = int(governed["governed_approved_hq"])
    pilot = smaller_pilot_approved()
    if hq < TRAINING_FLOOR and not pilot:
        problems.append(
            f"Gate2: governed approved HQ is {hq} of {TRAINING_FLOOR}. "
            "Ledger F8 residue is not counted. No ZENOLITH_ALLOW_SMALLER_PILOT=DAELIA_EXPLICIT_YES."
        )
    if validation["held_out_id_leaks"] or validation["held_out_hash_leaks"]:
        problems.append("Held-out leakage detected in approved training set.")
    if validation["music_blocked_rows"]:
        problems.append("Music-production / blocked music rows present in approved set.")
    if not validation["ok_for_field_schema"]:
        problems.append(
            f"Gate2 field schema: {validation['field_failure_count']} of "
            f"{validation['approved_rows_scanned']} approved rows fail required fields; "
            f"{validation['governed_valid_approved_rows']} valid. Clean or remove invalid rows "
            "before training; do not export them into the training set."
        )
    # Gate 3 reminder (baseline not all-green) — advisory in problems for real train
    problems.append(
        "Gate3 advisory: baseline remesasure 9/10 with B2 FAIL; B4 PASS; F2/F6/F11 partial — "
        "full scoreboard not all-green (docs/held-out-baseline-8b-remesasure.md)."
    )
    # Storage
    usage = shutil.disk_usage(PIPELINE_ROOT.anchor)
    free_gb = usage.free / (1024**3)
    if free_gb < 200:
        problems.append(f"Free disk {free_gb:.1f} GB is under the 200 GB preserve floor.")

    hard_blockers = [p for p in problems if not p.startswith("Gate3 advisory")]
    return {
        "allow_real_train": len(hard_blockers) == 0,
        "problems": problems,
        "hard_blockers": hard_blockers,
        "governed_approved_hq": hq,
        "staged_unique": staged["staged_unique"],
        "gap_to_10000": max(0, TRAINING_FLOOR - hq),
        "smaller_pilot_flag": pilot,
        "free_disk_gb": round(free_gb, 1),
        "field_schema_ok": bool(validation["ok_for_field_schema"]),
        "field_failure_count": int(validation["field_failure_count"]),
        "governed_valid_approved_rows": int(validation["governed_valid_approved_rows"]),
        "ledger_3831_is_f8_residue": True,
    }


def select_gpu() -> dict[str, Any]:
    """Explicit GPU selection — do not assume cuda:0 is the discrete RX 9070 XT."""
    result: dict[str, Any] = {
        "torch_available": False,
        "cuda_available": False,
        "device_count": 0,
        "devices": [],
        "selected": None,
        "selected_index": None,
        "ok": False,
        "problems": [],
    }
    try:
        import torch
    except ImportError as exc:
        result["problems"].append(f"torch_import_failed: {exc}")
        return result

    result["torch_available"] = True
    result["torch_version"] = getattr(torch, "__version__", None)
    result["cuda_available"] = bool(torch.cuda.is_available())
    if not result["cuda_available"]:
        result["problems"].append("torch.cuda.is_available() is False on this process (Windows host probe).")
        # Still record prior WSL env report if present
        env_report = Path(__file__).resolve().parent / "training_env_report.json"
        if env_report.is_file():
            try:
                prior = json.loads(env_report.read_text(encoding="utf-8"))
                result["prior_wsl_training_env_report"] = {
                    "gpu_name": prior.get("gpu_name"),
                    "gfx": prior.get("gfx"),
                    "torch": prior.get("torch"),
                    "hip": prior.get("hip"),
                    "cuda_available": prior.get("cuda_available"),
                }
            except (OSError, json.JSONDecodeError):
                pass
        return result

    count = int(torch.cuda.device_count())
    result["device_count"] = count
    prefer = ["9070", "rx 9070", "radeon rx 9070"]
    selected_index = None
    for index in range(count):
        name = torch.cuda.get_device_name(index)
        props = torch.cuda.get_device_properties(index)
        entry = {
            "index": index,
            "name": name,
            "total_memory_gb": round(props.total_memory / (1024**3), 2),
        }
        result["devices"].append(entry)
        lowered = name.casefold()
        if selected_index is None and any(token in lowered for token in prefer):
            selected_index = index
    if selected_index is None and count:
        # Prefer the largest VRAM device rather than blindly cuda:0
        selected_index = max(
            range(count),
            key=lambda i: result["devices"][i]["total_memory_gb"],
        )
        result["problems"].append(
            "No device name matched RX 9070 XT; selected largest-VRAM device instead of assuming cuda:0."
        )
    if selected_index is not None:
        result["selected_index"] = selected_index
        result["selected"] = result["devices"][selected_index]
        result["ok"] = True
        # Warn if cuda:0 was NOT the selected discrete card
        if selected_index != 0:
            result["note"] = "Selected device index is not 0 — do not hardcode cuda:0."
    else:
        result["problems"].append("No CUDA devices enumerated.")
    return result


def write_run_manifest(kind: str, payload: dict[str, Any]) -> Path:
    runs = TRAINING / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = runs / f"{kind}-{stamp}.json"
    body = {
        "kind": kind,
        "written_at": datetime.now(timezone.utc).isoformat(),
        "pipeline_root": str(PIPELINE_ROOT),
        "payload": payload,
    }
    path.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
    return path


def dry_run_fixture_cycle() -> dict[str, Any]:
    """Tiny synthetic fixture exercise — does NOT count as real Zenolith training."""
    FIXTURES.mkdir(parents=True, exist_ok=True)
    fixture = FIXTURES / "dry-run-synth.jsonl"
    rows = [
        {
            "id": "dry-run-001",
            "category": "general-conversation",
            "domain": "general-conversation",
            "split": "train_candidate",
            "review_status": "staged",
            "claim_type": "method",
            "provenance": "fixture|lora_pipeline.dry_run",
            "license": "project_owned_synthetic",
            "difficulty": "easy",
            "private_screen": False,
            "music_excluded": True,
            "user": "Dry-run only: say hello locally.",
            "assistant": "Hello from a fixture. This is not a trained Zenolith weight.",
        }
    ]
    fixture.write_text(json.dumps(rows[0], ensure_ascii=False) + "\n", encoding="utf-8")
    # Prove manifest + rollback pointer write
    rollback = CHECKPOINTS / "rollback" / "CURRENT_PARENT.json"
    rollback.write_text(
        json.dumps(
            {
                "parent_tag": "zenolith:latest",
                "parent_size": "8B Q4_K_M",
                "zenolith_trained_checkpoint": None,
                "note": "No ZenolithAI LoRA checkpoint exists yet.",
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    card = MODEL_CARDS / "TEMPLATE-lora-dev.md"
    if not card.is_file():
        card.write_text(_model_card_template(), encoding="utf-8")
    return {
        "real_training": False,
        "fixture_path": str(fixture),
        "fixture_rows": 1,
        "rollback_pointer": str(rollback),
        "model_card_template": str(card),
        "note": "Fixture dry-run only; weights not updated; held-out/private unused.",
    }


def refuse_or_start_real_train(
    *,
    base_path: str | None = None,
    force_attempt: bool = False,
    execute_train: bool = False,
    load_in_4bit: bool = False,
    cpu_offload: bool = False,
    max_steps: int = -1,
    output_dir: str | None = None,
    config_path: str | None = None,
) -> dict[str, Any]:
    """Entry point for real LoRA. Refuses while Gate 2 fails unless smaller-pilot flag is set."""
    from . import lora_runner, training_db

    ensure_tree()
    sync_staged_pointers()
    db_summary = training_db.sync_from_corpus()
    gates = gate_check()
    gpu = select_gpu()
    config = load_config(Path(config_path) if config_path else None)
    record = {
        "started": False,
        "weight_update": False,
        "real_training": False,
        "gates": gates,
        "gpu": gpu,
        "training_db": {
            "db_path": db_summary["db_path"],
            "staged": db_summary["staged"],
            "governed_approved_hq": db_summary["governed_approved_hq"],
            "held_out_reserved": db_summary["held_out_reserved"],
        },
        "config_name": config.get("name"),
        "base_path": base_path,
        "governed_approved_hq": gates["governed_approved_hq"],
        "staged_unique": gates["staged_unique"],
        "gap_to_10000": gates["gap_to_10000"],
        "ledger_3831_is_f8_residue": True,
        "baseline_note": "B4 PASS; scoreboard 9/10 B2 FAIL; F2/F6/F11 partial — Gate3 not all-green",
    }
    if not gates["allow_real_train"]:
        record["refused"] = True
        record["refuse_reasons"] = gates["hard_blockers"]
        path = write_run_manifest("refuse-real-train", record)
        record["manifest"] = str(path)
        return record
    # Even if gates cleared, this method does not auto-train unless force_attempt
    if not force_attempt:
        record["refused"] = True
        record["refuse_reasons"] = [
            "Gates cleared structurally, but force_attempt was false — refusing to auto-start training."
        ]
        path = write_run_manifest("gates-clear-no-autostart", record)
        record["manifest"] = str(path)
        return record
    if not execute_train:
        record["refused"] = False
        record["note"] = "Gates passed. Pass execute_train=True (--execute) to run the local LoRA trainer."
        path = write_run_manifest("allow-real-train", record)
        record["manifest"] = str(path)
        return record

    if not base_path:
        record["refused"] = True
        record["refuse_reasons"] = ["Local --base model directory is required to execute training."]
        path = write_run_manifest("refuse-missing-base", record)
        record["manifest"] = str(path)
        return record

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"zenolith-lora-{stamp}"
    export_path = TRAINING / "runs" / f"{run_id}-train.jsonl"
    exported = training_db.export_approved_jsonl(export_path)
    if exported["rows"] == 0:
        record["refused"] = True
        record["refuse_reasons"] = ["Exported 0 approved rows from training_dataset.db."]
        path = write_run_manifest("refuse-empty-export", record)
        record["manifest"] = str(path)
        return record

    adapter_out = Path(output_dir) if output_dir else (CHECKPOINTS / "lora" / run_id)
    trained = lora_runner.run_lora_train(
        base_dir=Path(base_path),
        train_jsonl=export_path,
        output_dir=adapter_out,
        config=config,
        run_id=run_id,
        is_fixture=False,
        load_in_4bit=load_in_4bit,
        cpu_offload=cpu_offload,
        max_steps=max_steps,
    )
    record["refused"] = False
    record["started"] = True
    record["real_training"] = True
    record["weight_update"] = True
    record["train_result"] = trained
    path = write_run_manifest("real-train-complete", record)
    record["manifest"] = str(path)
    return record


def run_dry_verification() -> dict[str, Any]:
    ensure_tree()
    pointers = sync_staged_pointers()
    config = load_config()
    dataset = validate_dataset(for_training=True)
    gates = gate_check()
    gpu = select_gpu()
    fixture = dry_run_fixture_cycle()
    refuse = refuse_or_start_real_train(force_attempt=False)
    # Prove smaller-pilot absence still refuses
    assert refuse.get("started") is False
    out = {
        "pipeline_root": str(PIPELINE_ROOT),
        "paths": pipeline_paths(),
        "staged_pointers": pointers,
        "training_db": refuse.get("training_db"),
        "config_ok": bool(config.get("adapter")),
        "dataset_validation": dataset,
        "gates": gates,
        "gpu": gpu,
        "fixture_dry_run": fixture,
        "refuse_real_train": {
            "started": refuse.get("started"),
            "refused": refuse.get("refused"),
            "reasons": refuse.get("refuse_reasons") or refuse.get("gates", {}).get("hard_blockers"),
            "manifest": refuse.get("manifest"),
        },
        "facts": {
            "governed_approved_hq": 0 if dataset["governed_approved_hq"] == 0 else dataset["governed_approved_hq"],
            "ledger_3831_f8_residue": True,
            "staged_unique_expected_about": 786,
            "staged_unique_measured": dataset["staged_unique"],
            "gap_to_10000": dataset["gap_to_10000"],
            "b4_status": "PASS (remesasure)",
            "baseline_scoreboard": "9/10 (B2 FAIL)",
            "f2_f6_f11": "partial",
        },
        "command_when_gates_pass": (
            "python -m app.lora_pipeline_cli train "
            "--base <LOCAL_BASE_DIR> "
            "--config backend/data/zenolith-lora-pipeline/training/configs/lora-default.json "
            "--force-attempt --execute"
        ),
        "verified_at": datetime.now(timezone.utc).isoformat(),
    }
    manifest = write_run_manifest("dry-verification", out)
    out["manifest"] = str(manifest)
    log_path = TRAINING / "logs" / "last-dry-verification.json"
    log_path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    out["log"] = str(log_path)
    return out


def _model_card_template() -> str:
    return """# ZenolithAI LoRA development checkpoint — model card

**Status:** TEMPLATE — no ZenolithAI-trained checkpoint exists yet.

| Field | Value |
|-------|--------|
| Checkpoint name | _(fill after train)_ |
| Date/time | _(fill)_ |
| Base/bootstrap brain | `zenolith:latest` · Dolphin 3 / Llama 3.1 · **8B Q4_K_M** · Ollama |
| Adapter type/settings | LoRA rank/alpha/dropout/targets from `lora-default.json` |
| Data version / governed approved count | Must be Daelia HQ — **never** ledger F8 residue (3831) |
| Held-out count | Evaluation only; unused for training |
| Baseline scores | See `docs/held-out-baseline-8b-remesasure.md` (B4 PASS; **9/10**, B2 FAIL) |
| Checkpoint scores | _(fill)_ |
| Live smoke | greeting, identity, capability, process, recent-update, memory proposal, unknown/B4, mixed list, malware refuse, gated train refuse |
| Speed/latency/GPU/memory | _(fill)_ |
| Known flaws | F2/F6/F11 **partial**; B4 live PASS (pattern gate, not trained) |
| Promotion/rollback | Promote only if better + no safety/honesty/relevance regress; else rollback to `zenolith:latest` |
| Next training needs | _(fill)_ |

## Honest limits

No AGI · no sentience · no unmeasured size (no 15B/25B claim) · no independent-from-scratch weights claim · parent/Ollama dependence remains until measured replacement.
"""


@dataclass
class PipelineStatus:
    governed_approved_hq: int
    staged_unique: int
    gap_to_10000: int
    allow_real_train: bool


def status() -> PipelineStatus:
    g = gate_check()
    return PipelineStatus(
        governed_approved_hq=int(g["governed_approved_hq"]),
        staged_unique=int(g["staged_unique"]),
        gap_to_10000=int(g["gap_to_10000"]),
        allow_real_train=bool(g["allow_real_train"]),
    )
