"""Reflection loop (ZP-21).

Nightly review of the day's logs — messages, decisions, actions — and proposals
of lessons to keep. Not introspection: log analysis. Writes are proposal-only
through vault; nothing is stored silently.

Not a nightly consciousness ritual — a structured log review.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

from . import db
from .vault import propose, VaultDenied


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _cutoff(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()


def ensure_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS reflection_cycles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            period_start TEXT NOT NULL,
            period_end TEXT NOT NULL,
            events_reviewed INTEGER NOT NULL DEFAULT 0,
            lessons_proposed INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'completed'
        );
        CREATE TABLE IF NOT EXISTS reflection_lessons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            cycle_id INTEGER NOT NULL,
            lesson TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'general',
            status TEXT NOT NULL DEFAULT 'pending',
            applied_at TEXT
        );
        """
    )
    conn.commit()


def run_reflection(
    conn: sqlite3.Connection,
    *,
    period_days: int = 1,
    approver: str = "",
) -> dict[str, Any]:
    """Review the last `period_days` of logs and propose lessons.
    Returns the analysis + pending lesson proposals (not applied)."""
    ensure_tables(conn)
    end = _now()
    start = _cutoff(period_days)

    # Gather recent messages and decisions
    messages = db.recent_messages(conn, limit=200)
    recent = [m for m in messages if m.get("created_at", "") >= start]

    decisions = conn.execute(
        "SELECT * FROM decisions WHERE created_at >= ? ORDER BY created_at DESC",
        (start,),
    ).fetchall()

    # Simple pattern analysis: what topics came up, what was refused, what was learned
    topics: dict[str, int] = {}
    refusals = 0
    learns = 0
    for m in recent:
        content = (m.get("content") or "").lower()
        for word in ("error", "fail", "refus", "denied", "blocked"):
            if word in content:
                refusals += 1
                break
    for d in decisions:
        if str(d["verdict"]) == "destructive":
            refusals += 1
        if int(d["learn"]):
            learns += 1

    # Extract candidate lessons from recent chat + decisions
    candidate_lessons = _extract_lessons(recent, decisions)

    cycle_id = conn.execute(
        "INSERT INTO reflection_cycles (created_at, period_start, period_end, events_reviewed, lessons_proposed, status) "
        "VALUES (?,?,?,?,?,?)",
        (end, start, end, len(recent), len(candidate_lessons), "completed"),
    ).lastrowid
    conn.commit()

    # Propose lessons through vault (propose-only, needs approval)
    proposals = []
    for lesson in candidate_lessons:
        try:
            proposal = propose(
                conn,
                f"reflection/lesson/{cycle_id}_{len(proposals)}",
                lesson["text"],
                lesson["reason"],
                "reflection_lesson",
            )
            proposals.append({"status": "proposed", "proposal_id": proposal.get("id"), "lesson": lesson})
        except VaultDenied as exc:
            proposals.append({"status": "denied", "reason": exc.reason, "lesson": lesson})

    conn.execute(
        "UPDATE reflection_cycles SET lessons_proposed = ? WHERE id = ?",
        (len(proposals), cycle_id),
    )
    conn.commit()

    return {
        "cycle_id": int(cycle_id),
        "period_start": start,
        "period_end": end,
        "events_reviewed": len(recent),
        "refusals": refusals,
        "learns": learns,
        "topics": dict(sorted(topics.items(), key=lambda x: -x[1])[:10]),
        "lessons_proposed": proposals,
        "note": "Reflection is log analysis. Lesson proposals need explicit approval — nothing stored silently.",
    }


def _extract_lessons(
    messages: list[dict],
    decisions: list[sqlite3.Row],
) -> list[dict[str, str]]:
    """Extract candidate lessons from recent messages and decisions."""
    lessons: list[dict[str, str]] = []
    seen: set[str] = set()

    for m in messages:
        content = m.get("content") or ""
        role = m.get("role", "")
        if role == "user":
            # Look for explicit correction/preference signals
            for signal in ("i prefer", "don't", "remember", "note that"):
                if signal in content.lower():
                    key = f"pref:{content[:80].lower()}"
                    if key not in seen:
                        seen.add(key)
                        lessons.append({
                            "text": f"User signaled a preference: {content[:200]}",
                            "category": "user_preference",
                            "reason": "User expressed a preference worth keeping as a proposal.",
                        })

    for d in decisions:
        if str(d["verdict"]) == "destructive":
            excerpt = str(d["excerpt"])[:120]
            key = f"refuse:{excerpt.lower()}"
            if key not in seen:
                seen.add(key)
                lessons.append({
                    "text": f"A request was refused: {excerpt}. Pattern: {', '.join(str(d['patterns']).split(',')[:3])}.",
                    "category": "refusal_pattern",
                    "reason": "Recurring refusal patterns may warrant a standing boundary note.",
                })

    return lessons[:10]


def list_reflection_cycles(
    conn: sqlite3.Connection,
    *,
    limit: int = 10,
) -> list[dict[str, Any]]:
    ensure_tables(conn)
    rows = conn.execute(
        "SELECT * FROM reflection_cycles ORDER BY created_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(row) for row in rows]


def list_lessons(
    conn: sqlite3.Connection,
    *,
    status: str = "pending",
) -> list[dict[str, Any]]:
    ensure_tables(conn)
    rows = conn.execute(
        "SELECT * FROM reflection_lessons WHERE status = ? ORDER BY created_at DESC",
        (status,),
    ).fetchall()
    return [dict(row) for row in rows]
