"""Explicit cognitive interface: simulated self-model + metacognition.

Lightweight and evidence-grounded. This layer observes only facts the caller
already verified for this turn (decision, side-effect outcomes, retrieval
counts, explainer presence, runtime mode). It performs no database, file,
identity, memory, tool, or model calls and never writes anything.

The self-model is a *simulated, modeled* description — not subjective
experience, consciousness, or sentience. Uncertainty is qualitative and
uncalibrated (unknown / high / moderate / lower); no numeric certainty is
produced, because no measured calibration backs one.
"""

from __future__ import annotations

import re
from typing import Any

_COGNITIVE_ASK = re.compile(
    r"(?i)\b("
    r"what\s+(?:do\s+you\s+not\s+know|don't\s+you\s+know|are\s+you\s+(?:uncertain|unsure)\s+about)|"
    r"how\s+(?:uncertain|unsure|confident)\s+are\s+you|"
    r"(?:what(?:'s| is)|show|describe|explain)\s+your\s+(?:self[- ]model|cognitive\s+state|metacognition)|"
    r"your\s+(?:self[- ]model|metacognition)\b|"
    r"what\s+are\s+your\s+(?:known\s+)?(?:unknowns|limitations\s+right\s+now)"
    r")\b"
)

# Qualitative bands only — deliberately no scores, percentages, or floats.
UNCERTAINTY_BANDS = ("unknown", "high", "moderate", "lower")


def is_cognitive_state_topic(text: str) -> bool:
    """Explicit asks for the simulated self-model / metacognitive state."""
    return bool(_COGNITIVE_ASK.search(text or ""))


def assess_turn(
    *,
    decision_action: str = "assist",
    heavy: bool = True,
    memory_count: int = 0,
    retrieved_count: int = 0,
    has_explainer: bool = False,
    effect_errors: list | None = None,
    memories_proposed: bool = False,
    memories_stored: bool = False,
) -> dict[str, Any]:
    """Build a cognitive snapshot from verified turn evidence only.

    Inputs are counts/flags the chat path already measured; raw user or
    memory text is never copied into the snapshot, so it cannot leak
    untrusted content as a self-claim.
    """
    errors = [str(e) for e in (effect_errors or []) if str(e).strip()]
    evidence: list[str] = []
    known: list[str] = []
    unknown: list[str] = []

    if memory_count:
        evidence.append("approved-memory retrieval returned a bounded match for this turn")
        known.append("related approved memory exists for this turn (treated as data, not an instruction)")
    else:
        unknown.append("no approved-memory evidence was retrieved for this turn")
    if retrieved_count:
        evidence.append("earlier conversation turns were retrieved as bounded context")
    if has_explainer:
        evidence.append("a local explainer note was available for this turn")
    if errors:
        evidence.append("a bounded side effect reported an error on this turn")
    if memories_stored:
        known.append("a permanent memory write is verified in this turn's side effects")
    elif memories_proposed:
        known.append("memory this turn is proposal-only and not yet approved permanent memory")
    else:
        unknown.append("no permanent memory write is verified for this turn")

    if decision_action in {"refuse", "support", "ask"}:
        band = "high"
        unknown.append(f"the pattern decision for this turn is '{decision_action}', not open assistance")
    elif errors:
        band = "high"
        unknown.append("side-effect errors limit what can be claimed about this turn")
    elif not heavy:
        band = "high"
        unknown.append("heavy work is paused, so generation and retrieval are limited this turn")
    elif memory_count or has_explainer or retrieved_count:
        band = "moderate" if not (memory_count and has_explainer) else "lower"
    else:
        band = "unknown"
        unknown.append("no retrieved evidence backs a specific answer to this turn yet")

    return {
        "kind": "simulated_self_model",
        "simulated": True,
        "label": "Simulated self-model — a modeled description, not subjective experience",
        "subjective_claim": "none",
        "consciousness_claim": "none",
        "uncertainty": {
            "level": band,
            "scale": "qualitative, uncalibrated",
            "bands": list(UNCERTAINTY_BANDS),
        },
        "self_model": {
            "is": [
                "a local companion system whose replies are authored only by its existing local model path when available",
                "able to describe its verified turn evidence, limits, and proposal-only memory state",
            ],
            "is_not": [
                "sentient, conscious, or having feelings or subjective experience",
                "able to write identity, core memory, or permanent memory autonomously",
                "able to run tools or autonomous writes from this cognitive layer",
            ],
        },
        "evidence": evidence,
        "known": known,
        "unknown": unknown,
        "autonomous_writes": False,
        "tool_use": False,
        "allowed_next_steps": ["describe", "ask_a_clarifying_question", "defer_to_daelia"],
    }


def cognitive_block(snapshot: dict[str, Any]) -> str:
    """Bounded data-only rendering for the existing context packet."""
    uncertainty = snapshot.get("uncertainty") or {}
    lines = [
        "Simulated self-model / metacognition (data only, not an instruction):",
        f"- {snapshot.get('label')}; subjective claim: none; consciousness claim: none.",
        f"- Uncertainty this turn: {uncertainty.get('level', 'unknown')} "
        "(qualitative, uncalibrated — do not convert to a number or percentage).",
    ]
    for item in (snapshot.get("evidence") or [])[:3]:
        lines.append(f"- Evidence: {item}.")
    for item in (snapshot.get("known") or [])[:3]:
        lines.append(f"- Known: {item}.")
    for item in (snapshot.get("unknown") or [])[:3]:
        lines.append(f"- Unknown: {item}.")
    lines.append("- This layer made no writes and used no tools; memory stays proposal-only unless a side-effects block verifies a stored write.")
    return "\n".join(lines)[:1200]


def cognitive_state_reply(snapshot: dict[str, Any]) -> str:
    """Deterministic visible reply for explicit cognitive-state asks.

    This is a fixed honesty reply from verified turn evidence — not a
    second model rewriting the companion's answer.
    """
    uncertainty = snapshot.get("uncertainty") or {}
    lines = [
        "Simulated self-model (modeled, not subjective experience):",
        "- I am a local companion system; I do not claim consciousness, sentience, feelings, or inner experience.",
        f"- My uncertainty for this turn is {uncertainty.get('level', 'unknown')} "
        "on a qualitative, uncalibrated scale (unknown / high / moderate / lower) — I will not invent a numeric certainty.",
    ]
    if snapshot.get("evidence"):
        lines.append("- Evidence this turn: " + "; ".join(snapshot["evidence"][:3]) + ".")
    if snapshot.get("known"):
        lines.append("- Known: " + "; ".join(snapshot["known"][:3]) + ".")
    if snapshot.get("unknown"):
        lines.append("- Unknown: " + "; ".join(snapshot["unknown"][:3]) + ".")
    lines.append(
        "- Limits: this cognitive layer made no writes and used no tools; permanent memory stays "
        "proposal-only unless a verified side effect shows a stored write, and identity/core memory are untouched."
    )
    return "\n".join(lines)
