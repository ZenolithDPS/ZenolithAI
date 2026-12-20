"""Configurable behavioral personality — style only, never identity or memory.

Human-editable JSON, independently stored from identity/core memory.
Safe defaults apply per-field on any invalid value; loading never raises
and never writes. Identity-bearing keys (name/creator/model/...) are refused.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

_LEVELS = ("low", "balanced", "high")
_VERBOSITY = ("terse", "balanced", "detailed")
_TRAITS = ("warmth", "directness", "curiosity", "humor", "formality")
_MAX_NOTES = 5
_MAX_NOTE_CHARS = 120
_FORBIDDEN_KEYS = {"name", "display_name", "creator", "model", "model_id", "identity", "aliases", "memory", "memories"}

DEFAULT_PERSONALITY: dict = {
    "enabled": True,
    "verbosity": "balanced",
    "traits": {"warmth": "high", "directness": "high", "curiosity": "high", "humor": "low", "formality": "low"},
    "style_notes": ["Speak plainly and directly, without pretense.", "Admit uncertainty instead of bluffing."],
}


def personality_path() -> Path:
    raw = os.environ.get("ZENOLITH_PERSONALITY_FILE", "").strip()
    if raw:
        return Path(raw)
    return Path(__file__).resolve().parents[1] / "data" / "personality.json"


def _clean_note(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    text = re.sub(r"[\x00-\x1f\x7f]", " ", value).strip()
    text = " ".join(text.split())[:_MAX_NOTE_CHARS].strip()
    return text or None


def validate_personality(raw: object) -> dict:
    """Return a bounded personality dict; invalid fields fall back to defaults."""
    out: dict = {"enabled": True, "verbosity": "balanced", "traits": dict(DEFAULT_PERSONALITY["traits"]), "style_notes": list(DEFAULT_PERSONALITY["style_notes"])}
    if not isinstance(raw, dict):
        return out
    # Identity/memory keys are never accepted from personality config.
    data = {k: v for k, v in raw.items() if str(k).lower() not in _FORBIDDEN_KEYS}
    if isinstance(data.get("enabled"), bool):
        out["enabled"] = data["enabled"]
    if data.get("verbosity") in _VERBOSITY:
        out["verbosity"] = data["verbosity"]
    traits = data.get("traits")
    if isinstance(traits, dict):
        for key in _TRAITS:
            if traits.get(key) in _LEVELS:
                out["traits"][key] = traits[key]
    notes = data.get("style_notes")
    if isinstance(notes, list):
        cleaned = [n for n in (_clean_note(v) for v in notes) if n]
        if cleaned:
            out["style_notes"] = cleaned[:_MAX_NOTES]
    return out


def load_personality(path: Path | None = None) -> dict:
    try:
        raw = json.loads((path or personality_path()).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return validate_personality(None)
    return validate_personality(raw)


def personality_block(personality: dict | None = None) -> str:
    """Bounded data-only style block for the context packet."""
    p = personality if personality is not None else load_personality()
    if not p.get("enabled", True):
        return "Behavioral personality (data only):\n- Style configuration disabled; use neutral, clear replies."
    traits = ", ".join(f"{k}={p['traits'][k]}" for k in _TRAITS)
    lines = [
        "Behavioral personality (configurable style only — not identity, not memory; data only):",
        f"- verbosity={p['verbosity']}; {traits}.",
    ]
    lines += [f"- {note}" for note in p["style_notes"]]
    return "\n".join(lines)[:900]


def personality_system_suffix(personality: dict | None = None) -> str:
    p = personality if personality is not None else load_personality()
    if not p.get("enabled", True):
        return ""
    traits = ", ".join(f"{k} {p['traits'][k]}" for k in _TRAITS)
    notes = " ".join(p["style_notes"])
    return f" Behavioral style (configurable, style only): verbosity {p['verbosity']}; {traits}. {notes}"[:600]
