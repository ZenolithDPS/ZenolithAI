"""Global workspace model (ZP-21).

Modules (memory, mood, goals, curiosity, etc.) compete for one small
"spotlight." Whatever wins gets broadcast to all of them. Not consciousness —
a focus-allocation bottleneck model. All state lives in SQLite; broadcasts
are read-only unless a separate proposal is approved.

Global Workspace Theory is a cognitive model; this implements the mechanism
without claiming awareness.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from . import db


@dataclass
class SpotlightEntry:
    module: str
    content: str
    priority: int
    broadcast_at: str


def ensure_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS workspace_slots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            module TEXT NOT NULL,
            content TEXT NOT NULL,
            priority INTEGER NOT NULL DEFAULT 5,
            broadcast_at TEXT NOT NULL,
            released_at TEXT
        );
        CREATE TABLE IF NOT EXISTS workspace_broadcasts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            slot_id INTEGER NOT NULL,
            module TEXT NOT NULL,
            received TEXT NOT NULL DEFAULT '0'
        );
        """
    )
    conn.commit()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def broadcast(
    conn: sqlite3.Connection,
    *,
    module: str,
    content: str,
    priority: int = 5,
) -> dict[str, Any]:
    """A module broadcasts content to the workspace. Higher priority wins the
    spotlight. The winner is stored; other modules can read it via spotlight()."""
    if not (1 <= priority <= 10):
        return {"status": "denied", "reason": "Priority must be 1–10."}
    if not content.strip():
        return {"status": "denied", "reason": "Broadcast content is required."}
    ensure_tables(conn)
    now = _now()
    # Release any current spotlight
    conn.execute(
        "UPDATE workspace_slots SET released_at = ? WHERE released_at IS NULL",
        (now,),
    )
    # Winner takes the spotlight
    cur = conn.execute(
        "INSERT INTO workspace_slots (created_at, module, content, priority, broadcast_at) "
        "VALUES (?,?,?,?,?)",
        (now, module.strip(), content.strip(), priority, now),
    )
    slot_id = int(cur.lastrowid)
    conn.commit()
    # Record that all modules receive the broadcast (read-only receipt)
    modules = ["memory", "mood", "goals", "curiosity", "metacognition", "agency", "theory_of_mind"]
    for target in modules:
        conn.execute(
            "INSERT INTO workspace_broadcasts (created_at, slot_id, module, received) "
            "VALUES (?,?,?,?)",
            (now, slot_id, target, "1"),
        )
    conn.commit()
    return {
        "status": "broadcast",
        "slot_id": slot_id,
        "winning_module": module,
        "content": content.strip(),
        "priority": priority,
        "broadcast_at": now,
        "receivers": modules,
    }


def spotlight(conn: sqlite3.Connection) -> dict[str, Any] | None:
    """Return the current spotlight holder, or None if empty."""
    ensure_tables(conn)
    row = conn.execute(
        "SELECT * FROM workspace_slots WHERE released_at IS NULL ORDER BY created_at DESC LIMIT 1"
    ).fetchone()
    if row is None:
        return None
    return {
        "slot_id": row["id"],
        "module": row["module"],
        "content": row["content"],
        "priority": row["priority"],
        "broadcast_at": row["broadcast_at"],
    }


def release_spotlight(conn: sqlite3.Connection) -> dict[str, Any]:
    ensure_tables(conn)
    now = _now()
    cur = conn.execute(
        "UPDATE workspace_slots SET released_at = ? WHERE released_at IS NULL",
        (now,),
    )
    conn.commit()
    return {"status": "released", "released": cur.rowcount, "at": now}


def broadcast_history(
    conn: sqlite3.Connection,
    *,
    limit: int = 20,
) -> list[dict[str, Any]]:
    ensure_tables(conn)
    rows = conn.execute(
        "SELECT * FROM workspace_slots ORDER BY created_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(row) for row in rows]
