"""Tests for the native from-scratch tiny causal LM toy pipeline."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from native_tiny_lm import CharTokenizer, make_synthetic_dataset  # noqa: E402


def test_char_tokenizer_is_deterministic_and_roundtrips():
    tok = CharTokenizer.build(["abca", "bad"])
    assert tok.encode("abca") == tok.encode("abca")
    assert tok.decode(tok.encode("abca")) == "abca"
    assert tok.stoi["<pad>"] == 0
    assert tok.vocab_size == len(tok.stoi)


def test_synthetic_dataset_is_deterministic_with_disjoint_val_pairings():
    first = make_synthetic_dataset(seed=7, n_train=16, n_val=8)
    second = make_synthetic_dataset(seed=7, n_train=16, n_val=8)
    assert first == second
    assert first["sentience_claim"] is False
    grammar_train = {line for line in first["train"] if line.startswith("the ")}
    grammar_val = {line for line in first["val"] if line.startswith("the ")}
    assert grammar_train.isdisjoint(grammar_val)


def test_tiny_model_trains_from_scratch_and_resumes(tmp_path):
    try:
        import torch  # noqa: F401
    except ImportError:
        import pytest

        pytest.skip("torch not installed in this environment")

    from native_tiny_lm import TinyConfig, train_run

    data = make_synthetic_dataset(seed=11, n_train=24, n_val=8)
    result = train_run(
        tmp_path / "run",
        data["train"],
        data["val"],
        epochs=6,
        batch_size=8,
        device="cpu",
        resume_extra_epochs=1,
        config=TinyConfig(d_model=32, n_head=4, n_layer=1, dim_ff=64, max_len=64),
    )
    assert result.param_count > 0
    assert result.final_train_loss < result.initial_train_loss
    assert Path(result.checkpoint).is_file()
    assert result.resumed_checkpoint and Path(result.resumed_checkpoint).is_file()
    assert result.resume_step_after > result.resume_step_before
