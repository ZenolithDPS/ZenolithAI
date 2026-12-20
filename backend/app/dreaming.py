"""Dreaming model (ZP-21).

Offline memory replay: recombines episodic memories, runs what-if scenarios,
and consolidates what matters. Not actual dreaming — a memory replay and
imagination model operating on stored data only.

Dreaming as memory consolidation; this implements replay without claiming
offline consciousness.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from . import db
from .episodic_memory import list_episodes, list_semantic


@dataclass
class ReplayResult:
    memory_id: int
    source: str
    recombined: str
    replayed_at: str


@dataclass
class WhatIf:
    scenario: str
    basis: str
    imagined: str
    imagined_at: str


def ensure_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS dream_replays (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_type TEXT NOT NULL,
            source_id INTEGER NOT NULL,
            recombined TEXT NOT NULL,
            replayed_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS what_ifs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            scenario TEXT NOT NULL,
            basis TEXT NOT NULL DEFAULT '',
            imagined TEXT NOT NULL,
            imagined_at TEXT NOT NULL
        );
        """
    )
    conn.commit()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def replay_memory(
    conn: sqlite3.Connection,
    *,
    source_type: str,  # "episode" or "semantic"
    source_id: int,
) -> dict[str, Any]:
    """Replay a stored memory and recombine it into a new form. Not actually
    reliving — a text recombination over stored records."""
    ensure_tables(conn)
    now = _now()
    source_text = ""
    if source_type == "episode":
        row = conn.execute("SELECT * FROM episodic_memories WHERE id = ?", (source_id,)).fetchone()
        if row is None:
            return {"status": "not_found", "reason": "No episode with that id."}
        source_text = f"Episode: {row['description']} (context: {row['context']})"
    elif source_type == "semantic":
        row = conn.execute("SELECT * FROM semantic_memories WHERE id = ?", (source_id,)).fetchone()
        if row is None:
            return {"status": "not_found", "reason": "No semantic fact with that id."}
        source_text = f"Fact ({row['topic']}): {row['fact']} (confidence: {row['confidence']})"
    else:
        return {"status": "denied", "reason": "source_type must be 'episode' or 'semantic'."}

    # Simple recombination: reframe as a "what if" or "alternative telling"
    recombined = f"If this had been different: {source_text}"
    conn.execute(
        "INSERT INTO dream_replays (source_type, source_id, recombined, replayed_at) VALUES (?,?,?,?)",
        (source_type, source_id, recombined, now),
    )
    conn.commit()
    return {
        "status": "replayed",
        "source_type": source_type,
        "source_id": source_id,
        "recombined": recombined,
        "replayed_at": now,
    }


def what_if(
    conn: sqlite3.Connection,
    *,
    scenario: str,
    basis: str = "",
) -> dict[str, Any]:
    """Imagine an alternative scenario based on stored memories. Not actual
    imagination — a template recombination over existing facts."""
    if not scenario.strip():
        return {"status": "denied", "reason": "Scenario is required."}
    ensure_tables(conn)
    now = _now()
    # Pull relevant semantic facts as basis
    facts = list_semantic(conn, limit=5)
    basis_text = basis.strip() or "; ".join(f"{f.topic}: {f.fact[:80]}" for f in facts[:3]) or "no stored facts"
    imagined = f"What if: {scenario.strip()} — based on: {basis_text[:200]}"
    conn.execute(
        "INSERT INTO what_ifs (scenario, basis, imagined, imagined_at) VALUES (?,?,?,?)",
        (scenario.strip(), basis_text, imagined, now),
    )
    conn.commit()
    return {
        "status": "imagined",
        "scenario": scenario.strip(),
        "imagined": imagined,
        "imagined_at": now,
        "note": "Template recombination over stored data — not actual imagination.",
    }


def consolidate(
    conn: sqlite3.Connection,
    *,
    limit: int = 10,
) -> dict[str, Any]:
    """Select high-importance active episodes for consolidation into semantic
    facts. Not actual consolidation — a selection rule over stored data."""
    ensure_tables(conn)
    episodes = list_episodes(conn, status="active", limit=limit)
    candidates = [
        {
            "episode_id": e.id,
            "description": e.description[:120],
            "importance": e.importance,
            "suggested_semantic_topic": "consolidated_from_episode",
        }
        for e in episodes
        if e.importance >= 0.6
    ]
    return {
        "status": "consolidation_candidates",
        "candidates": candidates,
        "note": "These are proposals only — no semantic write happens without explicit approval.",
    }


def list_replays(
    conn: sqlite3.Connection,
    *,
    limit: int = 20,
) -> list[ReplayResult]:
    ensure_tables(conn)
    rows = conn.execute(
        "SELECT * FROM dream_replays ORDER BY replayed_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [ReplayResult(**dict(row)) for row in rows]
