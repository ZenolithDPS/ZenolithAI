"""Audit trail for launches, jobs, confirmations, and service actions."""

from __future__ import annotations

from . import db


def log_action(
    conn,
    action: str,
    target: str,
    result: str,
    *,
    detail: str = "",
    confirmed: bool = False,
) -> int:
    cur = conn.execute(
        "INSERT INTO action_log (created_at, action, target, confirmed, result, detail) "
        "VALUES (?,?,?,?,?,?)",
        (db.now(), action, target, 1 if confirmed else 0, result, detail[:2000]),
    )
    conn.commit()
    return int(cur.lastrowid)


def list_actions(conn, limit: int = 50) -> list[dict]:
    rows = [
        dict(row)
        for row in conn.execute(
            "SELECT id, created_at, action, target, confirmed, result, detail "
            "FROM action_log ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    ]
    for row in rows:
        row["confirmed"] = bool(row["confirmed"])
    return rows


def touch_service(conn, name: str, *, pid: int | None, state: str, restarts: int = 0, detail: str = "") -> None:
    conn.execute(
        "INSERT INTO service_status (name, pid, state, restarts, last_seen, detail) VALUES (?,?,?,?,?,?) "
        "ON CONFLICT(name) DO UPDATE SET pid = excluded.pid, state = excluded.state, "
        "restarts = excluded.restarts, last_seen = excluded.last_seen, detail = excluded.detail",
        (name, pid, state, restarts, db.now(), detail[:500]),
    )
    conn.commit()


def list_services(conn) -> list[dict]:
    return [
        dict(row)
        for row in conn.execute(
            "SELECT name, pid, state, restarts, last_seen, detail FROM service_status ORDER BY name"
        ).fetchall()
    ]
