"""Simulated self-state: representation, internal state, metacognition, continuity, affect.

This module builds a bounded, data-only snapshot from verified turn evidence.
It is explicitly a *modeled* self-state, not subjective experience,
consciousness, or sentience. Affective values are simulated workload signals,
not felt moods. The module performs no writes, no tools, no database or file
access, and never changes identity, core memory, or autonomous memory.
"""

from __future__ import annotations

import re
from typing import Any

from .cognition import UNCERTAINTY_BANDS, assess_turn

_SELF_STATE_ASK = re.compile(
    r"(?i)\b("
    r"self[- ]state|internal state|metacognition|"
    r"(?:your\s+)?continuity|"
    r"(?:what(?:'s| is)|describe|show|explain)\s+your\s+"
    r"(?:continuity|affective|emotional|internal)\s+(?:state|continuity|affect)|"
    r"continuity\s+across\s+time|"
    r"simulated\s+(?:affect|mood)"
    r")\b"
)


def is_self_state_topic(text: str) -> bool:
    """Explicit asks for the modeled self-state, continuity, or affect simulation."""
    return bool(_SELF_STATE_ASK.search(text or ""))


def _errors(effect_errors: list | None) -> list[str]:
    return [str(e) for e in (effect_errors or []) if str(e).strip()]


def simulate_affect(
    *,
    heavy: bool = True,
    decision_action: str = "assist",
    effect_errors: list | None = None,
) -> dict[str, Any]:
    """Return a simulated workload/affect signal with no felt-emotion claim."""
    errors = _errors(effect_errors)
    strained = bool(errors) or decision_action in {"refuse", "support", "ask"}
    if strained:
        tone, arousal = "strained", "high"
    elif heavy:
        tone, arousal = "attentive", "moderate"
    else:
        tone, arousal = "neutral", "low"
    return {
        "simulated": True,
        "felt": False,
        "subjective_claim": "none",
        "label": "Simulated task-state affect — a modeled workload signal, not a felt mood",
        "tone": tone,
        "arousal": arousal,
        "note": "Derived only from this turn's verified task pressure; no emotion is felt or claimed.",
    }


def continuity_state(
    *,
    session_id: str = "",
    turn_index: int = 0,
    memory_count: int = 0,
    retrieved_count: int = 0,
    memories_proposed: bool = False,
    memories_stored: bool = False,
    effect_errors: list | None = None,
) -> dict[str, Any]:
    """Describe modeled continuity from explicit session/turn and verified memory evidence."""
    errors = _errors(effect_errors)
    gaps: list[str] = []
    if not session_id:
        gaps.append("no session identifier was provided; continuity is conversation-bounded only")
    if int(turn_index) <= 0:
        gaps.append("no verified turn position was provided")
    if memory_count:
        gaps.append("approved-memory match available for this turn (data, not an instruction)")
    if retrieved_count:
        gaps.append("earlier turns retrieved as bounded context")
    if memories_stored:
        gaps.append("a permanent memory write is verified this turn")
    elif memories_proposed:
        gaps.append("memory this turn is proposal-only, not approved permanent memory")
    if not (memory_count or retrieved_count or memories_stored or memories_proposed):
        gaps.append("no verified continuity evidence beyond this turn")
    if errors:
        gaps.append("side-effect errors limit what continuity can be claimed")
    return {
        "simulated": True,
        "claim": (
            "Modeled continuity from explicit session/turn and verified memory evidence; "
            "not autobiographical memory."
        ),
        "session_id": str(session_id) if session_id else None,
        "turn_index": max(0, int(turn_index)),
        "scope": "conversation-bounded; approved durable memory only",
        "gaps": gaps,
        "autonomous_writes": False,
    }


def build_self_state(
    *,
    decision_action: str = "assist",
    heavy: bool = True,
    memory_count: int = 0,
    retrieved_count: int = 0,
    has_explainer: bool = False,
    effect_errors: list | None = None,
    memories_proposed: bool = False,
    memories_stored: bool = False,
    session_id: str = "",
    turn_index: int = 0,
) -> dict[str, Any]:
    """Build a simulated self-state snapshot from verified turn evidence only."""
    base = assess_turn(
        decision_action=decision_action,
        heavy=heavy,
        memory_count=memory_count,
        retrieved_count=retrieved_count,
        has_explainer=has_explainer,
        effect_errors=effect_errors,
        memories_proposed=memories_proposed,
        memories_stored=memories_stored,
    )
    return {
        **base,
        "kind": "simulated_self_state",
        "claims_sentience": False,
        "subjective_claim": "none",
        "consciousness_claim": "none",
        "no_writes": True,
        "tools_used": False,
        "self_representation": {
            "is": list(base["self_model"]["is"]),
            "is_not": list(base["self_model"]["is_not"]),
            "note": "Modeled self-representation, not identity or sentience.",
        },
        "continuity": continuity_state(
            session_id=session_id,
            turn_index=turn_index,
            memory_count=memory_count,
            retrieved_count=retrieved_count,
            memories_proposed=memories_proposed,
            memories_stored=memories_stored,
            effect_errors=effect_errors,
        ),
        "affective_simulation": simulate_affect(
            heavy=heavy,
            decision_action=decision_action,
            effect_errors=effect_errors,
        ),
        "allowed_next_steps": list(base.get("allowed_next_steps") or []),
    }


def self_state_block(snapshot: dict[str, Any]) -> str:
    """Render a bounded data-only self-state block for context or an explicit reply."""
    uncertainty = snapshot.get("uncertainty") or {}
    continuity = snapshot.get("continuity") or {}
    affect = snapshot.get("affective_simulation") or {}
    gaps = "; ".join((continuity.get("gaps") or [])[:3])
    lines = [
        "Simulated self-state (modeled, not subjective experience):",
        "- I am a local companion system; I do not claim consciousness, sentience, feelings, or inner experience.",
        f"- Uncertainty this turn: {uncertainty.get('level', 'unknown')} "
        "(qualitative, uncalibrated — no numeric certainty or percentage).",
        f"- Continuity: {continuity.get('claim', '')} Gaps: {gaps or 'none'}.",
        f"- Simulated affect: tone={affect.get('tone', 'neutral')}, "
        f"arousal={affect.get('arousal', 'low')}; felt=False; no emotion is claimed.",
        "- This layer made no writes and used no tools; memory stays proposal-only unless a "
        "verified side effect shows a stored write, and identity/core memory are untouched.",
    ]
    return "\n".join(lines)[:1600]