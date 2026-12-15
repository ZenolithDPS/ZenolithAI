from datetime import datetime, timedelta, timezone

from app.cronjob import create_job, tick
from app.db import connect


def _job(conn, **extra):
    fields = {
        "name": "Nightly disk snapshot",
        "cron": "0 0 1 1 *",
        "timezone": "UTC",
        "target_type": "internal",
        "target": "disk_snapshot",
        "retry_limit": 0,
        "retry_delay_seconds": 30,
        "misfire_policy": "skip",
    }
    fields.update(extra)
    return create_job(conn, fields, now=datetime(2026, 6, 1, tzinfo=timezone.utc))


def test_a_schedule_cannot_approve_its_own_launches(client, monkeypatch, tmp_path):
    import hashlib

    from app.desktop_key import register_desktop_key_hash

    monkeypatch.setenv("ZENOLITH_PHONE_TOKEN", "phone-token")
    conn = connect(tmp_path / "zenolith.db")
    register_desktop_key_hash(conn, hashlib.sha256(b"desktop-test-key").hexdigest())
    conn.close()
    created = client.post(
        "/api/jobs",
        json={
            "name": "Open the companion",
            "cron": "0 9 * * *",
            "timezone": "America/New_York",
            "target_type": "internal",
            "target": "open_ui",
            "preapproved": True,
        },
    )
    assert created.status_code == 200
    job = created.json()
    assert job["preapproved"] is False
    phone = client.post(
        f"/api/jobs/{job['id']}/approve-schedule",
        headers={"Authorization": "Bearer phone-token"},
    )
    assert phone.status_code == 403
    waiting = client.post(f"/api/jobs/{job['id']}/approve-schedule").json()
    assert waiting["status"] == "needs_confirmation"
    assert client.get("/api/jobs").json()[0]["preapproved"] is False
    approved = client.post(
        f"/api/confirmations/{waiting['confirmation_id']}/approve",
        headers={"X-Zenolith-Desktop-Key": "desktop-test-key"},
    ).json()
    assert approved["status"] == "preapproved"
    assert client.get("/api/jobs").json()[0]["preapproved"] is True


def test_game_focus_holds_jobs_and_wake_restores_them(client, tmp_path):
    from app.db import connect

    created = client.post(
        "/api/jobs",
        json={
            "name": "Evening reminder digest",
            "cron": "15 21 * * *",
            "timezone": "America/New_York",
            "target_type": "internal",
            "target": "reminder_digest",
            "retry_limit": 0,
            "retry_delay_seconds": 30,
            "misfire_policy": "skip",
        },
    )
    assert created.status_code == 200
    job_id = created.json()["id"]
    assert client.post("/api/chat", json={"message": "game focus"}).status_code == 200
    conn = connect(tmp_path / "zenolith.db")
    try:
        assert conn.execute("SELECT enabled FROM jobs WHERE id = ?", (job_id,)).fetchone()["enabled"] == 0
        moment = datetime(2026, 6, 2, tzinfo=timezone.utc)
        assert tick(conn, now=moment) == []
    finally:
        conn.close()
    woke = client.post("/api/chat", json={"message": "I'm back"})
    assert woke.json()["effects"]["mode"] == "active"
    conn = connect(tmp_path / "zenolith.db")
    try:
        assert conn.execute("SELECT enabled FROM jobs WHERE id = ?", (job_id,)).fetchone()["enabled"] == 1
        detail = conn.execute(
            "SELECT detail FROM action_log WHERE action = 'mode.game-focus' ORDER BY id DESC LIMIT 1"
        ).fetchone()["detail"]
        assert "no-model-process" in detail
        assert "held=1" in detail
    finally:
        conn.close()


def test_quiet_hours_keep_the_ui_closed_and_still_check_the_disk(client, tmp_path):
    from datetime import datetime, timedelta, timezone
    from zoneinfo import ZoneInfo

    from app.cronjob import as_iso

    current = datetime.now(ZoneInfo("America/New_York"))
    end_hour = (current.hour + 1) % 24
    hours = client.post(
        "/api/runtime/quiet-hours",
        json={
            "start": f"{current.hour:02d}:00",
            "end": f"{end_hour:02d}:00",
            "timezone": "America/New_York",
        },
    )
    assert hours.status_code == 200
    opened = client.post(
        "/api/jobs",
        json={
            "name": "Open the UI",
            "cron": "0 0 1 1 *",
            "timezone": "UTC",
            "target_type": "internal",
            "target": "open_ui",
            "retry_limit": 0,
            "retry_delay_seconds": 30,
            "misfire_policy": "skip",
        },
    )
    assert opened.status_code == 200
    disk = client.post(
        "/api/jobs",
        json={
            "name": "Disk check",
            "cron": "0 0 1 1 *",
            "timezone": "UTC",
            "target_type": "internal",
            "target": "disk_snapshot",
            "retry_limit": 0,
            "retry_delay_seconds": 30,
            "misfire_policy": "skip",
        },
    )
    assert disk.status_code == 200
    moment = datetime.now(timezone.utc)
    past = as_iso(moment - timedelta(seconds=10))
    conn = connect(tmp_path / "zenolith.db")
    try:
        conn.execute("UPDATE jobs SET next_run_at = ?", (past,))
        conn.commit()
        events = tick(conn, now=moment)
        statuses = {event["job_id"]: event["status"] for event in events}
        assert statuses[opened.json()["id"]] == "skipped"
        assert statuses[disk.json()["id"]] == "success"
        queued = conn.execute("SELECT COUNT(*) AS n FROM desktop_commands").fetchone()["n"]
        assert queued == 0
    finally:
        conn.close()


def test_sleep_keeps_the_ui_closed(client, tmp_path):
    from datetime import datetime, timedelta, timezone

    from app.cronjob import as_iso
    from app.runtime import set_presence

    created = client.post(
        "/api/jobs",
        json={
            "name": "Open the UI",
            "cron": "0 0 1 1 *",
            "timezone": "UTC",
            "target_type": "internal",
            "target": "open_ui",
            "retry_limit": 0,
            "retry_delay_seconds": 30,
            "misfire_policy": "skip",
        },
    )
    assert created.status_code == 200
    moment = datetime.now(timezone.utc)
    from tests.conftest import outside_quiet_hours

    conn = connect(tmp_path / "zenolith.db")
    try:
        outside_quiet_hours(conn)
        set_presence(conn, "sleeping")
        conn.execute("UPDATE jobs SET next_run_at = ? WHERE id = ?", (as_iso(moment - timedelta(seconds=10)), created.json()["id"]))
        conn.commit()
        events = tick(conn, now=moment)
        assert events[0]["status"] == "skipped"
        assert "sleeping" in conn.execute("SELECT log FROM job_runs ORDER BY id DESC LIMIT 1").fetchone()["log"]
        assert conn.execute("SELECT COUNT(*) AS n FROM desktop_commands").fetchone()["n"] == 0
    finally:
        conn.close()


def test_cron_job_is_stored_and_editable(client):
    created = client.post(
        "/api/jobs",
        json={
            "name": "Evening reminder digest",
            "cron": "15 21 * * *",
            "timezone": "America/New_York",
            "target_type": "internal",
            "target": "reminder_digest",
            "retry_limit": 2,
            "retry_delay_seconds": 30,
            "misfire_policy": "run_once",
        },
    )
    assert created.status_code == 200
    job = created.json()
    assert job["cron"] == "15 21 * * *"
    assert job["enabled"] is True
    edited = client.patch(f"/api/jobs/{job['id']}", json={"cron": "30 21 * * *"})
    assert edited.json()["cron"] == "30 21 * * *"
    assert client.post(f"/api/jobs/{job['id']}/disable").json()["enabled"] is False
    assert client.delete(f"/api/jobs/{job['id']}").status_code == 200
    assert client.get("/api/jobs").json() == []
    log = " ".join(row["action"] for row in client.get("/api/action-log").json())
    assert "job.create" in log
    assert "job.delete" in log
    import os
    import sqlite3
    from pathlib import Path

    store = Path(os.environ["ZENOLITH_HOME"]) / "store" / "system" / "scheduler.db"
    with sqlite3.connect(store) as sched:
        notes = [row[0] for row in sched.execute("SELECT note FROM schedule_notes ORDER BY id").fetchall()]
    assert any(note.startswith("created ") and "Evening reminder digest" in note for note in notes)
    assert any(note.startswith("updated ") and "30 21 * * *" in note for note in notes)


def test_opening_the_ui_waits_for_approval(client, tmp_path):
    from datetime import datetime, timedelta, timezone

    from app.cronjob import as_iso

    created = client.post(
        "/api/jobs",
        json={
            "name": "Open the UI",
            "cron": "0 0 1 1 *",
            "timezone": "UTC",
            "target_type": "internal",
            "target": "open_ui",
            "retry_limit": 0,
            "retry_delay_seconds": 30,
            "misfire_policy": "skip",
        },
    )
    assert created.status_code == 200
    moment = datetime.now(timezone.utc)
    from tests.conftest import outside_quiet_hours

    conn = connect(tmp_path / "zenolith.db")
    try:
        outside_quiet_hours(conn)
        conn.execute(
            "UPDATE jobs SET next_run_at = ? WHERE id = ?",
            (as_iso(moment - timedelta(seconds=10)), created.json()["id"]),
        )
        conn.commit()
        events = tick(conn, now=moment)
        assert events[0]["status"] == "skipped"
        logged = conn.execute("SELECT log FROM job_runs ORDER BY id DESC LIMIT 1").fetchone()["log"]
        assert "approval" in logged
        assert conn.execute("SELECT COUNT(*) AS n FROM desktop_commands").fetchone()["n"] == 0
        conn.execute("UPDATE jobs SET preapproved = 1, next_run_at = ? WHERE id = ?", (as_iso(moment - timedelta(seconds=10)), created.json()["id"]))
        conn.commit()
        approved = tick(conn, now=moment)
        assert approved[0]["status"] == "success"
    finally:
        conn.close()


def test_bad_cron_is_rejected(client):
    response = client.post(
        "/api/jobs",
        json={"name": "Broken clock", "cron": "whenever", "timezone": "UTC", "target": "disk_snapshot"},
    )
    assert response.status_code == 422


def test_on_time_run_records_history(tmp_path):
    conn = connect(tmp_path / "jobs.db")
    job = _job(conn)
    now = datetime.now(timezone.utc)
    conn.execute("UPDATE jobs SET next_run_at = ? WHERE id = ?", ((now - timedelta(seconds=10)).isoformat(), job["id"]))
    conn.commit()
    events = tick(conn, now)
    assert events[0]["status"] == "success"
    assert events[0]["missed"] is False
    runs = conn.execute("SELECT log FROM job_runs").fetchall()
    assert "free" in runs[0]["log"]
    conn.close()


def test_missed_run_can_skip_or_run_once(tmp_path):
    conn = connect(tmp_path / "miss.db")
    now = datetime.now(timezone.utc)
    skipped = _job(conn, name="Skip missed disk snapshot")
    conn.execute(
        "UPDATE jobs SET next_run_at = ? WHERE id = ?",
        ((now - timedelta(hours=2)).isoformat(), skipped["id"]),
    )
    ran = _job(conn, name="Catch up disk snapshot", misfire_policy="run_once")
    conn.execute(
        "UPDATE jobs SET next_run_at = ? WHERE id = ?",
        ((now - timedelta(hours=2)).isoformat(), ran["id"]),
    )
    conn.commit()
    events = tick(conn, now)
    by_id = {item["job_id"]: item for item in events}
    assert by_id[skipped["id"]]["status"] == "missed"
    assert by_id[ran["id"]]["status"] == "success"
    assert by_id[ran["id"]]["missed"] is True
    conn.close()


def test_retry_then_success(tmp_path):
    conn = connect(tmp_path / "retry.db")
    job = _job(conn, name="Retry disk snapshot", retry_limit=1, retry_delay_seconds=5)
    now = datetime.now(timezone.utc)
    conn.execute("UPDATE jobs SET next_run_at = ? WHERE id = ?", (now.isoformat(), job["id"]))
    conn.commit()
    calls = {"n": 0}

    def flaky(conn, current):
        from app.cronjob import Outcome

        calls["n"] += 1
        if calls["n"] == 1:
            return Outcome(False, "failed", "disk busy")
        return Outcome(True, "success", "disk ready")

    first = tick(conn, now, execute=flaky)
    assert first[0]["status"] == "failed"
    second = tick(conn, now + timedelta(seconds=5), execute=flaky)
    assert second[0]["status"] == "success"
    assert calls["n"] == 2
    conn.close()


def test_disabled_job_does_not_run(tmp_path):
    conn = connect(tmp_path / "off.db")
    job = _job(conn, name="Paused disk snapshot")
    now = datetime.now(timezone.utc)
    conn.execute(
        "UPDATE jobs SET enabled = 0, next_run_at = ? WHERE id = ?",
        (now.isoformat(), job["id"]),
    )
    conn.commit()
    assert tick(conn, now) == []
    conn.close()


def test_an_unconfirmed_allowlist_launch_does_not_run(tmp_path, monkeypatch):
    import json

    from app.cronjob import as_iso, get_job
    from app.launcher import deny_confirmation
    from tests.conftest import outside_quiet_hours

    conn = connect(tmp_path / "allow-launch.db")
    outside_quiet_hours(conn)
    program = tmp_path / "tool.exe"
    program.write_bytes(b"")
    conn.execute(
        "INSERT INTO launch_allowlist (name, kind, spec, sensitive, elevated, enabled) VALUES (?,?,?,?,?,1)",
        ("Tool", "argv", json.dumps([str(program)]), 1, 1),
    )
    conn.commit()
    allow_id = conn.execute("SELECT id FROM launch_allowlist WHERE name = 'Tool'").fetchone()["id"]
    calls = []

    def fake_launch(*args, **kwargs):
        calls.append({"args": args, "kwargs": kwargs})
        return {"status": "ran", "detail": "fake launch"}

    monkeypatch.setattr("app.launcher.launch_target", fake_launch)
    job = _job(
        conn,
        name="Launch the tool",
        target_type="allowlist",
        target=str(allow_id),
        preapproved=True,
    )
    assert job["id"]
    assert job["preapproved"] is False
    assert job["target"] == str(allow_id)
    moment = datetime.now(timezone.utc)
    conn.execute(
        "UPDATE jobs SET next_run_at = ? WHERE id = ?",
        (as_iso(moment - timedelta(seconds=10)), job["id"]),
    )
    conn.commit()
    events = tick(conn, now=moment)
    assert calls == []
    assert events[0]["status"] == "needs_confirmation"
    pending = conn.execute(
        "SELECT id, status, action FROM confirmations WHERE action = 'schedule.preapprove' AND target = ? AND status = 'pending'",
        (str(job["id"]),),
    ).fetchone()
    assert pending is not None
    assert pending["status"] == "pending"
    denied = deny_confirmation(conn, int(pending["id"]))
    assert denied["status"] == "denied"
    conn.execute(
        "UPDATE jobs SET next_run_at = ? WHERE id = ?",
        (as_iso(moment - timedelta(seconds=5)), job["id"]),
    )
    conn.commit()
    again = tick(conn, now=moment)
    assert calls == []
    assert again[0]["status"] == "needs_confirmation"
    assert get_job(conn, job["id"])["preapproved"] is False
    stored = conn.execute("SELECT status FROM confirmations WHERE id = ?", (int(pending["id"]),)).fetchone()
    assert stored["status"] == "denied"
    assert conn.execute("SELECT COUNT(*) AS n FROM desktop_commands").fetchone()["n"] == 0
    conn.close()


def test_a_retargeted_allowlist_schedule_does_not_launch(tmp_path, monkeypatch):
    import hashlib
    import json

    from app.cronjob import as_iso, get_job, update_job
    from app.desktop_key import register_desktop_key_hash
    from app.launcher import approve_confirmation
    from tests.conftest import outside_quiet_hours

    conn = connect(tmp_path / "retarget.db")
    outside_quiet_hours(conn)
    register_desktop_key_hash(conn, hashlib.sha256(b"desktop-test-key").hexdigest())
    program_a = tmp_path / "tool-a.exe"
    program_b = tmp_path / "tool-b.exe"
    program_a.write_bytes(b"")
    program_b.write_bytes(b"")
    conn.execute(
        "INSERT INTO launch_allowlist (name, kind, spec, sensitive, elevated, enabled) VALUES (?,?,?,?,?,1)",
        ("Tool A", "argv", json.dumps([str(program_a)]), 1, 1),
    )
    conn.execute(
        "INSERT INTO launch_allowlist (name, kind, spec, sensitive, elevated, enabled) VALUES (?,?,?,?,?,1)",
        ("Tool B", "argv", json.dumps([str(program_b)]), 1, 1),
    )
    conn.commit()
    id_a = int(conn.execute("SELECT id FROM launch_allowlist WHERE name = 'Tool A'").fetchone()["id"])
    id_b = int(conn.execute("SELECT id FROM launch_allowlist WHERE name = 'Tool B'").fetchone()["id"])
    calls = []

    def fake_launch(*args, **kwargs):
        calls.append({"args": args, "kwargs": kwargs})
        return {"status": "ran", "detail": "fake launch"}

    monkeypatch.setattr("app.launcher.launch_target", fake_launch)
    job = _job(
        conn,
        name="Launch the tool",
        target_type="allowlist",
        target=str(id_a),
    )
    waiting = conn.execute(
        "SELECT id FROM confirmations WHERE action = 'schedule.preapprove' AND target = ? AND status = 'pending'",
        (str(job["id"]),),
    ).fetchone()
    assert waiting is not None
    approved = approve_confirmation(conn, int(waiting["id"]), desktop_key="desktop-test-key")
    assert approved["status"] == "preapproved"
    assert get_job(conn, job["id"])["preapproved"] is True

    renamed = update_job(conn, job["id"], {"name": "Launch the tool later"})
    assert renamed["preapproved"] is True
    assert renamed["target"] == str(id_a)

    retargeted = update_job(conn, job["id"], {"target": str(id_b), "preapproved": True})
    assert retargeted["preapproved"] is False
    assert retargeted["target"] == str(id_b)

    moment = datetime.now(timezone.utc)
    conn.execute(
        "UPDATE jobs SET next_run_at = ? WHERE id = ?",
        (as_iso(moment - timedelta(seconds=10)), job["id"]),
    )
    conn.commit()
    events = tick(conn, now=moment)
    assert calls == []
    assert events[0]["status"] == "needs_confirmation"
    assert get_job(conn, job["id"])["preapproved"] is False
    rows = conn.execute(
        "SELECT id, status, detail FROM confirmations WHERE action = 'schedule.preapprove' AND target = ? ORDER BY id",
        (str(job["id"]),),
    ).fetchall()
    pending_rows = [row for row in rows if row["status"] == "pending"]
    approved_rows = [row for row in rows if row["status"] == "approved"]
    assert len(pending_rows) == 1
    assert len(approved_rows) == 1
    assert pending_rows[0]["id"] != approved_rows[0]["id"]
    assert json.loads(pending_rows[0]["detail"])["target"] == str(id_b)
    assert json.loads(approved_rows[0]["detail"])["target"] == str(id_a)
    assert conn.execute("SELECT COUNT(*) AS n FROM desktop_commands").fetchone()["n"] == 0
    conn.close()


def test_a_changed_allowlist_program_drops_schedule_approval(tmp_path, monkeypatch):
    import hashlib
    import json

    from app.cronjob import as_iso, get_job
    from app.desktop_key import register_desktop_key_hash
    from app.launcher import approve_confirmation, update_allowlist
    from tests.conftest import outside_quiet_hours

    conn = connect(tmp_path / "allow-edit.db")
    outside_quiet_hours(conn)
    register_desktop_key_hash(conn, hashlib.sha256(b"desktop-test-key").hexdigest())
    program_a = tmp_path / "tool-a.exe"
    program_b = tmp_path / "tool-b.exe"
    program_a.write_bytes(b"")
    program_b.write_bytes(b"")
    conn.execute(
        "INSERT INTO launch_allowlist (name, kind, spec, sensitive, elevated, enabled) VALUES (?,?,?,?,?,1)",
        ("Tool A", "argv", json.dumps([str(program_a)]), 1, 1),
    )
    conn.commit()
    id_a = int(conn.execute("SELECT id FROM launch_allowlist WHERE name = 'Tool A'").fetchone()["id"])
    original_spec = conn.execute("SELECT spec FROM launch_allowlist WHERE id = ?", (id_a,)).fetchone()["spec"]
    calls = []

    def fake_launch(*args, **kwargs):
        calls.append({"args": args, "kwargs": kwargs})
        return {"status": "ran", "detail": "fake launch"}

    monkeypatch.setattr("app.launcher.launch_target", fake_launch)
    job = _job(
        conn,
        name="Launch the tool",
        target_type="allowlist",
        target=str(id_a),
    )
    waiting = conn.execute(
        "SELECT id FROM confirmations WHERE action = 'schedule.preapprove' AND target = ? AND status = 'pending'",
        (str(job["id"]),),
    ).fetchone()
    assert waiting is not None
    approved = approve_confirmation(conn, int(waiting["id"]), desktop_key="desktop-test-key")
    assert approved["status"] == "preapproved"
    assert get_job(conn, job["id"])["preapproved"] is True

    updated = update_allowlist(conn, id_a, argv=[str(program_b)])
    assert updated["spec"] != original_spec
    assert json.loads(updated["spec"])[0].lower().endswith("tool-b.exe")
    assert updated["sensitive"] is True
    assert updated["elevated"] is True
    assert get_job(conn, job["id"])["preapproved"] is False
    assert get_job(conn, job["id"])["target"] == str(id_a)

    moment = datetime.now(timezone.utc)
    conn.execute(
        "UPDATE jobs SET next_run_at = ? WHERE id = ?",
        (as_iso(moment - timedelta(seconds=10)), job["id"]),
    )
    conn.commit()
    events = tick(conn, now=moment)
    assert calls == []
    assert events[0]["status"] == "needs_confirmation"
    assert get_job(conn, job["id"])["preapproved"] is False
    rows = conn.execute(
        "SELECT id, status, detail FROM confirmations WHERE action = 'schedule.preapprove' AND target = ? ORDER BY id",
        (str(job["id"]),),
    ).fetchall()
    pending_rows = [row for row in rows if row["status"] == "pending"]
    approved_rows = [row for row in rows if row["status"] == "approved"]
    assert len(pending_rows) == 1
    assert len(approved_rows) == 1
    assert pending_rows[0]["id"] != approved_rows[0]["id"]
    pending_detail = json.loads(pending_rows[0]["detail"])
    approved_detail = json.loads(approved_rows[0]["detail"])
    assert pending_detail["target"] == str(id_a)
    assert pending_detail["allowlist_spec"] == updated["spec"]
    assert approved_detail["allowlist_spec"] == original_spec
    assert conn.execute("SELECT COUNT(*) AS n FROM desktop_commands").fetchone()["n"] == 0
    conn.close()


def test_schedule_preapprove_needs_the_desktop_key(tmp_path, monkeypatch):
    import hashlib
    import json

    from app.cronjob import as_iso, get_job
    from app.desktop_key import DesktopKeyRequired, register_desktop_key_hash
    from app.launcher import approve_confirmation
    from tests.conftest import outside_quiet_hours

    conn = connect(tmp_path / "desktop-schedule.db")
    outside_quiet_hours(conn)
    register_desktop_key_hash(conn, hashlib.sha256(b"desktop-test-key").hexdigest())
    program = tmp_path / "tool.exe"
    program.write_bytes(b"")
    conn.execute(
        "INSERT INTO launch_allowlist (name, kind, spec, sensitive, elevated, enabled) VALUES (?,?,?,?,?,1)",
        ("Tool", "argv", json.dumps([str(program)]), 1, 1),
    )
    conn.commit()
    allow_id = int(conn.execute("SELECT id FROM launch_allowlist WHERE name = 'Tool'").fetchone()["id"])
    calls = []

    def fake_launch(*args, **kwargs):
        calls.append({"args": args, "kwargs": kwargs})
        return {"status": "ran", "detail": "fake launch"}

    monkeypatch.setattr("app.launcher.launch_target", fake_launch)
    job = _job(
        conn,
        name="Launch the tool",
        target_type="allowlist",
        target=str(allow_id),
    )
    assert job["preapproved"] is False
    waiting = conn.execute(
        "SELECT id FROM confirmations WHERE action = 'schedule.preapprove' AND target = ? AND status = 'pending'",
        (str(job["id"]),),
    ).fetchone()
    assert waiting is not None
    confirmation_id = int(waiting["id"])
    try:
        approve_confirmation(conn, confirmation_id)
    except DesktopKeyRequired as exc:
        assert "desktop-test-key" not in str(exc)
        missing = True
    else:
        missing = False
    assert missing
    try:
        approve_confirmation(conn, confirmation_id, desktop_key="other-desktop-key")
    except DesktopKeyRequired as exc:
        assert "other-desktop-key" not in str(exc)
        assert "desktop-test-key" not in str(exc)
        wrong = True
    else:
        wrong = False
    assert wrong
    assert get_job(conn, job["id"])["preapproved"] is False
    stored = conn.execute("SELECT status FROM confirmations WHERE id = ?", (confirmation_id,)).fetchone()
    assert stored["status"] == "pending"
    moment = datetime.now(timezone.utc)
    conn.execute(
        "UPDATE jobs SET next_run_at = ? WHERE id = ?",
        (as_iso(moment - timedelta(seconds=10)), job["id"]),
    )
    conn.commit()
    events = tick(conn, now=moment)
    assert calls == []
    assert events[0]["status"] == "needs_confirmation"
    assert get_job(conn, job["id"])["preapproved"] is False
    assert conn.execute("SELECT status FROM confirmations WHERE id = ?", (confirmation_id,)).fetchone()["status"] == "pending"
    approved = approve_confirmation(conn, confirmation_id, desktop_key="desktop-test-key")
    assert approved["status"] == "preapproved"
    assert get_job(conn, job["id"])["preapproved"] is True
    assert calls == []
    assert conn.execute("SELECT COUNT(*) AS n FROM desktop_commands").fetchone()["n"] == 0
    conn.close()


def test_internal_schedule_preapprove_needs_the_desktop_key(client, monkeypatch, tmp_path):
    import hashlib

    from app.cronjob import get_job
    from app.desktop_key import DesktopKeyRequired, register_desktop_key_hash
    from app.launcher import approve_confirmation

    monkeypatch.setenv("ZENOLITH_PHONE_TOKEN", "phone-token")
    secret = "desktop-test-key"
    other = "other-desktop-key"

    def reject_launch(*_args, **_kwargs):
        raise AssertionError("launch_target was called")

    monkeypatch.setattr("app.launcher.launch_target", reject_launch)
    conn = connect(tmp_path / "zenolith.db")
    register_desktop_key_hash(conn, hashlib.sha256(secret.encode("utf-8")).hexdigest())
    conn.close()
    created = client.post(
        "/api/jobs",
        json={
            "name": "Open the companion",
            "cron": "0 9 * * *",
            "timezone": "America/New_York",
            "target_type": "internal",
            "target": "open_ui",
        },
    )
    assert created.status_code == 200
    job_id = created.json()["id"]
    waiting = client.post(f"/api/jobs/{job_id}/approve-schedule").json()
    assert waiting["status"] == "needs_confirmation"
    confirmation_id = int(waiting["confirmation_id"])

    def stored():
        check = connect(tmp_path / "zenolith.db")
        try:
            job = get_job(check, job_id)
            status = check.execute(
                "SELECT status FROM confirmations WHERE id = ?",
                (confirmation_id,),
            ).fetchone()["status"]
            commands = check.execute("SELECT COUNT(*) AS n FROM desktop_commands").fetchone()["n"]
            return bool(job["preapproved"]), status, int(commands)
        finally:
            check.close()

    assert stored() == (False, "pending", 0)
    hidden = []
    for presented in (None, other):
        check = connect(tmp_path / "zenolith.db")
        try:
            try:
                approve_confirmation(check, confirmation_id, desktop_key=presented)
            except DesktopKeyRequired as exc:
                text = str(exc)
                hidden.append(secret not in text and other not in text)
            else:
                hidden.append(False)
        finally:
            check.close()
        assert stored() == (False, "pending", 0)
    assert hidden == [True, True]

    for headers in ({}, {"X-Zenolith-Desktop-Key": other}):
        refused = client.post(f"/api/confirmations/{confirmation_id}/approve", headers=headers)
        assert refused.status_code == 403
        assert secret not in refused.text
        assert other not in refused.text
        assert stored() == (False, "pending", 0)

    phone = client.post(
        f"/api/confirmations/{confirmation_id}/approve",
        headers={
            "Authorization": "Bearer phone-token",
            "X-Zenolith-Desktop-Key": secret,
        },
    )
    assert phone.status_code == 403
    assert secret not in phone.text
    assert stored() == (False, "pending", 0)

    approved = client.post(
        f"/api/confirmations/{confirmation_id}/approve",
        headers={"X-Zenolith-Desktop-Key": secret},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "preapproved"
    assert secret not in approved.text
    assert stored() == (True, "approved", 0)


def test_allowlist_add_needs_the_desktop_key(tmp_path):
    import hashlib

    from app.desktop_key import DesktopKeyRequired, register_desktop_key_hash
    from app.launcher import approve_confirmation, request_allowlist

    conn = connect(tmp_path / "allowlist-key.db")
    secret = "desktop-test-key"
    other = "other-desktop-key"
    register_desktop_key_hash(conn, hashlib.sha256(secret.encode("utf-8")).hexdigest())
    program = tmp_path / "sensitive-tool.exe"
    program.write_bytes(b"")
    queued = request_allowlist(conn, "Sensitive tool", [str(program)])
    assert queued["status"] == "needs_confirmation"
    confirmation_id = int(queued["confirmation_id"])
    stored = conn.execute(
        "SELECT action, status FROM confirmations WHERE id = ?",
        (confirmation_id,),
    ).fetchone()
    assert stored["action"] == "allowlist.add"
    assert stored["status"] == "pending"

    def program_rows():
        return conn.execute(
            "SELECT id FROM launch_allowlist WHERE name = ?",
            ("Sensitive tool",),
        ).fetchall()

    assert program_rows() == []
    hidden = []
    for presented in (None, other):
        try:
            approve_confirmation(conn, confirmation_id, desktop_key=presented)
        except DesktopKeyRequired as exc:
            text = str(exc)
            hidden.append(secret not in text and other not in text)
        else:
            hidden.append(False)
        assert program_rows() == []
        assert conn.execute(
            "SELECT status FROM confirmations WHERE id = ?",
            (confirmation_id,),
        ).fetchone()["status"] == "pending"
    assert hidden == [True, True]

    approved = approve_confirmation(conn, confirmation_id, desktop_key=secret)
    row = conn.execute(
        "SELECT id, sensitive FROM launch_allowlist WHERE name = ?",
        ("Sensitive tool",),
    ).fetchone()
    assert row is not None
    assert int(row["id"]) == int(approved["allowlist_id"])
    assert bool(row["sensitive"]) is True
    assert conn.execute(
        "SELECT status FROM confirmations WHERE id = ?",
        (confirmation_id,),
    ).fetchone()["status"] == "approved"
    assert conn.execute("SELECT COUNT(*) AS n FROM desktop_commands").fetchone()["n"] == 0
    conn.close()
