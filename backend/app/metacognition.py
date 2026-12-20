"""Metacognition model (ZP-21).

Rates confidence in claims, notices confusion, tracks what Zenolith doesn't
know. Not self-awareness — a confidence estimator and uncertainty tracker.

Metacognition is thinking about thinking; this implements confidence scoring
without claiming reflective awareness.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from . import db


@dataclass
class ConfidenceRating:
    id: int
    claim: str
    confidence: float
    basis: str
    rated_at: str


@dataclass
class ConfusionFlag:
    id: int
    signal: str
    context: str
    flagged_at: str
    resolved: bool
    resolved_at: str | None = None


def ensure_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS confidence_ratings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            claim TEXT NOT NULL,
            confidence REAL NOT NULL,
            basis TEXT NOT NULL DEFAULT '',
            rated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS confusion_flags (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            signal TEXT NOT NULL,
            context TEXT NOT NULL DEFAULT '',
            flagged_at TEXT NOT NULL,
            resolved INTEGER NOT NULL DEFAULT 0,
            resolved_at TEXT
        );
        CREATE TABLE IF NOT EXISTS unknown_areas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            topic TEXT NOT NULL UNIQUE,
            note TEXT NOT NULL DEFAULT '',
            first_flagged TEXT NOT NULL,
            last_flagged TEXT NOT NULL,
            flag_count INTEGER NOT NULL DEFAULT 1
        );
        """
    )
    conn.commit()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def rate_confidence(
    conn: sqlite3.Connection,
    *,
    claim: str,
    confidence: float,
    basis: str = "",
) -> dict[str, Any]:
    """Rate confidence in a claim (0–1). Not a feeling — a numerical estimate."""
    if not (0.0 <= confidence <= 1.0):
        return {"status": "denied", "reason": "Confidence must be 0–1."}
    if not claim.strip():
        return {"status": "denied", "reason": "Claim is required."}
    ensure_tables(conn)
    now = _now()
    cur = conn.execute(
        "INSERT INTO confidence_ratings (claim, confidence, basis, rated_at) VALUES (?,?,?,?)",
        (claim.strip(), confidence, basis.strip(), now),
    )
    conn.commit()
    return {
        "status": "rated",
        "rating_id": int(cur.lastrowid),
        "claim": claim.strip(),
        "confidence": confidence,
        "basis": basis.strip(),
        "rated_at": now,
    }


def list_confidence(
    conn: sqlite3.Connection,
    *,
    min_confidence: float = 0.0,
    max_confidence: float = 1.0,
    limit: int = 50,
) -> list[ConfidenceRating]:
    ensure_tables(conn)
    rows = conn.execute(
        "SELECT * FROM confidence_ratings WHERE confidence BETWEEN ? AND ? ORDER BY rated_at DESC LIMIT ?",
        (min_confidence, max_confidence, limit),
    ).fetchall()
    return [ConfidenceRating(**dict(row)) for row in rows]


def flag_confusion(
    conn: sqlite3.Connection,
    *,
    signal: str,
    context: str = "",
) -> dict[str, Any]:
    """Flag a confusion signal — something Zenolith can't resolve cleanly."""
    if not signal.strip():
        return {"status": "denied", "reason": "Signal is required."}
    ensure_tables(conn)
    now = _now()
    cur = conn.execute(
        "INSERT INTO confusion_flags (signal, context, flagged_at) VALUES (?,?,?)",
        (signal.strip(), context.strip(), now),
    )
    # Also track as an unknown area
    conn.execute(
        "INSERT INTO unknown_areas (topic, note, first_flagged, last_flagged, flag_count) "
        "VALUES (?,?,?,?,1) "
        "ON CONFLICT(topic) DO UPDATE SET last_flagged = excluded.last_flagged, flag_count = flag_count + 1",
        (signal.strip(), context.strip(), now, now),
    )
    conn.commit()
    return {
        "status": "flagged",
        "flag_id": int(cur.lastrowid),
        "signal": signal.strip(),
        "context": context.strip(),
        "flagged_at": now,
    }


def list_confusion(
    conn: sqlite3.Connection,
    *,
    resolved: bool = False,
    limit: int = 50,
) -> list[ConfusionFlag]:
    ensure_tables(conn)
    rows = conn.execute(
        "SELECT * FROM confusion_flags WHERE resolved = ? ORDER BY flagged_at DESC LIMIT ?",
        (1 if resolved else 0, limit),
    ).fetchall()
    return [ConfusionFlag(**dict(row)) for row in rows]


def resolve_confusion(
    conn: sqlite3.Connection,
    *,
    flag_id: int,
) -> dict[str, Any]:
    ensure_tables(conn)
    now = _now()
    conn.execute(
        "UPDATE confusion_flags SET resolved = 1, resolved_at = ? WHERE id = ?",
        (now, flag_id),
    )
    conn.commit()
    return {"status": "resolved", "flag_id": flag_id, "resolved_at": now}


def what_i_dont_know(
    conn: sqlite3.Connection,
    *,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """List topics where confidence is low or confusion is flagged — what
    Zenolith doesn't know. Not introspection — a read of the uncertainty store."""
    ensure_tables(conn)
    low_conf = conn.execute(
        "SELECT claim AS topic, confidence AS confidence, basis AS note, rated_at AS last_flagged FROM confidence_ratings "
        "WHERE confidence < 0.4 ORDER BY confidence ASC LIMIT ?",
        (limit,),
    ).fetchall()
    unknown = conn.execute(
        "SELECT topic, note, last_flagged, flag_count FROM unknown_areas ORDER BY flag_count DESC, last_flagged DESC LIMIT ?",
        (limit,),
    ).fetchall()
    combined: list[dict[str, Any]] = []
    for row in low_conf:
        combined.append({
            "topic": row["topic"],
            "confidence": row["confidence"],
            "note": row["note"] or "low confidence rating",
            "last_flagged": row["last_flagged"],
            "source": "confidence_rating",
        })
    for row in unknown:
        combined.append({
            "topic": row["topic"],
            "confidence": None,
            "note": row["note"] or "confusion flagged",
            "last_flagged": row["last_flagged"],
            "source": "unknown_area",
            "flag_count": row["flag_count"],
        })
    combined.sort(key=lambda x: (x["confidence"] or 1.0))
    return combined[:limit]
