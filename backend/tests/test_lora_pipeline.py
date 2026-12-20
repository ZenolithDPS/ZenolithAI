"""LoRA pipeline gates — no real training."""

from __future__ import annotations

import json
import os
from pathlib import Path

from app import lora_pipeline
from app.lora_pipeline import (
    CORPUS,
    TRAINING_FLOOR,
    count_governed_approved,
    gate_check,
    refuse_or_start_real_train,
    run_dry_verification,
    validate_dataset,
    write_run_manifest,
)


def test_governed_approved_is_zero_without_approved_files():
    assert count_governed_approved()["governed_approved_hq"] == 0


def test_gate_refuses_real_train_without_smaller_pilot(monkeypatch):
    monkeypatch.delenv("ZENOLITH_ALLOW_SMALLER_PILOT", raising=False)
    gates = gate_check()
    assert gates["governed_approved_hq"] == 0
    assert gates["gap_to_10000"] == TRAINING_FLOOR
    assert gates["allow_real_train"] is False
    assert gates["ledger_3831_is_f8_residue"] is True
    refused = refuse_or_start_real_train(force_attempt=True)
    assert refused["started"] is False
    assert refused["weight_update"] is False
    assert refused["refused"] is True


def test_held_out_leakage_blocks_gate(tmp_path, monkeypatch):
    monkeypatch.delenv("ZENOLITH_ALLOW_SMALLER_PILOT", raising=False)
    approved = CORPUS / "approved"
    approved.mkdir(parents=True, exist_ok=True)
    leak_path = approved / "leak-test-only.jsonl"
    row = {
        "id": "held-leak-test-id",
        "user": "leak user text unique xyz",
        "assistant": "leak assistant",
        "provenance": "test",
        "license": "project_owned_synthetic",
        "category": "general-conversation",
        "difficulty": "easy",
        "claim_type": "method",
        "private_screen": False,
        "review_status": "approved",
        "split": "training",
    }
    leak_path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    held = CORPUS / "held_out"
    held.mkdir(parents=True, exist_ok=True)
    (held / "held-leak.jsonl").write_text(json.dumps({**row, "split": "held-out", "review_status": "staged"}) + "\n", encoding="utf-8")
    try:
        validation = validate_dataset(for_training=True)
        assert validation["held_out_id_leaks"] >= 1 or validation["held_out_hash_leaks"] >= 1
        gates = gate_check()
        assert gates["allow_real_train"] is False
        assert any("leakage" in p.lower() for p in gates["hard_blockers"])
    finally:
        leak_path.unlink(missing_ok=True)
        (held / "held-leak.jsonl").unlink(missing_ok=True)


def test_gate_blocks_field_schema_failures(monkeypatch):
    monkeypatch.setattr(
        lora_pipeline,
        "count_governed_approved",
        lambda: {"governed_approved_hq": 12000},
    )
    monkeypatch.setattr(lora_pipeline, "count_staged", lambda: {"staged_unique": 0})
    monkeypatch.setattr(lora_pipeline, "smaller_pilot_approved", lambda: False)
    monkeypatch.setattr(
        lora_pipeline,
        "validate_dataset",
        lambda *, for_training=False: {
            "ok_for_field_schema": False,
            "governed_approved_hq": 12000,
            "governed_valid_approved_rows": 997,
            "approved_rows_scanned": 1000,
            "staged_unique": 0,
            "gap_to_10000": 0,
            "ledger_residue_not_counted": True,
            "music_blocked_rows": 0,
            "held_out_id_leaks": 0,
            "held_out_hash_leaks": 0,
            "field_failure_count": 3,
            "field_failures_sample": [],
            "training_floor": TRAINING_FLOOR,
        },
    )
    gates = lora_pipeline.gate_check()
    assert gates["allow_real_train"] is False
    assert gates["field_schema_ok"] is False
    assert gates["field_failure_count"] == 3
    assert any("field schema" in p for p in gates["hard_blockers"])


def test_dry_verification_writes_manifest_and_does_not_train():
    out = run_dry_verification()
    assert out["refuse_real_train"]["started"] is False
    assert out["facts"]["ledger_3831_f8_residue"] is True
    assert out["dataset_validation"]["governed_approved_hq"] == 0
    assert out["dataset_validation"]["gap_to_10000"] == TRAINING_FLOOR
    assert Path(out["manifest"]).is_file()
    assert out["fixture_dry_run"]["real_training"] is False
