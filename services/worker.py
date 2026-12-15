"""Scheduler process. Runs as the ZenolithAI account and does not touch the desktop."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.audit import touch_service  # noqa: E402
from app.cronjob import tick  # noqa: E402
from app.db import connect  # noqa: E402
from app.home import assert_background_session  # noqa: E402


def run_once(conn):
    events = tick(conn)
    touch_service(conn, "scheduler", pid=os.getpid(), state="running", detail=f"events {len(events)}")
    return events


def main() -> None:
    assert_background_session()
    while True:
        conn = connect()
        try:
            run_once(conn)
        finally:
            conn.close()
        time.sleep(2)


if __name__ == "__main__":
    main()
