"""Simulated self-model / metacognition: qualitative, evidence-grounded, write-free."""

import re

from app import companion, db
from app.cognition import assess_turn, cognitive_block, cognitive_state_reply, is_cognitive_state_topic
from app.companion import build_context_packet, fixed_policy_reply
from app.pattern_decision import decide


def _effects():
    return {"memories": [], "reminders": [], "plan": [], "study": [], "music": [],
            "health": [], "files": None, "own_files": [], "disk": None, "errors": []}


def test_snapshot_is_labeled_simulated_and_claims_no_experience():
    snap = assess_turn(memory_count=1, has_explainer=True)
    assert snap["simulated"] is True
    assert snap["subjective_claim"] == "none" and snap["consciousness_claim"] == "none"
    assert snap["autonomous_writes"] is False and snap["tool_use"] is False
    assert "not subjective experience" in snap["label"]


def test_uncertainty_is_qualitative_never_numeric():
    for snap in (assess_turn(), assess_turn(memory_count=2, has_explainer=True),
                 assess_turn(decision_action="refuse"), assess_turn(effect_errors=["boom"])):
        level = snap["uncertainty"]["level"]
        assert level in ("unknown", "high", "moderate", "lower")
        assert snap["uncertainty"]["scale"] == "qualitative, uncalibrated"
        text = cognitive_state_reply(snap)
        assert not re.search(r"\b\d+(?:\.\d+)?\s*(?:%|percent)\b", text)
        assert "confidence" not in text.lower() or "numeric certainty" in text.lower()


def test_uncertainty_follows_evidence_not_vibes():
    assert assess_turn()["uncertainty"]["level"] == "unknown"
    assert assess_turn(memory_count=1)["uncertainty"]["level"] == "moderate"
    assert assess_turn(memory_count=1, has_explainer=True)["uncertainty"]["level"] == "lower"
    assert assess_turn(memory_count=1, has_explainer=True, effect_errors=["x"])["uncertainty"]["level"] == "high"
    assert assess_turn(decision_action="ask")["uncertainty"]["level"] == "high"
    assert assess_turn(heavy=False)["uncertainty"]["level"] == "high"


def test_snapshot_never_copies_raw_memory_or_user_text():
    snap = assess_turn(memory_count=1)
    blob = str(snap)
    assert "obsidian" not in blob  # counts only — no content is passed in at all


def test_cognitive_topic_is_narrow():
    assert is_cognitive_state_topic("What don't you know?")
    assert is_cognitive_state_topic("How uncertain are you?")
    assert is_cognitive_state_topic("Describe your self-model")
    assert is_cognitive_state_topic("What is your metacognition?")
    assert not is_cognitive_state_topic("What is the capital of France?")
    assert not is_cognitive_state_topic("Do you know my name?")
    assert not is_cognitive_state_topic("How intelligent are you?")


def test_explicit_ask_routes_to_cognitive_reply_without_second_model():
    for prompt in ("What don't you know?", "How uncertain are you?", "Describe your self-model"):
        decision = decide(prompt)
        assert decision.action == "assist", prompt
        reply = fixed_policy_reply(decision, _effects(), prompt, [], heavy=True)
        assert reply is not None and "Simulated self-model" in reply, prompt
        assert "qualitative, uncalibrated" in reply
        assert not re.search(r"(?i)\bi feel\b", reply) and "sentience" in reply.lower()


def test_context_packet_carries_cognitive_block_and_stays_data_only():
    packet = build_context_packet("hello there friend", _effects(), None, [], heavy=False)
    assert "Simulated self-model / metacognition (data only" in packet
    assert "do not convert to a number" in packet.lower()


def test_chat_effects_expose_snapshot_and_no_db_cognition_tables(tmp_path, client):
    # Via the live API (existing 8788-independent chat route; model may be
    # unreachable in tests, deterministic paths still answer).
    resp = client.post("/api/chat", json={"message": "What don't you know?"})
    assert resp.status_code == 200
    payload = resp.json()
    assert "Simulated self-model" in payload["reply"]
    cognition = payload["effects"]["cognition"]
    assert cognition["simulated"] is True and cognition["tool_use"] is False
    # The cognitive layer created no new tables / identity or memory writes.
    conn = db.connect(tmp_path / "zenolith.db")
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert not ({"confidence_ratings", "confusion_flags", "self_model_edits", "mood_state"} & tables)


def test_ops_cognition_endpoint_is_readonly_unknown_without_turn_evidence(client):
    resp = client.get("/api/cognition")
    assert resp.status_code == 200
    body = resp.json()
    assert body["simulated"] is True and body["uncertainty"]["level"] == "unknown"
    assert body["autonomous_writes"] is False
