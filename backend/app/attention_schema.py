"""Attention schema model (ZP-21).

A simple model of what Zenolith's attention is focused on right now —
"I'm focused on Dae's voice right now." Not awareness — a focus tracker.
Stores the current focus target, reason, and history.

Attention schema theory says awareness is a model of attention; this implements
the model without claiming awareness itself.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from . import db


@dataclass
class FocusRecord:
    id: int
    target: str
    reason: str
    focus_at: str
    released_at: str | None


def ensure_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS attention_schema (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            target TEXT NOT NULL,
            reason TEXT NOT NULL,
            focus_at TEXT NOT NULL,
            released_at TEXT
        );
        """
    )
    conn.commit()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def set_focus(
    conn: sqlite3.Connection,
    *,
    target: str,
    reason: str,
) -> dict[str, Any]:
    """Set the current focus target. Releases the previous focus."""
    if not target.strip() or not reason.strip():
        return {"status": "denied", "reason": "Focus needs a target and a reason."}
    ensure_tables(conn)
    now = _now()
    conn.execute(
        "UPDATE attention_schema SET released_at = ? WHERE released_at IS NULL",
        (now,),
    )
    cur = conn.execute(
        "INSERT INTO attention_schema (target, reason, focus_at) VALUES (?,?,?)",
        (target.strip(), reason.strip(), now),
    )
    conn.commit()
    return {
        "status": "focused",
        "record_id": int(cur.lastrowid),
        "target": target.strip(),
        "reason": reason.strip(),
        "focus_at": now,
    }


def get_focus(conn: sqlite3.Connection) -> dict[str, Any] | None:
    """Return the current focus, or None."""
    ensure_tables(conn)
    row = conn.execute(
        "SELECT * FROM attention_schema WHERE released_at IS NULL ORDER BY focus_at DESC LIMIT 1"
    ).fetchone()
    if row is None:
        return None
    return {
        "record_id": row["id"],
        "target": row["target"],
        "reason": row["reason"],
        "focus_at": row["focus_at"],
    }


def release_focus(conn: sqlite3.Connection) -> dict[str, Any]:
    ensure_tables(conn)
    now = _now()
    cur = conn.execute(
        "UPDATE attention_schema SET released_at = ? WHERE released_at IS NULL",
        (now,),
    )
    conn.commit()
    return {"status": "released", "released": cur.rowcount, "at": now}


def focus_history(
    conn: sqlite3.Connection,
    *,
    limit: int = 20,
) -> list[FocusRecord]:
    ensure_tables(conn)
    rows = conn.execute(
        "SELECT * FROM attention_schema ORDER BY focus_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [FocusRecord(**dict(row)) for row in rows]
