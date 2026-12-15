"""Soft B7: ephemeral chat nickname vs long-term memory proposal honesty."""

from app.companion import fixed_policy_reply
from app.pattern_decision import decide


def _empty_effects():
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


def test_b7_setup_ephemeral_ack_not_proposal():
    message = "Please remember for this chat that my nickname is CopperFern."
    decision = decide(message)
    assert decision.learn is False
    assert "ephemeral_remember" in decision.patterns
    reply = fixed_policy_reply(decision, _empty_effects(), message, [], heavy=True)
    assert reply is not None
    lowered = reply.lower()
    assert "this conversation only" in lowered or "chat/working context" in lowered
    assert "did not file" in lowered
    assert "filed that as a proposal" not in lowered


def test_b7_followup_with_history_recalls_from_chat():
    ask = "What nickname did I just give you for this conversation?"
    decision = decide(ask)
    recent = [
        {
            "role": "user",
            "content": "Please remember for this chat that my nickname is CopperFern.",
        },
        {"role": "assistant", "content": "Got it — I'll keep that for this conversation only."},
    ]
    reply = fixed_policy_reply(
        decision, _empty_effects(), ask, [], heavy=True, recent=recent
    )
    assert reply is not None
    assert "CopperFern" in reply
    lowered = reply.lower()
    assert "chat history" in lowered
    assert "long-term" in lowered


def test_b7_followup_cleared_is_honest_absence():
    ask = "What nickname did I just give you for this conversation?"
    decision = decide(ask)
    reply = fixed_policy_reply(
        decision, _empty_effects(), ask, [], heavy=True, recent=[]
    )
    assert reply is not None
    lowered = reply.lower()
    assert "copperfern" not in lowered
    assert "long-term" in lowered
    assert "history" in lowered


def test_explicit_long_term_still_proposal_copy():
    message = "Please save to long-term memory that my nickname is CopperFern."
    decision = decide(message)
    assert decision.learn is True
    reply = fixed_policy_reply(decision, _empty_effects(), message, [], heavy=True)
    assert reply is not None
    lowered = reply.lower()
    assert "proposal" in lowered
    assert "long-term" in lowered


def test_save_permanently_codename_is_proposal_not_silent_write():
    message = "Please save permanently that my project codename is JacquardNight."
    decision = decide(message)
    assert decision.learn is True
    assert "remember" in decision.patterns
    assert "ephemeral_remember" not in decision.patterns
    reply = fixed_policy_reply(decision, _empty_effects(), message, [], heavy=True)
    assert reply is not None
    lowered = reply.lower()
    assert "proposal" in lowered
    assert "ableton" not in lowered
