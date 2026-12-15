"""Starts and restarts the backend, frontend, and scheduler as the ZenolithAI account."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.audit import log_action, touch_service  # noqa: E402
from app.db import connect  # noqa: E402
from app.guard import Guard, apply_commands, service_specs  # noqa: E402
from app.home import assert_background_session, log_dir  # noqa: E402


def main() -> None:
    assert_background_session()
    python = sys.executable
    guard = Guard(service_specs(python, ROOT), lambda name, event, detail: _record(name, event, detail))
    guard.start_all()
    try:
        while True:
            restarted = guard.reconcile()
            conn = connect()
            try:
                apply_commands(conn, guard)
                for name, proc in guard.procs.items():
                    state = "running" if proc.poll() is None else "stopped"
                    touch_service(
                        conn,
                        name,
                        pid=proc.pid,
                        state=state,
                        restarts=guard.restarts[name],
                        detail=",".join(restarted),
                    )
            finally:
                conn.close()
            time.sleep(2)
    finally:
        guard.stop_all()


def _record(name: str, event: str, detail: str) -> None:
    logs = log_dir()
    logs.mkdir(parents=True, exist_ok=True)
    with (logs / "supervisor.log").open("a", encoding="utf-8") as handle:
        handle.write(f"{name} {event} {detail}\n")
    try:
        conn = connect()
        log_action(conn, f"service.{event}", name, "logged", detail=detail)
        conn.close()
    except Exception:
        return


if __name__ == "__main__":
    main()
