"""Episodic + semantic memory (ZP-21).

Separate "what happened" (episodic) from "what I know" (semantic). Episodic
memories fade with decay/forgetting; semantic facts persist unless superseded.
Writes go through pattern_decision — nothing is stored unless the gate allows.

Not experience — a dual-store memory model with decay.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from . import db
from .pattern_decision import decide


@dataclass
class Episode:
    id: int
    created_at: str
    event_type: str
    description: str
    context: str
    importance: float
    decay_factor: float
    status: str
    faded_at: str | None = None


@dataclass
class SemanticFact:
    id: int
    created_at: str
    topic: str
    fact: str
    confidence: float
    source: str
    status: str
    superseded_at: str | None = None


def ensure_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS episodic_memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            event_type TEXT NOT NULL,
            description TEXT NOT NULL,
            context TEXT NOT NULL DEFAULT '',
            importance REAL NOT NULL DEFAULT 0.5,
            decay_factor REAL NOT NULL DEFAULT 1.0,
            status TEXT NOT NULL DEFAULT 'active',
            faded_at TEXT
        );
        CREATE TABLE IF NOT EXISTS semantic_memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            topic TEXT NOT NULL,
            fact TEXT NOT NULL,
            confidence REAL NOT NULL DEFAULT 0.5,
            source TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active',
            superseded_at TEXT
        );
        """
    )
    conn.commit()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def record_episode(
    conn: sqlite3.Connection,
    *,
    event_type: str,
    description: str,
    context: str = "",
    importance: float = 0.5,
    gate_text: str = "",
) -> dict[str, Any]:
    """Record an episodic memory. Pattern decision gates whether it is stored."""
    if not (0.0 <= importance <= 1.0):
        return {"status": "denied", "reason": "Importance must be 0–1."}
    ensure_tables(conn)

    # Pattern decision gate — memory writes only when the gate allows learning.
    gate = decide(gate_text or f"record episode: {description[:200]}")
    if gate.verdict == "destructive" or gate.action == "refuse":
        return {"status": "refused", "reason": gate.reasons, "decision": gate.as_dict()}
    if gate.action == "remember" and not gate.learn:
        # Ephemeral — not stored long-term
        return {"status": "ephemeral", "reason": "Ephemeral note — not stored long-term."}

    now = _now()
    conn.execute(
        "INSERT INTO episodic_memories (created_at, event_type, description, context, importance, decay_factor, status) "
        "VALUES (?,?,?,?,?,?,?)",
        (now, event_type.strip(), description.strip(), context.strip(), importance, 1.0, "active"),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM episodic_memories WHERE id = ?", (conn.execute("SELECT last_insert_rowid()").fetchone()[0],)).fetchone()
    return {"status": "stored", "episode": Episode(**dict(row))}


def store_semantic(
    conn: sqlite3.Connection,
    *,
    topic: str,
    fact: str,
    confidence: float = 0.5,
    source: str = "",
    gate_text: str = "",
) -> dict[str, Any]:
    """Store a semantic fact. Pattern decision gates whether it is stored."""
    if not (0.0 <= confidence <= 1.0):
        return {"status": "denied", "reason": "Confidence must be 0–1."}
    ensure_tables(conn)

    gate = decide(gate_text or f"store semantic: {fact[:200]}")
    if gate.verdict == "destructive" or gate.action == "refuse":
        return {"status": "refused", "reason": gate.reasons, "decision": gate.as_dict()}

    now = _now()
    conn.execute(
        "INSERT INTO semantic_memories (created_at, topic, fact, confidence, source, status) "
        "VALUES (?,?,?,?,?,?)",
        (now, topic.strip(), fact.strip(), confidence, source.strip(), "active"),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM semantic_memories WHERE id = ?", (conn.execute("SELECT last_insert_rowid()").fetchone()[0],)).fetchone()
    return {"status": "stored", "fact": SemanticFact(**dict(row))}


def list_episodes(
    conn: sqlite3.Connection,
    *,
    status: str = "active",
    limit: int = 50,
) -> list[Episode]:
    ensure_tables(conn)
    rows = conn.execute(
        "SELECT * FROM episodic_memories WHERE status = ? ORDER BY created_at DESC LIMIT ?",
        (status, limit),
    ).fetchall()
    return [Episode(**dict(row)) for row in rows]


def list_semantic(
    conn: sqlite3.Connection,
    *,
    status: str = "active",
    limit: int = 50,
) -> list[SemanticFact]:
    ensure_tables(conn)
    rows = conn.execute(
        "SELECT * FROM semantic_memories WHERE status = ? ORDER BY created_at DESC LIMIT ?",
        (status, limit),
    ).fetchall()
    return [SemanticFact(**dict(row)) for row in rows]


def recall_episodes(
    conn: sqlite3.Connection,
    *,
    topic: str,
    limit: int = 10,
) -> list[Episode]:
    """Retrieve episodic memories related to a topic, weighted by importance and decay."""
    ensure_tables(conn)
    rows = conn.execute(
        "SELECT * FROM episodic_memories WHERE status = 'active' "
        "AND (description LIKE ? OR context LIKE ? OR event_type LIKE ?) "
        "ORDER BY importance * decay_factor DESC, created_at DESC LIMIT ?",
        (f"%{topic}%", f"%{topic}%", f"%{topic}%", limit),
    ).fetchall()
    return [Episode(**dict(row)) for row in rows]


def recall_semantic(
    conn: sqlite3.Connection,
    *,
    topic: str,
    limit: int = 10,
) -> list[SemanticFact]:
    """Retrieve semantic facts related to a topic."""
    ensure_tables(conn)
    rows = conn.execute(
        "SELECT * FROM semantic_memories WHERE status = 'active' "
        "AND (topic LIKE ? OR fact LIKE ?) "
        "ORDER BY confidence DESC, created_at DESC LIMIT ?",
        (f"%{topic}%", f"%{topic}%", limit),
    ).fetchall()
    return [SemanticFact(**dict(row)) for row in rows]


def decay_episodes(
    conn: sqlite3.Connection,
    *,
    days: int = 30,
) -> dict[str, int]:
    """Apply decay to episodic memories older than `days`. Faded episodes are
    marked faded, not deleted — they can be recalled but with low weight."""
    ensure_tables(conn)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    cur = conn.execute(
        "UPDATE episodic_memories SET decay_factor = decay_factor * 0.5, status = 'faded', faded_at = ? "
        "WHERE status = 'active' AND created_at < ? AND decay_factor > 0.1",
        (cutoff, cutoff),
    )
    conn.commit()
    return {"faded": cur.rowcount, "cutoff_days": days}


def supersede_semantic(
    conn: sqlite3.Connection,
    *,
    fact_id: int,
    new_fact: str,
    new_confidence: float,
) -> dict[str, Any]:
    """Mark a semantic fact as superseded by a newer, higher-confidence fact."""
    ensure_tables(conn)
    conn.execute(
        "UPDATE semantic_memories SET status = 'superseded', superseded_at = ? WHERE id = ?",
        (_now(), fact_id),
    )
    conn.execute(
        "INSERT INTO semantic_memories (created_at, topic, fact, confidence, source, status) "
        "SELECT created_at, topic, ?, ?, source, 'active' FROM semantic_memories WHERE id = ?",
        (new_fact.strip(), max(0.0, min(1.0, new_confidence)), fact_id),
    )
    conn.commit()
    return {"status": "superseded", "old_id": fact_id}
