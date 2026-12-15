"""ZP-20 auto-cron: propose-only API, dry-run, silence≠approval, no Windows apply."""

from __future__ import annotations

import hashlib
import subprocess

from app.auto_cron import apply_windows, dry_run_register, propose, reject_proposal
from app.db import connect
from app.desktop_key import register_desktop_key_hash


def _propose_body(**extra):
    body = {
        "operation": "create",
        "owner": "daelia",
        "purpose": "Nightly reminder digest for quiet morning review",
        "name": "Morning reminder digest",
        "cron": "15 7 * * *",
        "timezone": "America/New_York",
        "stop_condition": "disable after 30 days or explicit reject",
        "logs_path": r"C:\ProgramData\ZenolithAI\logs\auto-cron\Morning-reminder-digest.log",
        "rollback_plan": "Reject proposal; never Register-ScheduledTask without Windows apply approve",
        "target_type": "internal",
        "target": "reminder_digest",
    }
    body.update(extra)
    return body


def _zenolith_tasks() -> list[str]:
    script = (
        "Get-ScheduledTask -ErrorAction SilentlyContinue | "
        "Where-Object { $_.TaskPath -like '\\ZenolithAI\\*' } | "
        "ForEach-Object { $_.TaskPath + $_.TaskName }"
    )
    completed = subprocess.run(
        ["powershell", "-NoProfile", "-Command", script],
        capture_output=True,
        text=True,
        check=False,
    )
    lines = [line.strip() for line in (completed.stdout or "").splitlines() if line.strip()]
    return lines


def test_schema_card_lists_required_fields(client):
    body = client.get("/api/auto-cron/schema").json()
    assert body["silence_is_not_approval"] is True
    assert body["windows_apply_allowed"] is False
    joined = " ".join(body["fields"])
    assert "owner" in joined
    assert "purpose" in joined
    assert "stop_condition" in joined
    assert "logs_path" in joined
    assert "rollback" in joined.lower() or "disable" in joined.lower()
    assert set(body["operations"]) == {"create", "edit", "pause", "remove"}


def test_propose_stays_pending_until_explicit_action(client):
    created = client.post("/api/auto-cron/propose", json=_propose_body())
    assert created.status_code == 200
    proposal = created.json()
    assert proposal["status"] == "pending"
    assert proposal["windows_registered"] is False
    assert proposal["windows_apply_allowed"] is False
    assert "Register-ScheduledTask" in proposal["dry_run"]["register_command"]
    assert proposal["dry_run"]["applied"] is False
    # Silence: listing does not approve.
    listed = client.get("/api/auto-cron/proposals", params={"status": "pending"}).json()
    assert any(item["id"] == proposal["id"] for item in listed)
    assert client.get("/api/jobs").json() == []


def test_dry_run_prints_register_without_applying(client):
    proposal = client.post("/api/auto-cron/propose", json=_propose_body(name="Disk snapshot propose")).json()
    dry = client.post(f"/api/auto-cron/proposals/{proposal['id']}/dry-run").json()
    assert dry["applied"] is False
    assert dry["windows_apply_allowed"] is False
    assert "Register-ScheduledTask" in dry["register_command"]
    assert "Get-Credential" in dry["register_command"]
    assert r"\ZenolithAI\\" in dry["task_path"] or dry["task_path"].startswith("\\ZenolithAI")
    assert "Unregister-ScheduledTask" in dry["rollback_command"]
    assert client.get("/api/jobs").json() == []


def test_apply_windows_is_always_refused(client):
    proposal = client.post("/api/auto-cron/propose", json=_propose_body(name="Windows apply refuse")).json()
    refused = client.post(f"/api/auto-cron/proposals/{proposal['id']}/apply-windows")
    assert refused.status_code == 403
    detail = refused.json()["detail"]
    assert detail["windows_registered"] is False
    assert detail["windows_apply_allowed"] is False
    assert "separate Windows apply" in detail["detail"]


def test_approve_needs_desktop_key_and_never_registers_windows(client, tmp_path, monkeypatch):
    secret = "desktop-test-key"
    conn = connect(tmp_path / "zenolith.db")
    register_desktop_key_hash(conn, hashlib.sha256(secret.encode("utf-8")).hexdigest())
    conn.close()
    proposal = client.post("/api/auto-cron/propose", json=_propose_body(name="Approve in-app only")).json()
    missing = client.post(f"/api/auto-cron/proposals/{proposal['id']}/approve")
    assert missing.status_code == 403
    assert client.get("/api/jobs").json() == []
    approved = client.post(
        f"/api/auto-cron/proposals/{proposal['id']}/approve",
        headers={"X-Zenolith-Desktop-Key": secret},
    )
    assert approved.status_code == 200
    body = approved.json()
    assert body["status"] == "approved"
    assert body["windows_registered"] is False
    assert body["windows_apply_allowed"] is False
    jobs = client.get("/api/jobs").json()
    assert len(jobs) == 1
    assert jobs[0]["name"] == "Approve in-app only"
    # Separate Windows apply still refused after in-app approve.
    blocked = client.post(f"/api/auto-cron/proposals/{proposal['id']}/apply-windows")
    assert blocked.status_code == 403


def test_reject_leaves_jobs_empty_and_windows_untouched(client):
    before = _zenolith_tasks()
    proposal = client.post(
        "/api/auto-cron/propose",
        json=_propose_body(name="Reject cycle job", windows_task_name="AutoCron-Reject-Cycle"),
    ).json()
    dry = client.post(f"/api/auto-cron/proposals/{proposal['id']}/dry-run").json()
    assert "AutoCron-Reject-Cycle" in dry["register_command"]
    rejected = client.post(f"/api/auto-cron/proposals/{proposal['id']}/reject").json()
    assert rejected["status"] == "rejected"
    assert rejected["windows_registered"] is False
    assert client.get("/api/jobs").json() == []
    after = _zenolith_tasks()
    assert after == before
    assert not any("AutoCron-Reject-Cycle" in name for name in after)


def test_live_propose_reject_cycle_proves_zero_windows_tasks(tmp_path):
    """Live module path + OS query: propose → dry-run → reject → no \\ZenolithAI\\ tasks."""
    before = _zenolith_tasks()
    conn = connect(tmp_path / "live-auto-cron.db")
    try:
        proposal = propose(
            conn,
            _propose_body(
                name="Live propose reject probe",
                windows_task_name="AutoCron-Live-Propose-Reject",
            ),
        )
        assert proposal["status"] == "pending"
        printed = dry_run_register(proposal)
        assert printed["applied"] is False
        assert "Register-ScheduledTask" in printed["register_command"]
        assert "AutoCron-Live-Propose-Reject" in printed["register_command"]
        refused = apply_windows(conn, int(proposal["id"]))
        assert refused["ok"] is False
        assert refused["windows_registered"] is False
        rejected = reject_proposal(conn, int(proposal["id"]))
        assert rejected["status"] == "rejected"
        assert rejected["windows_registered"] is False
    finally:
        conn.close()
    after = _zenolith_tasks()
    assert after == before
    assert after == []
    assert not any("AutoCron-Live-Propose-Reject" in name for name in after)


def test_pause_and_remove_proposals_need_job_id(client):
    bad = client.post(
        "/api/auto-cron/propose",
        json=_propose_body(operation="pause", name="Pause without job"),
    )
    assert bad.status_code == 422
    created = client.post(
        "/api/jobs",
        json={
            "name": "Existing digest",
            "cron": "0 8 * * *",
            "timezone": "America/New_York",
            "target_type": "internal",
            "target": "reminder_digest",
        },
    ).json()
    pause = client.post(
        "/api/auto-cron/propose",
        json=_propose_body(
            operation="pause",
            name="Pause existing digest",
            purpose="Hold the digest during travel",
            job_id=created["id"],
        ),
    )
    assert pause.status_code == 200
    assert pause.json()["status"] == "pending"
    assert pause.json()["job_id"] == created["id"]
