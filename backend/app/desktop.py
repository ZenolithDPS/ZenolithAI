"""Commands the service account asks the logged-in tray companion to perform."""

from __future__ import annotations

import json

from . import db
from .audit import log_action


def enqueue(conn, kind: str, payload: dict) -> int:
    cur = conn.execute(
        "INSERT INTO desktop_commands (created_at, kind, payload, status, result) VALUES (?,?,?,?,?)",
        (db.now(), kind, json.dumps(payload), "pending", ""),
    )
    conn.commit()
    log_action(conn, f"desktop.{kind}", str(payload.get("name") or kind), "queued")
    return int(cur.lastrowid)


def pending_commands(conn) -> list[dict]:
    rows = [
        dict(row)
        for row in conn.execute(
            "SELECT id, created_at, kind, payload, status, result FROM desktop_commands "
            "WHERE status = 'pending' ORDER BY id"
        ).fetchall()
    ]
    for row in rows:
        row["payload"] = json.loads(row["payload"])
    return rows


def command_record(conn, command_id: int) -> dict | None:
    row = conn.execute(
        "SELECT id, kind, status, result FROM desktop_commands WHERE id = ?",
        (command_id,),
    ).fetchone()
    if row is None:
        return None
    return dict(row)


def finish_command(conn, command_id: int, status: str, result: str) -> None:
    conn.execute(
        "UPDATE desktop_commands SET status = ?, result = ? WHERE id = ?",
        (status, result[:2000], command_id),
    )
    conn.commit()
    log_action(conn, "desktop.finish", str(command_id), status, detail=result[:500])


def perform(kind: str, payload: dict, allowlist: list[dict], *, spawn, open_browser, speak, notify, listen=None) -> str:
    if kind == "open_ui":
        open_browser(payload["url"], payload["profile"])
        return payload["profile"]
    if kind == "notify":
        notify(payload.get("title") or "Zenolith", payload.get("body") or "")
        return payload.get("body") or ""
    if kind == "speak":
        speak(payload.get("text") or "")
        return "spoke"
    if kind == "listen":
        if listen is None:
            raise RuntimeError("This desktop session cannot use the microphone.")
        return listen() or ""
    if kind != "launch":
        raise RuntimeError("Unknown desktop command.")
    match = next((item for item in allowlist if int(item["id"]) == int(payload["allowlist_id"])), None)
    if match is None or not match["enabled"]:
        raise RuntimeError("Refusing a launch that is not on the allowlist.")
    allowed = json.loads(match["spec"]) if isinstance(match["spec"], str) else list(match["spec"])
    if list(payload.get("argv") or []) != allowed:
        raise RuntimeError("Refusing a launch whose arguments do not match the allowlist.")
    elevated = bool(match.get("elevated"))
    if elevated and not payload.get("confirmed"):
        raise RuntimeError("Elevated launches require confirmation.")
    if elevated != bool(payload.get("elevated")):
        raise RuntimeError("Refusing an elevation flag that does not match the allowlist.")
    spawn(allowed, elevated=elevated)
    return "elevated" if elevated else "launched"


def execute_command(conn, command: dict, *, spawn, open_browser, speak, notify, listen=None) -> dict:
    payload = command["payload"] if isinstance(command["payload"], dict) else json.loads(command["payload"])
    kind = command["kind"]
    try:
        from .launcher import list_allowlist

        detail = perform(
            kind,
            payload,
            list_allowlist(conn),
            spawn=spawn,
            open_browser=open_browser,
            speak=speak,
            notify=notify,
            listen=listen,
        )
    except Exception as exc:
        finish_command(conn, int(command["id"]), "failed", str(exc))
        return {"id": command["id"], "status": "failed", "detail": str(exc)}
    finish_command(conn, int(command["id"]), "done", detail)
    return {"id": command["id"], "status": "done", "detail": detail}
