import json

from app.lora_training import _mask_labels, start_lora, train_export_path
from app.training_milestones import (
    CATEGORIES,
    HELD_OUT_MIN,
    REQUIRED_TOPICS,
    TRAINING_FLOOR,
    _empty,
    _write,
    add_example,
)


def _case(**extra):
    fields = {
        "category": "general-conversation",
        "kind": "example",
        "origin": "synthetic",
        "text": "A local greeting stays on this PC and waits for a clear reply.",
        "split": "training",
        "human_reviewed": True,
        "shareable": True,
        "system": "Stay on this PC.",
        "user": "Say hello locally.",
        "assistant": "Hello. I am here on this PC.",
    }
    fields.update(extra)
    return fields


def test_prompt_tokens_are_not_trained():
    labels = _mask_labels([1, 2, 3], [1, 2, 3, 4, 5])
    assert labels == [-100, -100, -100, 4, 5]


def test_a_short_set_does_not_start_lora_and_held_out_stays_out(tmp_path):
    add_example(_case())
    add_example(
        _case(
            split="held-out",
            text="This held-out repair case must never be used for adapter training.",
            user="This held-out question stays in the evaluation file.",
            assistant="This held-out answer stays out of the training export.",
            poor_response="Train on the held-out answer anyway.",
        )
    )
    calls = []
    base = tmp_path / "base"
    base.mkdir()
    result = start_lora(base, lambda *args: calls.append(args))
    assert result["started"] is False
    assert result["weight_update"] is False
    assert result["scores"] is None
    assert result["held_out_used_for_training"] is False
    assert calls == []
    exported = train_export_path().read_text(encoding="utf-8")
    assert "held-out answer" not in exported
    assert "poor_response" not in exported
    assert "Hello. I am here on this PC." in exported


def test_lora_runs_only_after_the_milestone_gate_and_a_local_base(tmp_path):
    data = _empty()
    examples = []
    for index in range(TRAINING_FLOOR):
        examples.append(
            {
                "id": f"train-{index}",
                "split": "training",
                "human_reviewed": True,
                "category": CATEGORIES[index % len(CATEGORIES)],
                "topics": list(REQUIRED_TOPICS),
                "system": "Stay local.",
                "user": f"Unique training question {index}",
                "assistant": f"Unique training answer {index}",
                "text": f"Unique training answer {index}",
                "normalized": f"unique training answer {index}",
                "tokens_estimated": 8,
            }
        )
    for index in range(HELD_OUT_MIN):
        examples.append(
            {
                "id": f"held-{index}",
                "split": "held-out",
                "human_reviewed": True,
                "category": "repair",
                "system": "Held out.",
                "user": f"Held out question {index}",
                "assistant": f"Held out answer {index}",
                "text": f"Held out answer {index}",
                "normalized": f"held out answer {index}",
                "tokens_estimated": 6,
            }
        )
    data["examples"] = examples
    _write(data)
    base = tmp_path / "base-model"
    base.mkdir()
    seen = {}

    def fake_train(base_path, train_file, output, config):
        text = train_file.read_text(encoding="utf-8")
        seen["held"] = "Held out answer" in text
        seen["rows"] = len([line for line in text.splitlines() if line.strip()])
        seen["rank"] = config["rank"]
        return {"weight_update": True, "adapter_dir": str(output), "device": "cpu", "scores": 0.99}

    result = start_lora(base, fake_train)
    assert result["started"] is True
    assert result["weight_update"] is True
    assert result["scores"] is None
    assert seen["held"] is False
    assert seen["rows"] == TRAINING_FLOOR
    assert seen["rank"] == 16
    stored = json.loads((train_export_path().parent / "run.json").read_text(encoding="utf-8"))
    assert stored["scores"] is None
    assert stored["locked_adapter_promoted"] is False
