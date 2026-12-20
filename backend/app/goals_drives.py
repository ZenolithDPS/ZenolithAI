"""Goals and drives (ZP-21).

Long-term goals plus short-term "urges" (learn something, check on you, tidy
files). Stored in SQLite. Writes are proposal-only — nothing is adopted
silently. When idle, Zenolith can list candidate urges but acting on them
requires an explicit proposal.

Not intrinsic motivation — a prioritized task list with origins.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from . import db

GOAL_ORIGIN_EXTRINSIC = "extrinsic"  # given by Daelia
GOAL_ORIGIN_INTERNAL = "internal_proposal"  # generated; stays proposal at gates


@dataclass
class Goal:
    id: int
    title: str
    description: str
    origin: str
    status: str
    created_at: str
    target_date: str | None
    done_at: str | None = None


@dataclass
class Urge:
    id: int
    title: str
    description: str
    kind: str
    priority: int
    status: str
    created_at: str
    acted_on: int = 0
    acted_at: str | None = None


def ensure_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS goals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            origin TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            target_date TEXT,
            done_at TEXT
        );
        CREATE TABLE IF NOT EXISTS urges (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'other',
            priority INTEGER NOT NULL DEFAULT 5,
            status TEXT NOT NULL DEFAULT 'pending',
            acted_on INTEGER NOT NULL DEFAULT 0,
            acted_at TEXT
        );
        """
    )
    conn.commit()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def list_goals(conn: sqlite3.Connection, *, status: str | None = None) -> list[Goal]:
    ensure_tables(conn)
    if status:
        rows = conn.execute(
            "SELECT * FROM goals WHERE status = ? ORDER BY created_at DESC",
            (status,),
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM goals ORDER BY created_at DESC").fetchall()
    return [Goal(**dict(row)) for row in rows]


def list_urges(conn: sqlite3.Connection, *, status: str = "pending") -> list[Urge]:
    ensure_tables(conn)
    rows = conn.execute(
        "SELECT * FROM urges WHERE status = ? ORDER BY priority DESC, created_at ASC",
        (status,),
    ).fetchall()
    return [Urge(**dict(row)) for row in rows]


def propose_goal(
    conn: sqlite3.Connection,
    *,
    title: str,
    description: str,
    origin: str = GOAL_ORIGIN_INTERNAL,
    target_date: str | None = None,
    approver: str = "",
) -> dict[str, Any]:
    """Propose a new goal. Not adopted until approved."""
    ensure_tables(conn)
    if origin not in (GOAL_ORIGIN_EXTRINSIC, GOAL_ORIGIN_INTERNAL):
        return {"status": "denied", "reason": "Origin must be extrinsic or internal_proposal."}
    if not title.strip():
        return {"status": "denied", "reason": "Goal needs a title."}
    now = _now()
    conn.execute(
        "INSERT INTO goals (created_at, title, description, origin, status, target_date) "
        "VALUES (?,?,?,?,?,?)",
        (now, title.strip(), description.strip(), origin, "proposed", target_date),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM goals WHERE id = ?", (conn.execute("SELECT last_insert_rowid()").fetchone()[0],)).fetchone()
    return {"status": "proposed", "goal": Goal(**dict(row))}


def approve_goal(
    conn: sqlite3.Connection,
    *,
    goal_id: int,
    approver: str = "",
) -> dict[str, Any]:
    """Approve a proposed goal. Needs explicit approver."""
    if not approver:
        return {"status": "denied", "reason": "Goal approval needs an explicit approver."}
    ensure_tables(conn)
    row = conn.execute("SELECT * FROM goals WHERE id = ?", (goal_id,)).fetchone()
    if row is None:
        return {"status": "not_found", "reason": "No goal with that id."}
    conn.execute(
        "UPDATE goals SET status = 'active' WHERE id = ?",
        (goal_id,),
    )
    conn.commit()
    return {"status": "approved", "goal_id": goal_id}


def reject_goal(
    conn: sqlite3.Connection,
    *,
    goal_id: int,
) -> dict[str, Any]:
    ensure_tables(conn)
    conn.execute("UPDATE goals SET status = 'rejected' WHERE id = ?", (goal_id,))
    conn.commit()
    return {"status": "rejected", "goal_id": goal_id}


def propose_urge(
    conn: sqlite3.Connection,
    *,
    title: str,
    description: str,
    kind: str = "other",
    priority: int = 5,
    approver: str = "",
) -> dict[str, Any]:
    """Propose a new urge. Stays pending until explicitly adopted."""
    ensure_tables(conn)
    valid_kinds = {"learn", "check", "tidy", "reflect", "other"}
    if kind not in valid_kinds:
        return {"status": "denied", "reason": f"Kind must be one of {sorted(valid_kinds)}."}
    if not (1 <= priority <= 10):
        return {"status": "denied", "reason": "Priority must be 1–10."}
    if not title.strip():
        return {"status": "denied", "reason": "Urge needs a title."}
    now = _now()
    conn.execute(
        "INSERT INTO urges (created_at, title, description, kind, priority, status) "
        "VALUES (?,?,?,?,?,?)",
        (now, title.strip(), description.strip(), kind, priority, "pending"),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM urges WHERE id = ?", (conn.execute("SELECT last_insert_rowid()").fetchone()[0],)).fetchone()
    return {"status": "proposed", "urge": Urge(**dict(row))}


def adopt_urge(
    conn: sqlite3.Connection,
    *,
    urge_id: int,
    approver: str = "",
) -> dict[str, Any]:
    """Adopt a pending urge. Needs explicit approver — urges are not autonomous."""
    if not approver:
        return {"status": "denied", "reason": "Urge adoption needs explicit approval."}
    ensure_tables(conn)
    row = conn.execute("SELECT * FROM urges WHERE id = ?", (urge_id,)).fetchone()
    if row is None:
        return {"status": "not_found", "reason": "No urge with that id."}
    conn.execute(
        "UPDATE urges SET status = 'adopted', acted_at = ? WHERE id = ?",
        (_now(), urge_id),
    )
    conn.commit()
    return {"status": "adopted", "urge_id": urge_id}


def mark_urge_done(
    conn: sqlite3.Connection,
    *,
    urge_id: int,
) -> dict[str, Any]:
    ensure_tables(conn)
    conn.execute(
        "UPDATE urges SET status = 'done', acted_at = ? WHERE id = ?",
        (_now(), urge_id),
    )
    conn.commit()
    return {"status": "done", "urge_id": urge_id}


def pick_urge(
    conn: sqlite3.Connection,
    *,
    context: str = "",
) -> Urge | None:
    """Pick a candidate urge for the given context. Returns the top candidate
    but does NOT adopt it — adoption is a separate explicit step."""
    urges = list_urges(conn, status="pending")
    if not urges:
        return None
    # Simple heuristic: prefer high-priority urges matching context keywords
    context_lower = (context or "").lower()
    scored = []
    for u in urges:
        score = u.priority
        if context_lower and (
            context_lower in u.title.lower() or context_lower in u.description.lower()
        ):
            score += 5
        if u.kind == "learn" and "learn" in context_lower:
            score += 3
        scored.append((score, u))
    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[0][1] if scored else None
