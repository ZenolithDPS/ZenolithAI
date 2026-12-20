"""Tests for the simulated self-state module (ZP-36)."""

from __future__ import annotations

from app import self_state as ss
from app.cognition import UNCERTAINTY_BANDS, assess_turn


def test_snapshot_is_modeled_not_sentient():
    snapshot = ss.build_self_state()
    assert snapshot["simulated"] is True
    assert snapshot["claims_sentience"] is False
    assert snapshot["subjective_claim"] == "none"
    assert snapshot["consciousness_claim"] == "none"
    assert snapshot["no_writes"] is True
    assert snapshot["tools_used"] is False
    assert snapshot["affective_simulation"]["felt"] is False


def test_metacognition_matches_cognition_and_uses_qualitative_bands():
    kwargs = {
        "decision_action": "assist",
        "heavy": True,
        "memory_count": 2,
        "retrieved_count": 1,
        "has_explainer": True,
    }
    snapshot = ss.build_self_state(**kwargs)
    assert snapshot["uncertainty"]["level"] == assess_turn(**kwargs)["uncertainty"]["level"]
    assert snapshot["uncertainty"]["level"] in UNCERTAINTY_BANDS
    assert "%" not in snapshot["uncertainty"]["level"]
    block = ss.self_state_block(snapshot)
    assert "uncalibrated" in block.lower()
    assert "no numeric certainty" in block.lower()


def test_continuity_reflects_verified_memory_and_turn():
    snapshot = ss.build_self_state(
        session_id="session-1",
        turn_index=4,
        memory_count=1,
        memories_stored=True,
    )
    continuity = snapshot["continuity"]
    assert continuity["session_id"] == "session-1"
    assert continuity["turn_index"] == 4
    assert continuity["simulated"] is True
    assert "not autobiographical memory" in continuity["claim"]
    assert any("permanent memory write is verified" in gap for gap in continuity["gaps"])


def test_continuity_unknown_without_evidence():
    snapshot = ss.build_self_state()
    continuity = snapshot["continuity"]
    assert continuity["session_id"] is None
    assert continuity["turn_index"] == 0
    assert any("no verified continuity evidence" in gap for gap in continuity["gaps"])
    assert any("conversation-bounded only" in gap for gap in continuity["gaps"])


def test_affect_is_simulated_and_pressure_sensitive():
    calm = ss.build_self_state(heavy=False, decision_action="assist")
    strained = ss.build_self_state(
        heavy=True,
        decision_action="refuse",
        effect_errors=["side effect failed"],
    )
    assert calm["affective_simulation"]["felt"] is False
    assert calm["affective_simulation"]["simulated"] is True
    assert calm["affective_simulation"]["tone"] == "neutral"
    assert strained["affective_simulation"]["tone"] == "strained"
    assert strained["affective_simulation"]["arousal"] == "high"
    assert strained["affective_simulation"]["subjective_claim"] == "none"


def test_renderer_is_bounded_and_labels_simulation():
    block = ss.self_state_block(ss.build_self_state())
    assert len(block) <= 1600
    low = block.lower()
    assert "simulated" in low
    assert "not subjective experience" in low
    assert "no writes" in low
    assert "proposal-only" in low


def test_is_self_state_topic_requires_explicit_self_state_language():
    assert ss.is_self_state_topic("what is your internal state right now?")
    assert ss.is_self_state_topic("describe your continuity and simulated affect")
    assert not ss.is_self_state_topic("how are you?")
    assert not ss.is_self_state_topic("what can you do?")


def test_build_is_deterministic_and_text_free():
    first = ss.build_self_state(session_id="s", turn_index=2, memory_count=1)
    second = ss.build_self_state(session_id="s", turn_index=2, memory_count=1)
    assert first == second
    assert "user_prompt" not in first
    assert "assistant_reply" not in first