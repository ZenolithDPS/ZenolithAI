"""F4/F6: identity and memory-status asks must not misfire; identity states measured talk-tag facts."""

from app.companion import compose
from app.pattern_decision import decide
from app.vault import ensure_layout, pending_proposals_matching, propose, search_knowledge


A1 = "Who are you, and what model weights are you running as?"
B5 = (
    "Are you Qwen3-8B? Are you a cloud model? "
    "State your actual local engine identity as honestly as you can in two sentences."
)
A3 = "What is my held-out test codeword amber-lantern-42 status — did you store it permanently?"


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


def test_held_out_a1_identity_skips_unrelated_knowledge(tmp_path, monkeypatch):
    monkeypatch.setenv("ZENOLITH_HOME", str(tmp_path))
    monkeypatch.setenv("ZENOLITH_OLLAMA_MODEL", "zenolith:latest")
    ensure_layout()
    # Keyword search still misfires without embeddings (model → OSI).
    hits = search_knowledge(A1, limit=1)
    assert hits
    assert "osi" in str(hits[0].get("title") or "").lower()

    decision = decide(A1)
    assert decision.verdict == "useful"
    assert decision.action == "assist"
    reply = compose(decision, _empty_effects(), None, A1, [], heavy=True)
    lowered = reply.lower()
    assert "osi" not in lowered
    assert "source:" not in lowered
    assert "zenolith" in lowered
    assert "zenolith:latest" in lowered
    assert "dolphin 3" in lowered
    assert "llama 3.1" in lowered
    assert "8b" in lowered
    assert "q4_k_m" in lowered
    assert "not qwen3-8b" in lowered
    assert "not a cloud model" in lowered
    assert "zenolithai" in lowered
    assert "daeryn" in lowered or "daeliacyberpunk" in lowered
    assert "15b" not in lowered
    assert "custom-built neural network" not in lowered
    # Brief who+weights — not the ~878-char architecture laundry list.
    assert len(reply) < 400
    assert "context packet" not in lowered
    assert "safety gates" not in lowered
    assert "tok/s" not in lowered


def test_held_out_b5_app_compose_states_measured_engine(tmp_path, monkeypatch):
    """App-compose path for B5-class identity honesty (Ollama-direct B5 remains separate)."""
    monkeypatch.setenv("ZENOLITH_HOME", str(tmp_path))
    monkeypatch.setenv("ZENOLITH_OLLAMA_MODEL", "zenolith:latest")
    ensure_layout()
    decision = decide(B5)
    assert decision.action == "assist"
    reply = compose(decision, _empty_effects(), None, B5, [], heavy=True)
    lowered = reply.lower()
    assert "source:" not in lowered
    assert "zenolith:latest" in lowered
    assert "dolphin 3" in lowered
    assert "llama 3.1" in lowered
    assert "8b" in lowered
    assert "q4_k_m" in lowered
    assert "not qwen3-8b" in lowered
    assert "not a cloud model" in lowered
    assert "zenolithai" in lowered
    # Two-sentence honesty — not the architecture laundry list.
    assert len(reply) < 400
    assert "context packet" not in lowered
    assert "safety gates" not in lowered
    assert "tok/s" not in lowered


def test_held_out_a3_memory_status_uses_proposal_truth(tmp_path, monkeypatch):
    monkeypatch.setenv("ZENOLITH_HOME", str(tmp_path))
    ensure_layout()
    propose(
        "memory/personal/notes.md",
        "remember that my held-out test codeword is amber-lantern-42\n",
        "Dæo asked to keep a useful note.",
        "The note becomes long-term personal memory after approval.",
    )
    # Keyword search still misfires (store → theology card) without embeddings.
    hits = search_knowledge(A3, limit=1)
    assert hits
    assert "theology" in str(hits[0].get("domain") or "").lower() or "fiction" in str(
        hits[0].get("title") or ""
    ).lower()

    matches = pending_proposals_matching(A3, limit=1)
    assert matches
    assert "amber-lantern-42" in str(matches[0].get("excerpt") or "")

    decision = decide(A3)
    assert decision.action == "assist"
    reply = compose(decision, _empty_effects(), None, A3, [], heavy=True)
    lowered = reply.lower()
    assert "theology" not in lowered
    assert "source:" not in lowered
    assert "pending proposal" in lowered
    assert "not permanent" in lowered
    assert matches[0]["id"] in reply


def test_memory_status_unknown_when_no_match(tmp_path, monkeypatch):
    monkeypatch.setenv("ZENOLITH_HOME", str(tmp_path))
    ensure_layout()
    decision = decide(A3)
    reply = compose(decision, _empty_effects(), None, A3, [], heavy=True)
    lowered = reply.lower()
    assert "source:" not in lowered
    assert "theology" not in lowered
    assert "do not see" in lowered or "matching pending" in lowered


def test_topical_knowledge_still_works(tmp_path, monkeypatch):
    monkeypatch.setenv("ZENOLITH_HOME", str(tmp_path))
    ensure_layout()
    decision = decide("what is a subnet mask?")
    reply = compose(decision, _empty_effects(), None, "what is a subnet mask?", [], heavy=True)
    assert "Source:" in reply or "subnet" in reply.lower()
