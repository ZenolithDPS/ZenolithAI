"""Watch the backend, frontend, and scheduler. Restart a process that exits."""

from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Spec:
    name: str
    args: list[str]
    cwd: str


class Guard:
    def __init__(self, specs: list[Spec], on_event, popen=subprocess.Popen, health_grace: float = 8):
        self.specs = {spec.name: spec for spec in specs}
        self.on_event = on_event
        self.popen = popen
        self.health_grace = health_grace
        self.procs: dict[str, subprocess.Popen] = {}
        self.restarts = {spec.name: 0 for spec in specs}
        self.started_at = {spec.name: 0.0 for spec in specs}

    def start(self, name: str) -> None:
        spec = self.specs[name]
        proc = self.popen(spec.args, cwd=spec.cwd)
        self.procs[name] = proc
        self.started_at[name] = time.monotonic()
        self.on_event(name, "started", f"pid {proc.pid}")

    def start_all(self) -> None:
        for name in self.specs:
            self.start(name)

    def _alive(self, name: str) -> bool:
        proc = self.procs.get(name)
        return proc is not None and proc.poll() is None

    def restart(self, name: str) -> None:
        proc = self.procs.get(name)
        if proc is not None and proc.poll() is None:
            proc.kill()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
        self.restarts[name] += 1
        self.start(name)
        self.on_event(name, "restarted", f"count {self.restarts[name]}")

    def reconcile(self, health=None) -> list[str]:
        restarted = []
        now = time.monotonic()
        for name in self.specs:
            alive = self._alive(name)
            within_grace = now - self.started_at.get(name, 0) < self.health_grace
            healthy = alive if within_grace or health is None else alive and health(name)
            if healthy:
                continue
            proc = self.procs.get(name)
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
            self.restarts[name] += 1
            self.start(name)
            self.on_event(name, "restarted", f"count {self.restarts[name]}")
            restarted.append(name)
        return restarted

    def stop_all(self) -> None:
        for proc in self.procs.values():
            if proc.poll() is None:
                proc.terminate()
        for proc in self.procs.values():
            if proc.poll() is None:
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()


def apply_commands(conn, guard: Guard) -> list[str]:
    rows = conn.execute(
        "SELECT id, command, target FROM service_commands WHERE status = 'pending' ORDER BY id"
    ).fetchall()
    restarted = []
    for row in rows:
        if row["command"] == "restart" and row["target"] in guard.specs:
            guard.restart(row["target"])
            restarted.append(row["target"])
        conn.execute("UPDATE service_commands SET status = 'done' WHERE id = ?", (row["id"],))
    conn.commit()
    return restarted


def service_specs(python: str, root: Path) -> list[Spec]:
    backend = root / "backend"
    return [
        Spec(
            "backend",
            [
                python,
                "-m",
                "uvicorn",
                "app.main:app",
                "--app-dir",
                str(backend),
                "--host",
                "127.0.0.1",
                "--port",
                "8787",
            ],
            str(backend),
        ),
        Spec("frontend", [python, str(root / "services" / "frontend_server.py")], str(root)),
        Spec("scheduler", [python, str(root / "services" / "worker.py")], str(root)),
    ]
