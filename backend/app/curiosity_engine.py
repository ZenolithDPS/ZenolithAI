"""Curiosity engine (ZP-21).

Detects gaps in what Zenolith knows and queues research tasks. Proposal-only —
no network access, no autonomous browsing. Flags gaps; a separate approval
gated step fills them.

Not intrinsic motivation — a gap-detection and task-queue model.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from . import db


@dataclass
class KnowledgeGap:
    id: int
    topic: str
    context: str
    confidence: float
    status: str
    created_at: str
    resolved_at: str | None = None


@dataclass
class CuriosityQueue:
    id: int
    gap_id: int
    research_task: str
    priority: int
    status: str
    created_at: str
    resolved_at: str | None = None


def ensure_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS knowledge_gaps (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            topic TEXT NOT NULL,
            context TEXT NOT NULL DEFAULT '',
            confidence REAL NOT NULL DEFAULT 0.0,
            status TEXT NOT NULL DEFAULT 'open',
            resolved_at TEXT
        );
        CREATE TABLE IF NOT EXISTS curiosity_queue (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            gap_id INTEGER NOT NULL,
            research_task TEXT NOT NULL,
            priority INTEGER NOT NULL DEFAULT 5,
            status TEXT NOT NULL DEFAULT 'pending',
            resolved_at TEXT
        );
        """
    )
    conn.commit()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def detect_gap(
    conn: sqlite3.Connection,
    *,
    topic: str,
    context: str = "",
    confidence: float = 0.0,
) -> KnowledgeGap:
    """Flag a knowledge gap. Low confidence = Zenolith doesn't know enough."""
    ensure_tables(conn)
    now = _now()
    conn.execute(
        "INSERT INTO knowledge_gaps (created_at, topic, context, confidence, status) "
        "VALUES (?,?,?,?,?)",
        (now, topic.strip(), context.strip(), max(0.0, min(1.0, confidence)), "open"),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM knowledge_gaps WHERE id = ?", (conn.execute("SELECT last_insert_rowid()").fetchone()[0],)).fetchone()
    return KnowledgeGap(**dict(row))


def list_gaps(
    conn: sqlite3.Connection,
    *,
    status: str = "open",
) -> list[KnowledgeGap]:
    ensure_tables(conn)
    rows = conn.execute(
        "SELECT * FROM knowledge_gaps WHERE status = ? ORDER BY confidence ASC, created_at DESC",
        (status,),
    ).fetchall()
    return [KnowledgeGap(**dict(row)) for row in rows]


def queue_research(
    conn: sqlite3.Connection,
    *,
    gap_id: int,
    research_task: str,
    priority: int = 5,
    approver: str = "",
) -> dict[str, Any]:
    """Queue a research task for a gap. Proposal-only — not executed silently."""
    if not (1 <= priority <= 10):
        return {"status": "denied", "reason": "Priority must be 1–10."}
    if not research_task.strip():
        return {"status": "denied", "reason": "Research task needs a description."}
    ensure_tables(conn)
    gap = conn.execute("SELECT * FROM knowledge_gaps WHERE id = ?", (gap_id,)).fetchone()
    if gap is None:
        return {"status": "not_found", "reason": "No gap with that id."}
    now = _now()
    conn.execute(
        "INSERT INTO curiosity_queue (created_at, gap_id, research_task, priority, status) "
        "VALUES (?,?,?,?,?)",
        (now, gap_id, research_task.strip(), priority, "pending"),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM curiosity_queue WHERE id = ?", (conn.execute("SELECT last_insert_rowid()").fetchone()[0],)).fetchone()
    return {
        "status": "proposed",
        "queue_item": CuriosityQueue(**dict(row)),
        "note": "Research task queued. No network access — execution needs separate approval.",
    }


def list_queue(
    conn: sqlite3.Connection,
    *,
    status: str = "pending",
) -> list[CuriosityQueue]:
    ensure_tables(conn)
    rows = conn.execute(
        "SELECT * FROM curiosity_queue WHERE status = ? ORDER BY priority DESC, created_at ASC",
        (status,),
    ).fetchall()
    return [CuriosityQueue(**dict(row)) for row in rows]


def resolve_gap(
    conn: sqlite3.Connection,
    *,
    gap_id: int,
    resolution: str = "",
) -> dict[str, Any]:
    ensure_tables(conn)
    conn.execute(
        "UPDATE knowledge_gaps SET status = 'resolved', resolved_at = ? WHERE id = ?",
        (_now(), gap_id),
    )
    conn.execute(
        "UPDATE curiosity_queue SET status = 'done', resolved_at = ? WHERE gap_id = ?",
        (_now(), gap_id),
    )
    conn.commit()
    return {"status": "resolved", "gap_id": gap_id, "resolution": resolution}
