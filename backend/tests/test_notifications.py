"""Tests for the notifications module (desktop companion Stage 3)."""

from __future__ import annotations

from app.db import connect
from app.notifications import (
    create_notification,
    list_notifications,
    mark_read,
    mark_all_read,
    dismiss_notification,
    notification_count,
    cleanup_old_notifications,
)


def _conn(tmp_path):
    return connect(tmp_path / "zenolith.db")


def test_create_and_list_notification(tmp_path):
    conn = _conn(tmp_path)
    row = create_notification(
        conn,
        title="Hello",
        body="World",
        kind="info",
        severity="low",
        dedup_key="dedup-1",
        source="system",
        data={"foo": "bar"},
    )
    assert row["title"] == "Hello"
    assert row["body"] == "World"
    assert row["kind"] == "info"
    assert row["severity"] == "low"
    assert row["read"] == 0
    assert row["dismissed"] == 0
    assert row["dedup_key"] == "dedup-1"
    assert row["source"] == "system"

    rows = list_notifications(conn)
    assert len(rows) == 1
    assert rows[0]["id"] == row["id"]
    conn.close()


def test_dedup_returns_existing_unread(tmp_path):
    conn = _conn(tmp_path)
    first = create_notification(
        conn, title="A", body="B", dedup_key="k1", source="system"
    )
    second = create_notification(
        conn, title="A2", body="B2", dedup_key="k1", source="system"
    )
    assert second["id"] == first["id"]
    assert second["title"] == "A"
    assert second["body"] == "B"
    conn.close()


def test_mark_read_and_count(tmp_path):
    conn = _conn(tmp_path)
    create_notification(conn, title="A", body="B", dedup_key="k1", source="system")
    create_notification(conn, title="C", body="D", dedup_key="k2", source="system")

    assert notification_count(conn, unread_only=True) == 2
    mark_read(conn, 1)
    assert notification_count(conn, unread_only=True) == 1
    assert notification_count(conn, unread_only=False) == 2
    conn.close()


def test_mark_all_read(tmp_path):
    conn = _conn(tmp_path)
    create_notification(conn, title="A", body="B", dedup_key="k1", source="system")
    create_notification(conn, title="C", body="D", dedup_key="k2", source="system")

    count = mark_all_read(conn)
    assert count == 2
    assert notification_count(conn, unread_only=True) == 0
    assert notification_count(conn, unread_only=False) == 2
    conn.close()


def test_dismiss(tmp_path):
    conn = _conn(tmp_path)
    create_notification(conn, title="A", body="B", dedup_key="k1", source="system")

    assert dismiss_notification(conn, 1) is True
    assert notification_count(conn, unread_only=False) == 0
    assert dismiss_notification(conn, 1) is False
    conn.close()


def test_list_unread_only(tmp_path):
    conn = _conn(tmp_path)
    create_notification(conn, title="A", body="B", dedup_key="k1", source="system")
    create_notification(conn, title="C", body="D", dedup_key="k2", source="system")
    mark_read(conn, 1)

    rows = list_notifications(conn, unread_only=True)
    assert len(rows) == 1
    assert rows[0]["id"] == 2
    conn.close()


def test_cleanup_old_notifications(tmp_path):
    conn = _conn(tmp_path)
    create_notification(conn, title="A", body="B", dedup_key="k1", source="system")
    mark_read(conn, 1)
    dismiss_notification(conn, 1)

    # With keep_days=0, dismissed old notifications should be deleted.
    deleted = cleanup_old_notifications(conn, keep_days=0)
    assert deleted == 1
    assert notification_count(conn, unread_only=False) == 0
    conn.close()


def test_api_endpoints(tmp_path):
    from app.main import create_app
    from fastapi.testclient import TestClient

    client = TestClient(create_app(tmp_path / "zenolith.db"))
    headers = {"Authorization": "Bearer test-token"}

    # Create
    r = client.post(
        "/api/notifications",
        json={"title": "T", "body": "B", "kind": "info", "severity": "low"},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    nid = r.json()["id"]

    # List
    r = client.get("/api/notifications", headers=headers)
    assert r.status_code == 200
    assert len(r.json()) == 1

    # Count
    r = client.get("/api/notifications/count", headers=headers)
    assert r.status_code == 200
    assert r.json()["count"] == 1

    # Mark read
    r = client.post(
        "/api/notifications/mark-read",
        json={"notification_id": nid},
        headers=headers,
    )
    assert r.status_code == 200
    assert r.json()["ok"] is True

    # Dismiss
    r = client.post(
        "/api/notifications/dismiss",
        json={"notification_id": nid},
        headers=headers,
    )
    assert r.status_code == 200
    assert r.json()["ok"] is True

    r = client.get("/api/notifications/count", headers=headers)
    assert r.json()["count"] == 0
