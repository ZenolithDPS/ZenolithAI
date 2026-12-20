"""Numerical mood/state model (ZP-21).

Not feelings — a state model. Tracks energy, curiosity, stress (0–100 floats)
that decay toward baseline over time and shift with events. Colors suggested
tone. All writes are proposal-only; nothing changes silently.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from . import db
from .power import get_setting, set_setting

SETTING_PREFIX = "mood_state."
BASELINE = {"energy": 60.0, "curiosity": 50.0, "stress": 30.0}
DECAY_PER_MINUTE = 0.02  # toward baseline per minute


@dataclass
class MoodState:
    energy: float
    curiosity: float
    stress: float
    updated_at: str


def _clamp(value: float) -> float:
    return max(0.0, min(100.0, value))


def _decay_value(current: float, baseline: float, minutes: float) -> float:
    move = (baseline - current) * DECAY_PER_MINUTE * minutes
    return _clamp(current + move)


def ensure_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS mood_state (
            key TEXT PRIMARY KEY,
            value REAL NOT NULL,
            baseline REAL NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS mood_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            event_type TEXT NOT NULL,
            intensity REAL NOT NULL,
            energy_delta REAL NOT NULL,
            curiosity_delta REAL NOT NULL,
            stress_delta REAL NOT NULL,
            note TEXT NOT NULL DEFAULT ''
        );
        """
    )
    conn.commit()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load(conn: sqlite3.Connection) -> dict[str, float]:
    ensure_tables(conn)
    out: dict[str, float] = {}
    for key in BASELINE:
        row = conn.execute(
            "SELECT value, baseline FROM mood_state WHERE key = ?", (key,)
        ).fetchone()
        if row is None:
            out[key] = float(BASELINE[key])
            conn.execute(
                "INSERT INTO mood_state (key, value, baseline, updated_at) VALUES (?,?,?,?)",
                (key, float(BASELINE[key]), float(BASELINE[key]), _now()),
            )
        else:
            out[key] = float(row["value"])
    conn.commit()
    return out


def get_state(conn: sqlite3.Connection, *, minutes_elapsed: float = 0.0) -> MoodState:
    """Return current mood state, optionally decayed by minutes elapsed."""
    raw = _load(conn)
    if minutes_elapsed > 0:
        for key in BASELINE:
            raw[key] = _decay_value(raw[key], BASELINE[key], minutes_elapsed)
        _save(conn, raw)
    return MoodState(
        energy=_clamp(raw["energy"]),
        curiosity=_clamp(raw["curiosity"]),
        stress=_clamp(raw["stress"]),
        updated_at=_now(),
    )


def _save(conn: sqlite3.Connection, values: dict[str, float]) -> None:
    now = _now()
    for key, value in values.items():
        conn.execute(
            "UPDATE mood_state SET value = ?, updated_at = ? WHERE key = ?",
            (_clamp(value), now, key),
        )
    conn.commit()


def apply_event(
    conn: sqlite3.Connection,
    *,
    event_type: str,
    intensity: float,
    energy_delta: float,
    curiosity_delta: float,
    stress_delta: float,
    note: str = "",
) -> MoodState:
    """Apply an event shift to mood state. Intensity scales deltas (0–1)."""
    raw = _load(conn)
    scale = max(0.0, min(1.0, intensity))
    raw["energy"] = _clamp(raw["energy"] + energy_delta * scale)
    raw["curiosity"] = _clamp(raw["curiosity"] + curiosity_delta * scale)
    raw["stress"] = _clamp(raw["stress"] + stress_delta * scale)
    _save(conn, raw)
    conn.execute(
        "INSERT INTO mood_events (created_at, event_type, intensity, energy_delta, curiosity_delta, stress_delta, note) "
        "VALUES (?,?,?,?,?,?,?)",
        (_now(), event_type, scale, energy_delta * scale, curiosity_delta * scale, stress_delta * scale, note),
    )
    conn.commit()
    return get_state(conn)


def tone_color(conn: sqlite3.Connection) -> dict[str, Any]:
    """Suggest a reply tone based on current mood state. Not a feeling — a heuristic."""
    state = get_state(conn)
    energy, curiosity, stress = state.energy, state.curiosity, state.stress
    tone = "neutral"
    if stress > 70:
        tone = "cautious"
    elif energy < 30:
        tone = "quiet"
    elif curiosity > 70 and stress < 40:
        tone = "engaged"
    elif energy > 70 and stress < 40:
        tone = "energetic"
    return {
        "tone": tone,
        "energy": state.energy,
        "curiosity": state.curiosity,
        "stress": state.stress,
        "suggestion": _tone_suggestion(tone),
    }


def _tone_suggestion(tone: str) -> str:
    return {
        "cautious": "Speak carefully. Avoid overcommitting.",
        "quiet": "Keep replies brief. Offer rest.",
        "engaged": "Ask follow-up questions. Explore.",
        "energetic": "Be proactive. Suggest next steps.",
        "neutral": "Steady, balanced replies.",
    }.get(tone, "Steady, balanced replies.")


def propose_event(
    conn: sqlite3.Connection,
    *,
    event_type: str,
    intensity: float,
    energy_delta: float,
    curiosity_delta: float,
    stress_delta: float,
    note: str = "",
    approver: str = "",
) -> dict[str, Any]:
    """Record a mood event. Mood state is not identity or core memory, so this
    applies directly but is logged. Not autonomous — must be called explicitly."""
    payload = {
        "event_type": event_type,
        "intensity": intensity,
        "energy_delta": energy_delta,
        "curiosity_delta": curiosity_delta,
        "stress_delta": stress_delta,
        "note": note,
        "approved_by": approver or "",
    }
    state = apply_event(
        conn,
        event_type=event_type,
        intensity=intensity,
        energy_delta=energy_delta,
        curiosity_delta=curiosity_delta,
        stress_delta=stress_delta,
        note=note,
    )
    return {
        "status": "applied",
        "event": payload,
        "resulting_state": {
            "energy": state.energy,
            "curiosity": state.curiosity,
            "stress": state.stress,
        },
    }
