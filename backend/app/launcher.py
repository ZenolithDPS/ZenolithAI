"""Launch only allowlisted programs. Sensitive launches wait for confirmation."""

from __future__ import annotations

import json
from pathlib import Path

from . import db
from .audit import log_action
from .pattern_decision import decide
from .policy import PolicyDenied, assert_executable

UI_URL = "http://127.0.0.1:5173"
_SHELL_CHARS = set("&|<>^`")


class LaunchError(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def list_allowlist(conn) -> list[dict]:
    rows = [
        dict(row)
        for row in conn.execute(
            "SELECT id, name, kind, spec, sensitive, elevated, enabled FROM launch_allowlist ORDER BY id"
        ).fetchall()
    ]
    for row in rows:
        row["sensitive"] = bool(row["sensitive"])
        row["elevated"] = bool(row["elevated"])
        row["enabled"] = bool(row["enabled"])
    return rows


def _find_open_ui(conn) -> dict | None:
    row = conn.execute(
        "SELECT id, name, kind, spec, sensitive, enabled FROM launch_allowlist "
        "WHERE kind = 'internal' AND spec = 'open_ui' AND enabled = 1"
    ).fetchone()
    return dict(row) if row else None


def request_allowlist(conn, name: str, argv: list[str]) -> dict:
    label = " ".join(name.split())
    if len(label) < 2:
        raise LaunchError("Name the program.")
    if decide(label).verdict == "destructive":
        log_action(conn, "allowlist.add", label, "denied", detail="pattern decision")
        raise LaunchError("Pattern decision refused this program name.")
    if not isinstance(argv, list) or not argv or any(not isinstance(part, str) or not part.strip() for part in argv):
        raise LaunchError("A launch command is a list of arguments, not a shell line.")
    if any(any(char in part for char in _SHELL_CHARS) for part in argv):
        log_action(conn, "allowlist.add", label, "denied", detail="shell syntax")
        raise LaunchError("Shell syntax is not allowed. Pass an executable and arguments.")
    joined = " ".join(argv)
    if decide(joined).verdict == "destructive":
        log_action(conn, "allowlist.add", label, "denied", detail="pattern decision")
        raise LaunchError("Pattern decision refused this command.")
    try:
        program = assert_executable(Path(argv[0]))
    except PolicyDenied as exc:
        log_action(conn, "allowlist.add", label, "denied", detail=exc.reason)
        raise LaunchError(exc.reason) from exc
    detail = json.dumps({"name": label, "argv": [str(program), *argv[1:]], "elevated": False})
    cur = conn.execute(
        "INSERT INTO confirmations (created_at, action, target, detail, status) VALUES (?,?,?,?,?)",
        (db.now(), "allowlist.add", label, detail, "pending"),
    )
    conn.commit()
    confirmation_id = int(cur.lastrowid)
    log_action(conn, "allowlist.add", label, "needs_confirmation", detail=detail)
    return {"status": "needs_confirmation", "confirmation_id": confirmation_id}


def _normalize_argv(conn, label: str, argv: list[str], *, action: str) -> list[str]:
    if not isinstance(argv, list) or not argv or any(not isinstance(part, str) or not part.strip() for part in argv):
        raise LaunchError("A launch command is a list of arguments, not a shell line.")
    if any(any(char in part for char in _SHELL_CHARS) for part in argv):
        log_action(conn, action, label, "denied", detail="shell syntax")
        raise LaunchError("Shell syntax is not allowed. Pass an executable and arguments.")
    joined = " ".join(argv)
    if decide(joined).verdict == "destructive":
        log_action(conn, action, label, "denied", detail="pattern decision")
        raise LaunchError("Pattern decision refused this command.")
    try:
        program = assert_executable(Path(argv[0]))
    except PolicyDenied as exc:
        log_action(conn, action, label, "denied", detail=exc.reason)
        raise LaunchError(exc.reason) from exc
    return [str(program), *argv[1:]]


def _allowlist_item(row) -> dict:
    item = dict(row)
    item["sensitive"] = bool(item["sensitive"])
    item["elevated"] = bool(item["elevated"])
    item["enabled"] = bool(item["enabled"])
    return item


def update_allowlist(conn, allowlist_id: int, *, name: str | None = None, argv: list[str] | None = None) -> dict:
    """Store a new name or command for this entry. Schedules that launch it need a new confirmation."""
    try:
        entry_id = int(allowlist_id)
    except (TypeError, ValueError) as exc:
        raise LaunchError("No allowlist entry with that id.") from exc
    row = conn.execute(
        "SELECT id, name, kind, spec, sensitive, elevated, enabled FROM launch_allowlist WHERE id = ?",
        (entry_id,),
    ).fetchone()
    if row is None:
        raise LaunchError("No allowlist entry with that id.")
    item = dict(row)
    if item["kind"] != "argv":
        raise LaunchError("This allowlist entry has no program path.")
    new_name = item["name"]
    new_spec = item["spec"]
    if name is not None:
        label = " ".join(str(name).split())
        if len(label) < 2:
            raise LaunchError("Name the program.")
        if decide(label).verdict == "destructive":
            log_action(conn, "allowlist.update", label, "denied", detail="pattern decision")
            raise LaunchError("Pattern decision refused this program name.")
        new_name = label
    if argv is not None:
        new_spec = json.dumps(_normalize_argv(conn, new_name, argv, action="allowlist.update"))
    if new_name == item["name"] and new_spec == item["spec"]:
        return _allowlist_item(item)
    conn.execute(
        "UPDATE launch_allowlist SET name = ?, spec = ? WHERE id = ?",
        (new_name, new_spec, entry_id),
    )
    conn.commit()
    log_action(conn, "allowlist.update", str(entry_id), "stored", detail=new_name)
    from .cronjob import drop_allowlist_schedule_approvals

    drop_allowlist_schedule_approvals(conn, entry_id)
    stored = conn.execute(
        "SELECT id, name, kind, spec, sensitive, elevated, enabled FROM launch_allowlist WHERE id = ?",
        (entry_id,),
    ).fetchone()
    return _allowlist_item(stored)


def _queue_desktop(conn, item: dict, source: str, confirmed: bool) -> dict:
    from .desktop import enqueue
    from .home import browser_profile

    if item["kind"] == "internal" and item["spec"] == "open_ui":
        command_id = enqueue(
            conn,
            "open_ui",
            {"url": UI_URL, "profile": str(browser_profile()), "name": item["name"], "source": source},
        )
    elif item["kind"] == "argv":
        command_id = enqueue(
            conn,
            "launch",
            {
                "allowlist_id": item["id"],
                "argv": json.loads(item["spec"]),
                "elevated": bool(item.get("elevated")),
                "confirmed": confirmed,
                "name": item["name"],
                "source": source,
            },
        )
    else:
        raise LaunchError("This allowlist entry cannot be launched.")
    log_action(conn, "launch", item["name"], "queued", detail=source, confirmed=confirmed)
    return {"status": "queued", "command_id": command_id, "detail": "Queued for the tray companion on your desktop."}


def launch_target(conn, target, *, source: str, confirmed: bool = False) -> dict:
    if target == "open_ui":
        item = _find_open_ui(conn)
    else:
        row = conn.execute(
            "SELECT id, name, kind, spec, sensitive, elevated, enabled FROM launch_allowlist WHERE id = ?",
            (int(target),),
        ).fetchone()
        item = dict(row) if row else None
    label = str(target if item is None else item["name"])
    if item is None or not item["enabled"]:
        log_action(conn, "launch", label, "denied", detail=f"{source}: not on the allowlist")
        raise LaunchError("That program is not on the allowlist.")
    sensitive = bool(item["sensitive"])
    elevated = bool(item.get("elevated"))
    if (sensitive or elevated) and not confirmed:
        cur = conn.execute(
            "INSERT INTO confirmations (created_at, action, target, detail, status) VALUES (?,?,?,?,?)",
            (
                db.now(),
                "launch",
                str(item["id"]),
                json.dumps({"source": source, "name": item["name"], "elevated": elevated}),
                "pending",
            ),
        )
        conn.commit()
        confirmation_id = int(cur.lastrowid)
        log_action(conn, "launch", item["name"], "needs_confirmation", detail=source)
        return {
            "status": "needs_confirmation",
            "confirmation_id": confirmation_id,
            "detail": "Waiting for confirmation in the tray companion.",
        }
    return _queue_desktop(conn, item, source, confirmed)


def list_confirmations(conn, status: str = "pending") -> list[dict]:
    if status:
        rows = conn.execute(
            "SELECT id, created_at, action, target, detail, status, resolved_at "
            "FROM confirmations WHERE status = ? ORDER BY id DESC",
            (status,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT id, created_at, action, target, detail, status, resolved_at "
            "FROM confirmations ORDER BY id DESC"
        ).fetchall()
    return [dict(row) for row in rows]


def _resolve(conn, confirmation_id: int, status: str) -> dict:
    row = conn.execute("SELECT * FROM confirmations WHERE id = ?", (confirmation_id,)).fetchone()
    if row is None:
        raise LaunchError("No confirmation with that id.")
    item = dict(row)
    if item["status"] != "pending":
        raise LaunchError("That confirmation is already resolved.")
    conn.execute(
        "UPDATE confirmations SET status=?, resolved_at=? WHERE id=?",
        (status, db.now(), confirmation_id),
    )
    conn.commit()
    return item


def deny_confirmation(conn, confirmation_id: int) -> dict:
    item = _resolve(conn, confirmation_id, "denied")
    log_action(conn, item["action"], item["target"], "denied", detail="confirmation denied", confirmed=False)
    return {"ok": True, "id": confirmation_id, "status": "denied"}


def _allowlist_is_sensitive(conn, allowlist_id) -> bool:
    try:
        entry_id = int(str(allowlist_id).strip())
    except (TypeError, ValueError):
        return True
    row = conn.execute(
        "SELECT sensitive, elevated FROM launch_allowlist WHERE id = ?",
        (entry_id,),
    ).fetchone()
    if row is None:
        return True
    return bool(row["sensitive"]) or bool(row["elevated"])


def _confirmation_needs_desktop_key(conn, item) -> bool:
    action = item["action"]
    if action == "allowlist.add":
        return True
    if action == "service.restart":
        return str(item["target"]) in {"backend", "frontend", "scheduler"}
    if action == "wake":
        return True
    if action == "launch":
        return _allowlist_is_sensitive(conn, item["target"])
    if action != "schedule.preapprove":
        return False
    try:
        job_id = int(str(item["target"]).strip())
    except (TypeError, ValueError):
        return True
    job = conn.execute(
        "SELECT target_type, target FROM jobs WHERE id = ?",
        (job_id,),
    ).fetchone()
    if job is None:
        return True
    if str(job["target_type"]) != "allowlist":
        return True
    return _allowlist_is_sensitive(conn, job["target"])


def _require_desktop_key(conn, item, desktop_key: str | None) -> None:
    from .desktop_key import DesktopKeyRequired, desktop_key_matches

    if desktop_key_matches(conn, desktop_key):
        return
    if item["action"] == "schedule.preapprove":
        reason = "This schedule approval needs the desktop companion key."
    elif item["action"] == "allowlist.add":
        reason = "Adding a program to the launch allowlist needs the desktop companion key."
    elif item["action"] == "service.restart":
        reason = "Restarting a service needs the desktop companion key."
    elif item["action"] == "wake":
        reason = "Sending a wake packet needs the desktop companion key."
    else:
        reason = "This launch needs the desktop companion key."
    log_action(conn, item["action"], item["target"], "refused", detail="desktop key required", confirmed=False)
    raise DesktopKeyRequired(reason)


def approve_confirmation(conn, confirmation_id: int, *, sender=None, desktop_key: str | None = None) -> dict:
    row = conn.execute("SELECT * FROM confirmations WHERE id = ?", (confirmation_id,)).fetchone()
    if row is not None and row["action"] in {"vault.apply", "vault.revert"}:
        return _approve_vault(conn, confirmation_id, desktop_key=desktop_key)
    if row is not None and row["status"] == "pending" and _confirmation_needs_desktop_key(conn, row):
        _require_desktop_key(conn, row, desktop_key)
    item = _resolve(conn, confirmation_id, "approved")
    if item["action"] == "allowlist.add":
        payload = json.loads(item["detail"])
        cur = conn.execute(
            "INSERT INTO launch_allowlist (name, kind, spec, sensitive, elevated, enabled) VALUES (?,?,?,?,?,1)",
            (payload["name"], "argv", json.dumps(payload["argv"]), 1, 1 if payload.get("elevated") else 0),
        )
        conn.commit()
        new_id = int(cur.lastrowid)
        log_action(conn, "allowlist.add", payload["name"], "approved", detail=str(new_id), confirmed=True)
        return {"ok": True, "id": confirmation_id, "allowlist_id": new_id}
    if item["action"] == "launch":
        result = launch_target(conn, int(item["target"]), source="confirmation", confirmed=True)
        return {"ok": True, "id": confirmation_id, **result}
    if item["action"] == "service.restart":
        if item["target"] not in {"backend", "frontend", "scheduler"}:
            raise LaunchError("Unknown service.")
        conn.execute(
            "INSERT INTO service_commands (created_at, command, target, status, detail) VALUES (?,?,?,?,?)",
            (db.now(), "restart", item["target"], "pending", "tray confirmation"),
        )
        conn.commit()
        log_action(conn, "service.restart", item["target"], "queued", detail="tray confirmation", confirmed=True)
        return {"ok": True, "id": confirmation_id, "status": "queued", "target": item["target"]}
    if item["action"] == "schedule.preapprove":
        from .cronjob import ScheduleError, grant_schedule_approval

        try:
            granted = grant_schedule_approval(conn, int(item["target"]))
        except ScheduleError as exc:
            raise LaunchError(str(exc)) from exc
        log_action(conn, "schedule.preapprove", item["target"], "approved", detail=granted["name"], confirmed=True)
        return {"ok": True, "id": confirmation_id, "status": "preapproved", "job_id": granted["id"]}
    if item["action"] == "wake":
        from .power import send_configured_wake

        sent = send_configured_wake(conn, sender=sender)
        log_action(conn, "wake", sent["mac"], "ran", detail="magic packet", confirmed=True)
        return {"ok": True, "id": confirmation_id, **sent}
    log_action(conn, item["action"], item["target"], "failed", detail="unknown confirmation", confirmed=True)
    raise LaunchError("This confirmation has no action.")


def _approve_vault(conn, confirmation_id: int, *, desktop_key: str | None = None) -> dict:
    """Write the protected file only when the tray presents its desktop key."""
    from .desktop_key import DesktopKeyRequired, desktop_key_matches
    from .vault import VaultDenied, _commit_desktop_vault

    row = conn.execute("SELECT * FROM confirmations WHERE id = ?", (confirmation_id,)).fetchone()
    if row is None:
        raise LaunchError("No confirmation with that id.")
    item = dict(row)
    if item["status"] != "pending":
        raise LaunchError("That confirmation is already resolved.")
    if not desktop_key_matches(conn, desktop_key):
        log_action(conn, item["action"], item["target"], "refused", detail="desktop key required", confirmed=False)
        raise DesktopKeyRequired("A protected file change needs the desktop companion key.")
    try:
        result = _commit_desktop_vault(item)
    except VaultDenied as exc:
        raise LaunchError(exc.reason) from exc
    conn.execute(
        "UPDATE confirmations SET status=?, resolved_at=? WHERE id=?",
        ("approved", db.now(), confirmation_id),
    )
    conn.commit()
    log_action(conn, item["action"], item["target"], "approved", detail="desktop confirmation", confirmed=True)
    return {
        "ok": True,
        "id": confirmation_id,
        "proposal_id": result["id"],
        "status": result["status"],
        "sha256": result["sha256"],
    }
