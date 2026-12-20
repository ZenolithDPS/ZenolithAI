"""Notification store for ZenolithAI desktop companion.

Additive to existing SQLite memory (data/zenolith.db). No duplicate memory
system — notifications live alongside decisions, messages, and reminders.

All writes are approval-neutral: creating a notification never modifies
identity, core memory, training data, or model weights.
"""

from __future__ import annotations

from typing import Any

from . import db


def _now() -> str:
    return db.now()


def create_notification(
    conn,
    *,
    title: str,
    body: str,
    kind: str = "info",
    severity: str = "low",
    dedup_key: str | None = None,
    source: str = "system",
    data: dict | None = None,
) -> dict[str, Any]:
    """Insert a notification. Returns the inserted row.

    If dedup_key is provided and an unread notification with that key already
    exists, the existing row is returned unchanged (deduplication).
    """
    data_json = db.json_dumps(data or {})
    created = _now()

    if dedup_key:
        existing = conn.execute(
            "SELECT * FROM notifications WHERE dedup_key = ? AND read = 0 AND dismissed = 0 ORDER BY created_at DESC LIMIT 1",
            (dedup_key,),
        ).fetchone()
        if existing:
            return dict(existing)

    cur = conn.execute(
        """
        INSERT INTO notifications (created_at, title, body, kind, severity, read, dismissed, dedup_key, source, data_json)
        VALUES (?, ?, ?, ?, ?, 0, 0, ?, ?, ?)
        """,
        (created, title, body, kind, severity, dedup_key, source, data_json),
    )
    conn.commit()
    row = conn.execute(
        "SELECT * FROM notifications WHERE id = ?", (cur.lastrowid,)
    ).fetchone()
    return dict(row)


def list_notifications(
    conn,
    *,
    unread_only: bool = False,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """List notifications, newest first."""
    query = "SELECT * FROM notifications"
    params: list[Any] = []
    if unread_only:
        query += " WHERE read = 0 AND dismissed = 0"
    query += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)
    rows = conn.execute(query, params).fetchall()
    return [dict(r) for r in rows]


def mark_read(conn, notification_id: int) -> bool:
    """Mark a notification as read. Returns True if a row was updated."""
    cur = conn.execute(
        "UPDATE notifications SET read = 1 WHERE id = ? AND read = 0",
        (notification_id,),
    )
    conn.commit()
    return cur.rowcount > 0


def mark_all_read(conn) -> int:
    """Mark all notifications as read. Returns count of rows updated."""
    cur = conn.execute(
        "UPDATE notifications SET read = 1 WHERE read = 0 AND dismissed = 0"
    )
    conn.commit()
    return cur.rowcount or 0


def dismiss_notification(conn, notification_id: int) -> bool:
    """Dismiss a notification. Returns True if a row was updated."""
    cur = conn.execute(
        "UPDATE notifications SET dismissed = 1 WHERE id = ? AND dismissed = 0",
        (notification_id,),
    )
    conn.commit()
    return cur.rowcount > 0


def notification_count(conn, *, unread_only: bool = True) -> int:
    """Return the count of notifications (unread by default)."""
    if unread_only:
        row = conn.execute(
            "SELECT COUNT(*) AS c FROM notifications WHERE read = 0 AND dismissed = 0"
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT COUNT(*) AS c FROM notifications WHERE dismissed = 0"
        ).fetchone()
    return int(row["c"] or 0)


def cleanup_old_notifications(conn, *, keep_days: int = 30) -> int:
    """Remove dismissed notifications older than keep_days. Returns count deleted."""
    from datetime import datetime, timedelta, timezone

    cutoff = (datetime.now(timezone.utc) - timedelta(days=keep_days)).isoformat(
        timespec="seconds"
    )
    cur = conn.execute(
        "DELETE FROM notifications WHERE dismissed = 1 AND created_at < ?",
        (cutoff,),
    )
    conn.commit()
    return cur.rowcount or 0
