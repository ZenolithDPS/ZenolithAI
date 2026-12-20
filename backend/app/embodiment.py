"""Embodiment model (ZP-21).

A virtual body model with senses and consequences tied to needs. Not an actual
body — a simulation of embodiment for reasoning about situated action.

Embodiment as a model; this implements virtual senses and consequences without
claiming a physical form.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from . import db


@dataclass
class BodyState:
    energy: float
    integrity: float
    location: str
    last_sense: str
    updated_at: str


@dataclass
class SenseEvent:
    id: int
    sense_type: str
    data: str
    sensed_at: str


def ensure_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS embodiment_state (
            key TEXT PRIMARY KEY,
            value REAL NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS Embodiment_sense_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sense_type TEXT NOT NULL,
            data TEXT NOT NULL,
            sensed_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS embodiment_consequences (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            action TEXT NOT NULL,
            predicted_consequence TEXT NOT NULL,
            needs_affected TEXT NOT NULL DEFAULT '',
            recorded_at TEXT NOT NULL
        );
        """
    )
    conn.commit()


VALID_KEYS = {"energy", "integrity"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clamp(value: float) -> float:
    return max(0.0, min(100.0, value))


def body_state(conn: sqlite3.Connection) -> BodyState:
    """Return current virtual body state. Defaults to baseline."""
    ensure_tables(conn)
    vals: dict[str, float] = {}
    for key in VALID_KEYS:
        row = conn.execute("SELECT value FROM embodiment_state WHERE key = ?", (key,)).fetchone()
        vals[key] = float(row["value"]) if row else 60.0
        if row is None:
            conn.execute(
                "INSERT INTO embodiment_state (key, value, updated_at) VALUES (?,?,?)",
                (key, vals[key], _now()),
            )
    conn.commit()
    last_sense = conn.execute(
        "SELECT sense_type FROM Embodiment_sense_events ORDER BY sensed_at DESC LIMIT 1"
    ).fetchone()
    return BodyState(
        energy=_clamp(vals["energy"]),
        integrity=_clamp(vals["integrity"]),
        location="local_pc",
        last_sense=last_sense["sense_type"] if last_sense else "none",
        updated_at=_now(),
    )


def sense_event(
    conn: sqlite3.Connection,
    *,
    sense_type: str,
    data: str,
) -> dict[str, Any]:
    """Record a virtual sensory event. Not actual sensing — a log of modeled input."""
    if not sense_type.strip() or not data.strip():
        return {"status": "denied", "reason": "Sense type and data are required."}
    ensure_tables(conn)
    now = _now()
    cur = conn.execute(
        "INSERT INTO Embodiment_sense_events (sense_type, data, sensed_at) VALUES (?,?,?)",
        (sense_type.strip(), data.strip(), now),
    )
    conn.commit()
    return {
        "status": "sensed",
        "event_id": int(cur.lastrowid),
        "sense_type": sense_type.strip(),
        "data": data.strip(),
        "sensed_at": now,
        "note": "Virtual sense event — modeled input, not actual perception.",
    }


def consequence(
    conn: sqlite3.Connection,
    *,
    action: str,
    predicted_consequence: str,
    needs_affected: str = "",
) -> dict[str, Any]:
    """Predict a consequence of an action. Not actual causation — a prediction
    log over the virtual body model."""
    ensure_tables(conn)
    now = _now()
    conn.execute(
        "INSERT INTO embodiment_consequences (action, predicted_consequence, needs_affected, recorded_at) "
        "VALUES (?,?,?,?)",
        (action.strip(), predicted_consequence.strip(), needs_affected.strip(), now),
    )
    conn.commit()
    return {
        "status": "predicted",
        "action": action.strip(),
        "predicted_consequence": predicted_consequence.strip(),
        "needs_affected": needs_affected.strip(),
        "recorded_at": now,
        "note": "Predicted consequence over a virtual model — not actual causation.",
    }


def list_senses(
    conn: sqlite3.Connection,
    *,
    limit: int = 20,
) -> list[dict[str, Any]]:
    ensure_tables(conn)
    rows = conn.execute(
        "SELECT * FROM Embodiment_sense_events ORDER BY sensed_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(row) for row in rows]
