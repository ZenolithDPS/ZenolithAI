"""One pass of the tray companion: confirm, then perform desktop work."""

from __future__ import annotations

from .desktop import execute_command, pending_commands
from .desktop_key import DesktopKeyRequired
from .launcher import approve_confirmation, deny_confirmation, list_confirmations


def process_once(conn, dialog, *, desktop_key: str | None = None, **handlers) -> list[dict]:
    from .runtime import desktop_hold

    done = []
    hold = desktop_hold(conn)
    paused = bool(hold)
    if not paused:
        for item in list_confirmations(conn, "pending"):
            if dialog(item):
                try:
                    approve_confirmation(conn, int(item["id"]), desktop_key=desktop_key)
                except DesktopKeyRequired:
                    continue
                done.append({"confirmation": item["id"], "result": "approved"})
            else:
                deny_confirmation(conn, int(item["id"]))
                done.append({"confirmation": item["id"], "result": "denied"})
    held = False
    for command in pending_commands(conn):
        payload = command.get("payload") if isinstance(command.get("payload"), dict) else {}
        if paused and not payload.get("urgent"):
            held = True
            continue
        done.append(execute_command(conn, command, **handlers))
    if held:
        done.append({"status": "paused", "detail": hold})
    return done
