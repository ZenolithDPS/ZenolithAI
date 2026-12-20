"""Predictive processing model (ZP-21).

A statistical model that predicts what happens next (next user turn, likely
topics) and treats surprise (prediction error) as a signal to pay attention.
Not actual prediction — a pattern-matching estimator over local history.

Predictive processing says the brain predicts and corrects via surprise; this
implements the mechanism without claiming a predictive mind.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from . import db


@dataclass
class Prediction:
    id: int
    context: str
    predicted_next: str
    confidence: float
    made_at: str
    fulfilled: int = 0
    fulfilled_at: str | None = None


@dataclass
class SurpriseSignal:
    id: int
    expected: str
    actual: str
    surprise_score: float
    noted_at: str


def ensure_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS predictions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            context TEXT NOT NULL,
            predicted_next TEXT NOT NULL,
            confidence REAL NOT NULL,
            made_at TEXT NOT NULL,
            fulfilled INTEGER NOT NULL DEFAULT 0,
            fulfilled_at TEXT
        );
        CREATE TABLE IF NOT EXISTS surprise_signals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            expected TEXT NOT NULL,
            actual TEXT NOT NULL,
            surprise_score REAL NOT NULL,
            noted_at TEXT NOT NULL
        );
        """
    )
    conn.commit()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _simple_tokens(text: str) -> list[str]:
    return [t for t in re.split(r"\s+", (text or "").lower()) if t]


def predict_next(
    conn: sqlite3.Connection,
    *,
    context: str,
) -> dict[str, Any]:
    """Predict the likely next user turn based on recent message patterns.
    Not actual foresight — a n-gram style frequency estimator."""
    if not context.strip():
        return {"status": "denied", "reason": "Context is required."}
    ensure_tables(conn)
    messages = db.recent_messages(conn, limit=100)
    if not messages:
        return {
            "status": "insufficient_data",
            "context": context.strip(),
            "predicted_next": "",
            "confidence": 0.0,
        }
    # Build a simple bigram model over recent user messages
    user_msgs = [m for m in messages if m.get("role") == "user"]
    if len(user_msgs) < 2:
        return {
            "status": "insufficient_data",
            "context": context.strip(),
            "predicted_next": "",
            "confidence": 0.0,
        }
    context_tokens = _simple_tokens(context)
    if not context_tokens:
        return {
            "status": "denied",
            "reason": "Context must contain words.",
        }
    last_token = context_tokens[-1]
    # Find what typically follows this token in user messages
    follows: dict[str, int] = {}
    for m in user_msgs:
        toks = _simple_tokens(m.get("content", ""))
        for i, t in enumerate(toks[:-1]):
            if t == last_token:
                nxt = toks[i + 1]
                follows[nxt] = follows.get(nxt, 0) + 1
    if not follows:
        return {
            "status": "no_pattern",
            "context": context.strip(),
            "predicted_next": "",
            "confidence": 0.0,
        }
    total = sum(follows.values())
    best = max(follows.items(), key=lambda x: x[1])
    predicted = best[0]
    confidence = best[1] / total
    now = _now()
    conn.execute(
        "INSERT INTO predictions (context, predicted_next, confidence, made_at) VALUES (?,?,?,?)",
        (context.strip(), predicted, confidence, now),
    )
    conn.commit()
    return {
        "status": "predicted",
        "context": context.strip(),
        "predicted_next": predicted,
        "confidence": round(confidence, 3),
        "made_at": now,
        "note": "Statistical pattern match over local history — not foresight.",
    }


def record_surprise(
    conn: sqlite3.Connection,
    *,
    expected: str,
    actual: str,
) -> dict[str, Any]:
    """Record a surprise (prediction error) — what happened vs. what was expected.
    High surprise = pay attention signal."""
    ensure_tables(conn)
    now = _now()
    # Simple surprise score: Jaccard distance between expected and actual token sets
    exp_toks = set(_simple_tokens(expected))
    act_toks = set(_simple_tokens(actual))
    if not exp_toks and not act_toks:
        score = 0.0
    elif not exp_toks or not act_toks:
        score = 1.0
    else:
        overlap = len(exp_toks & act_toks)
        union = len(exp_toks | act_toks)
        score = 1.0 - (overlap / union if union else 0.0)
    conn.execute(
        "INSERT INTO surprise_signals (expected, actual, surprise_score, noted_at) VALUES (?,?,?,?)",
        (expected.strip(), actual.strip(), round(score, 3), now),
    )
    conn.commit()
    return {
        "status": "recorded",
        "expected": expected.strip(),
        "actual": actual.strip(),
        "surprise_score": round(score, 3),
        "noted_at": now,
        "note": "High surprise = pay attention signal.",
    }


def list_surprises(
    conn: sqlite3.Connection,
    *,
    min_score: float = 0.5,
    limit: int = 20,
) -> list[SurpriseSignal]:
    ensure_tables(conn)
    rows = conn.execute(
        "SELECT * FROM surprise_signals WHERE surprise_score >= ? ORDER BY surprise_score DESC, noted_at DESC LIMIT ?",
        (min_score, limit),
    ).fetchall()
    return [SurpriseSignal(**dict(row)) for row in rows]
