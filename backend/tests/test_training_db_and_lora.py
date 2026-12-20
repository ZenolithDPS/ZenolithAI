"""Tests for the SQLite training dataset DB, capacity planning, and unified LoRA CLI."""

from __future__ import annotations

import json

from app import lora_pipeline_cli, lora_runner, training_db


def test_training_db_sync_ingests_staged_and_blocks_music_and_held_out(tmp_path, monkeypatch):
    db_file = tmp_path / "training_dataset.db"
    monkeypatch.setenv("ZENOLITH_TRAINING_DB", str(db_file))
    summary = training_db.sync_from_corpus()
    assert summary["governed_approved_hq"] == 0
    assert summary["staged"] >= 786
    assert summary["held_out_reserved"] >= 171
    assert summary["gap_to_10000"] == 10_000


def test_training_db_approval_and_export_exclude_poor_response_and_held_out(tmp_path, monkeypatch):
    db_file = tmp_path / "training_dataset.db"
    monkeypatch.setenv("ZENOLITH_TRAINING_DB", str(db_file))
    staged_dir = tmp_path / "staged"
    staged_dir.mkdir()
    (staged_dir / "batch.jsonl").write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "id": "unit-ok-1",
                        "domain": "technical-coding",
                        "split": "train_candidate",
                        "review_status": "staged",
                        "claim_type": "method",
                        "provenance": "unit",
                        "license": "project_owned_synthetic",
                        "private_screen": False,
                        "system": "Stay local.",
                        "user": "Unique unit question 12345",
                        "assistant": "Clean assistant answer.",
                        "poor_response": "POOR_SHOULD_NOT_EXPORT",
                    }
                ),
                json.dumps(
                    {
                        "id": "unit-music-1",
                        "domain": "music-production",
                        "split": "train_candidate",
                        "review_status": "staged",
                        "claim_type": "method",
                        "provenance": "unit",
                        "license": "project_owned_synthetic",
                        "private_screen": False,
                        "system": "Stay local.",
                        "user": "How do I compress drums?",
                        "assistant": "Use 4:1 ratio.",
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    training_db.sync_from_corpus(extra_staged_dirs=(staged_dir,))
    approved = training_db.approve_staged_examples(ids=["unit-ok-1", "unit-music-1"], approver="Daelia")
    assert approved["approved_now"] == 1
    out = training_db.export_approved_jsonl(tmp_path / "train.jsonl")
    assert out["rows"] == 1
    exported = (tmp_path / "train.jsonl").read_text(encoding="utf-8")
    assert "Clean assistant answer." in exported
    assert "POOR_SHOULD_NOT_EXPORT" not in exported
    assert "compress drums" not in exported


def test_capacity_estimate_distinguishes_8b_and_15b():
    cap = lora_runner.estimate_capacity()
    by_class = {m["class"]: m for m in cap["models"]}
    assert by_class["2B-3B"]["fits_16gb_vram_bf16"] is True
    assert by_class["14B-15B"]["fits_16gb_vram_bf16"] is False
    assert by_class["14B-15B"]["cpu_offload_possible_with_ram"] is True


def test_training_dataset_api_and_cli(client, tmp_path, monkeypatch):
    db_file = tmp_path / "api_training.db"
    monkeypatch.setenv("ZENOLITH_TRAINING_DB", str(db_file))
    resp = client.get("/api/training/dataset")
    assert resp.status_code == 200
    body = resp.json()
    assert body["dataset_db"]["staged"] >= 786
    assert body["gates"]["allow_real_train"] is False
    assert len(body["capacity"]["models"]) == 3
    assert lora_pipeline_cli.main(["db-stats"]) == 0
    assert lora_pipeline_cli.main(["capacity"]) == 0
