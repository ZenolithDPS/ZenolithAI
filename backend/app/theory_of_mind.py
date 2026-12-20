"""Theory of mind model (ZP-21).

Models what the user knows, feels, and wants as separate from Zenolith itself.
Not mind-reading — a user model built from observed messages, updated only
when evidence is provided.

Theory of mind is modeling other minds; this implements user modeling without
claiming to know what another person actually thinks or feels.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from . import db


@dataclass
class UserModelEntry:
    id: int
    topic: str
    knows: bool  # modeled: does the user know this?
    confidence: float
    evidence: str
    updated_at: str


@dataclass
class UserStateEntry:
    id: int
    state_type: str  # feels, wants, knows
    value: str
    confidence: float
    updated_at: str


def ensure_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS user_knowledge_model (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            topic TEXT NOT NULL UNIQUE,
            knows INTEGER NOT NULL DEFAULT 0,
            confidence REAL NOT NULL DEFAULT 0.5,
            evidence TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS user_state_model (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            state_type TEXT NOT NULL,
            value TEXT NOT NULL,
            confidence REAL NOT NULL DEFAULT 0.5,
            updated_at TEXT NOT NULL
        );
        """
    )
    conn.commit()


VALID_STATE_TYPES = {"feels", "wants", "knows"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


def update_user_model(
    conn: sqlite3.Connection,
    *,
    topic: str,
    knows: bool,
    confidence: float,
    evidence: str = "",
) -> dict[str, Any]:
    """Update the model of what the user knows. Not mind-reading — an inference
    from observed messages and explicit statements."""
    if not (0.0 <= confidence <= 1.0):
        return {"status": "denied", "reason": "Confidence must be 0–1."}
    if not topic.strip():
        return {"status": "denied", "reason": "Topic is required."}
    ensure_tables(conn)
    now = _now()
    conn.execute(
        "INSERT INTO user_knowledge_model (topic, knows, confidence, evidence, updated_at) "
        "VALUES (?,?,?,?,?) "
        "ON CONFLICT(topic) DO UPDATE SET knows = excluded.knows, confidence = excluded.confidence, "
        "evidence = excluded.evidence, updated_at = excluded.updated_at",
        (topic.strip(), 1 if knows else 0, _clamp(confidence), evidence.strip(), now),
    )
    conn.commit()
    return {
        "status": "updated",
        "topic": topic.strip(),
        "knows": knows,
        "confidence": _clamp(confidence),
        "evidence": evidence.strip(),
        "updated_at": now,
        "note": "Modeled user knowledge — not mind-reading.",
    }


def user_knows(
    conn: sqlite3.Connection,
    *,
    topic: str,
) -> dict[str, Any] | None:
    """Query the modeled user knowledge for a topic."""
    ensure_tables(conn)
    row = conn.execute(
        "SELECT * FROM user_knowledge_model WHERE topic = ?",
        (topic.strip(),),
    ).fetchone()
    if row is None:
        return None
    return {
        "topic": row["topic"],
        "knows": bool(row["knows"]),
        "confidence": row["confidence"],
        "evidence": row["evidence"],
        "updated_at": row["updated_at"],
    }


def update_user_state(
    conn: sqlite3.Connection,
    *,
    state_type: str,
    value: str,
    confidence: float,
) -> dict[str, Any]:
    """Update the model of what the user feels or wants. Not actual empathy."""
    if state_type not in VALID_STATE_TYPES:
        return {"status": "denied", "reason": f"state_type must be one of {sorted(VALID_STATE_TYPES)}."}
    if not (0.0 <= confidence <= 1.0):
        return {"status": "denied", "reason": "Confidence must be 0–1."}
    if not value.strip():
        return {"status": "denied", "reason": "Value is required."}
    ensure_tables(conn)
    now = _now()
    conn.execute(
        "INSERT INTO user_state_model (state_type, value, confidence, updated_at) "
        "VALUES (?,?,?,?)",
        (state_type, value.strip(), _clamp(confidence), now),
    )
    conn.commit()
    return {
        "status": "updated",
        "state_type": state_type,
        "value": value.strip(),
        "confidence": _clamp(confidence),
        "updated_at": now,
        "note": "Modeled user state — not actual empathy.",
    }


def list_user_state(
    conn: sqlite3.Connection,
    *,
    state_type: str | None = None,
) -> list[UserStateEntry]:
    ensure_tables(conn)
    if state_type:
        rows = conn.execute(
            "SELECT * FROM user_state_model WHERE state_type = ? ORDER BY updated_at DESC",
            (state_type,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM user_state_model ORDER BY updated_at DESC"
        ).fetchall()
    return [UserStateEntry(**dict(row)) for row in rows]


def list_user_knowledge(
    conn: sqlite3.Connection,
) -> list[UserModelEntry]:
    ensure_tables(conn)
    rows = conn.execute(
        "SELECT * FROM user_knowledge_model ORDER BY updated_at DESC"
    ).fetchall()
    return [UserModelEntry(**dict(row)) for row in rows]
