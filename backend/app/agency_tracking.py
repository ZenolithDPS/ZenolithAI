"""Agency tracking model (ZP-21).

Attributes changes in the world to Zenolith-caused vs. external causes.
Not ownership — an action log with attribution tags.

Agency is the sense of causing things; this implements attribution tracking
without claiming a sense of self or ownership.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from . import db


@dataclass
class ActionRecord:
    id: int
    action: str
    cause: str  # zenolith, external, unknown
    effect: str
    confidence: float
    recorded_at: str
    attributed_to: str  # zenolith, external, shared


def ensure_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS agency_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            action TEXT NOT NULL,
            cause TEXT NOT NULL,
            effect TEXT NOT NULL DEFAULT '',
            confidence REAL NOT NULL DEFAULT 0.5,
            recorded_at TEXT NOT NULL,
            attributed_to TEXT NOT NULL DEFAULT 'unknown'
        );
        """
    )
    conn.commit()


VALID_CAUSES = {"zenolith", "external", "unknown"}
VALID_ATTRIBUTION = {"zenolith", "external", "shared", "unknown"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def log_action(
    conn: sqlite3.Connection,
    *,
    action: str,
    cause: str = "unknown",
    effect: str = "",
    confidence: float = 0.5,
    attributed_to: str = "unknown",
) -> dict[str, Any]:
    """Log an action with attribution. Not autonomous — must be called explicitly."""
    if cause not in VALID_CAUSES:
        return {"status": "denied", "reason": f"cause must be one of {sorted(VALID_CAUSES)}."}
    if attributed_to not in VALID_ATTRIBUTION:
        return {"status": "denied", "reason": f"attributed_to must be one of {sorted(VALID_ATTRIBUTION)}."}
    if not (0.0 <= confidence <= 1.0):
        return {"status": "denied", "reason": "Confidence must be 0–1."}
    if not action.strip():
        return {"status": "denied", "reason": "Action is required."}
    ensure_tables(conn)
    now = _now()
    cur = conn.execute(
        "INSERT INTO agency_log (action, cause, effect, confidence, recorded_at, attributed_to) "
        "VALUES (?,?,?,?,?,?)",
        (action.strip(), cause, effect.strip(), confidence, now, attributed_to),
    )
    conn.commit()
    return {
        "status": "logged",
        "record_id": int(cur.lastrowid),
        "action": action.strip(),
        "cause": cause,
        "attributed_to": attributed_to,
        "recorded_at": now,
    }


def my_actions(
    conn: sqlite3.Connection,
    *,
    limit: int = 50,
) -> list[ActionRecord]:
    """List actions attributed to Zenolith. Not a sense of ownership — a filter."""
    ensure_tables(conn)
    rows = conn.execute(
        "SELECT * FROM agency_log WHERE attributed_to = 'zenolith' ORDER BY recorded_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [ActionRecord(**dict(row)) for row in rows]


def attribute_change(
    conn: sqlite3.Connection,
    *,
    change_id: int,
    attribution: str,
) -> dict[str, Any]:
    """Re-attribute a logged change. Needs explicit input — not automatic."""
    if attribution not in VALID_ATTRIBUTION:
        return {"status": "denied", "reason": f"attribution must be one of {sorted(VALID_ATTRIBITION)}."}
    ensure_tables(conn)
    conn.execute(
        "UPDATE agency_log SET attributed_to = ? WHERE id = ?",
        (attribution, change_id),
    )
    conn.commit()
    return {"status": "attributed", "change_id": change_id, "attribution": attribution}


def log_summary(
    conn: sqlite3.Connection,
) -> dict[str, Any]:
    ensure_tables(conn)
    by_cause = dict(
        conn.execute(
            "SELECT cause, COUNT(*) AS c FROM agency_log GROUP BY cause"
        ).fetchall()
    )
    by_attr = dict(
        conn.execute(
            "SELECT attributed_to, COUNT(*) AS c FROM agency_log GROUP BY attributed_to"
        ).fetchall()
    )
    total = conn.execute("SELECT COUNT(*) AS c FROM agency_log").fetchone()["c"]
    return {
        "total_actions": total,
        "by_cause": {k: int(v) for k, v in by_cause.items()},
        "by_attribution": {k: int(v) for k, v in by_attr.items()},
        "zenolith_attributed": int(by_attr.get("zenolith", 0)),
    }
