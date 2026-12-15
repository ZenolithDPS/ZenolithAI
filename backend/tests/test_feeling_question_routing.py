"""Feeling-state and feeling-capability asks must not take the greeting path."""

from __future__ import annotations

from app.companion import _greeting_checkin_reply, _modeled_feeling, fixed_policy_reply
from app.pattern_decision import decide
from app.runtime_grounding import (
    feeling_capability_fallback_reply,
    feeling_state_fallback_reply,
    is_feeling_capability_topic,
    is_feeling_state_topic,
    is_feeling_topic,
    is_greeting_or_checkin_topic,
)


def _empty_effects() -> dict:
    return {
        "memories": [],
        "reminders": [],
        "plan": [],
        "study": [],
        "music": [],
        "health": [],
        "files": None,
        "own_files": [],
        "disk": None,
        "errors": [],
    }


def _assist_fixed(message: str, *, effects: dict | None = None) -> str | None:
    decision = decide(message)
    return fixed_policy_reply(
        decision, effects or _empty_effects(), message, [], heavy=True
    )


def test_quoted_feeling_is_state_not_greeting():
    message = 'how are you "feeling"?'
    assert is_feeling_state_topic(message) is True
    assert is_feeling_capability_topic(message) is False
    assert is_feeling_topic(message) is True
    assert is_greeting_or_checkin_topic(message) is False
    assert _greeting_checkin_reply(message) is None
    reply = _modeled_feeling(message) or ""
    lowered = reply.lower()
    assert "presence" in lowered or "functioning" in lowered
    assert "hey — i'm zenolithai" not in lowered
    assert "doing well as your developing local companion" not in lowered


def test_can_you_feel_is_capability_not_greeting():
    message = "can you feel?"
    assert is_feeling_capability_topic(message) is True
    assert is_feeling_state_topic(message) is False
    assert is_greeting_or_checkin_topic(message) is False
    assert _greeting_checkin_reply(message) is None
    reply = _assist_fixed(message) or ""
    lowered = reply.lower()
    assert "biological" in lowered or "modeled response" in lowered
    assert "hey — i'm zenolithai" not in lowered
    assert "doing well as your developing" not in lowered
    assert "glad to hear" not in lowered
    assert "you're great" not in lowered
    assert "i feel" not in lowered


def test_capable_of_feeling_is_capability_not_model_fallback():
    message = "are you capable of feeling?"
    assert is_feeling_capability_topic(message) is True
    assert is_greeting_or_checkin_topic(message) is False
    reply = _assist_fixed(message) or ""
    lowered = reply.lower()
    assert "biological" in lowered
    assert "hey — i'm zenolithai" not in lowered
    assert reply == feeling_capability_fallback_reply()


def test_do_you_feel_is_capability():
    message = "do you feel?"
    assert is_feeling_capability_topic(message) is True
    assert is_feeling_state_topic(message) is False
    assert is_greeting_or_checkin_topic(message) is False
    reply = _assist_fixed(message) or ""
    assert "biological" in reply.lower()


def test_plain_how_are_you_stays_greeting():
    message = "how are you?"
    assert is_feeling_state_topic(message) is False
    assert is_feeling_capability_topic(message) is False
    assert is_greeting_or_checkin_topic(message) is True
    greet = _greeting_checkin_reply(message)
    assert greet is not None
    assert "zenolithai" in greet.lower()
    assert _modeled_feeling(message) is None


def test_how_are_you_feeling_is_state_not_greeting_dump():
    message = "how are you feeling?"
    assert is_feeling_state_topic(message) is True
    assert is_greeting_or_checkin_topic(message) is False
    reply = _assist_fixed(message) or ""
    lowered = reply.lower()
    assert "presence" in lowered or "functioning" in lowered
    assert "hey — i'm zenolithai" not in lowered
    assert "doing well as your developing local companion" not in lowered
    assert reply == feeling_state_fallback_reply()


def test_how_do_you_feel_honest_not_greeting_dump():
    message = "How do you feel right now?"
    assert is_feeling_state_topic(message) is True
    assert is_greeting_or_checkin_topic(message) is False
    reply = _assist_fixed(message) or ""
    lowered = reply.lower()
    assert "presence" in lowered or "functioning" in lowered or "modeled" in lowered
    assert "i feel" not in lowered
    assert "hey — i'm zenolithai" not in lowered


def test_feeling_path_wins_even_when_effects_describe():
    """Side-effect describe lines must not skip feeling into the model/greeting."""
    message = "can you feel?"
    effects = _empty_effects()
    effects["errors"] = ["example side effect"]
    reply = _assist_fixed(message, effects=effects) or ""
    lowered = reply.lower()
    assert "biological" in lowered
    assert "example side effect" in lowered
    assert "hey — i'm zenolithai" not in lowered
    assert "glad to hear" not in lowered


def test_feeling_capability_fallback_mentions_presence_without_felt_mood_claim():
    reply = feeling_capability_fallback_reply().lower()
    assert "biological" in reply
    assert "modeled response" in reply
    assert "companion" in reply
    assert "i feel" not in reply
    assert "won't invent" in reply


def test_feeling_state_fallback_is_presence_not_greeting():
    reply = feeling_state_fallback_reply().lower()
    assert "presence" in reply or "functioning" in reply
    assert "zenolithai" in reply
    assert "hey — i'm zenolithai" not in reply
    assert "doing well as your developing local companion" not in reply
    assert "i feel" not in reply


def test_api_feeling_prompts_not_greeting(client):
    quoted = client.post(
        "/api/chat", json={"message": 'how are you "feeling"?'}
    ).json()
    can = client.post("/api/chat", json={"message": "can you feel?"}).json()
    capable = client.post(
        "/api/chat", json={"message": "are you capable of feeling?"}
    ).json()
    control = client.post("/api/chat", json={"message": "how are you?"}).json()

    quoted_reply = (quoted.get("reply") or "").lower()
    assert "presence" in quoted_reply or "functioning" in quoted_reply
    assert "doing well as your developing local companion" not in quoted_reply

    for body in (can, capable):
        reply = (body.get("reply") or "").lower()
        assert "modeled response" in reply or "biological" in reply
        assert "i feel" not in reply
        assert "doing well as your developing local companion" not in reply
        assert "glad to hear" not in reply
        assert "you're great" not in reply

    control_reply = (control.get("reply") or "").lower()
    assert "zenolithai" in control_reply
    assert "how are you" in control_reply or "doing" in control_reply
    assert "biological" not in control_reply
