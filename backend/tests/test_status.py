import re

from app.vault import search_knowledge


def test_schema_migration_keeps_existing_rows(tmp_path):
    from app.db import SCHEMA_VERSION, applied_version, connect, migrate

    path = tmp_path / "migrated.db"
    conn = connect(path)
    conn.execute("INSERT INTO settings (key, value) VALUES ('kept', 'yes')")
    conn.commit()
    assert applied_version(conn) == SCHEMA_VERSION
    conn.close()
    again = connect(path)
    try:
        assert migrate(again) == SCHEMA_VERSION
        assert again.execute("SELECT COUNT(*) AS n FROM schema_migrations").fetchone()["n"] == 1
        assert again.execute("SELECT value FROM settings WHERE key = 'kept'").fetchone()["value"] == "yes"
    finally:
        again.close()


def test_health_report_names_the_user_and_hides_secrets(client):
    body = client.get("/api/health/report").json()
    assert body["secrets_included"] is False
    assert body["model_measured"] is False
    assert "user" in body
    assert "token" not in body
    assert "password" not in body


def test_dev_proxy_does_not_forward_the_test_token():
    text = (
        __import__("pathlib").Path(__file__).resolve().parents[2] / "frontend" / "vite.config.js"
    ).read_text(encoding="utf-8")
    assert 'raw === "test-token" ? "dev-token"' in text


def test_status_shows_a_failed_service(client, tmp_path):
    from app.audit import touch_service
    from app.db import connect

    conn = connect(tmp_path / "zenolith.db")
    try:
        touch_service(conn, "scheduler", pid=None, state="failed", detail="exited")
    finally:
        conn.close()
    saved = client.post(
        "/api/runtime/quiet-hours",
        json={"start": "12:00", "end": "12:01", "timezone": "America/New_York"},
    )
    assert saved.status_code == 200
    body = client.get("/api/status").json()
    failed = [item for item in body["services"] if item["name"] == "scheduler"]
    assert failed[0]["state"] == "failed"
    assert body["quiet_hours"] is False


def test_an_approved_change_stays_reversible(client):
    proposed = client.post("/api/chat", json={"message": "remember that I prefer tea in the evening"}).json()
    proposal_id = proposed["effects"]["memories"][0]["id"]
    import hashlib

    digest = hashlib.sha256(b"desktop-test-key").hexdigest()
    assert client.post("/api/tray/desktop-key", json={"sha256": digest}).status_code == 200
    desktop = {"X-Zenolith-Desktop-Key": "desktop-test-key"}
    waiting = client.post("/api/vault/apply", json={"proposal_id": proposal_id, "approver": "Dæo"}).json()
    assert waiting["status"] == "needs_confirmation"
    assert client.get("/api/status").json()["reversible_changes"] == []
    assert client.post(
        f"/api/confirmations/{waiting['confirmation_id']}/approve",
        headers=desktop,
    ).json()["status"] == "applied"
    status = client.get("/api/status").json()
    assert any(item["id"] == proposal_id for item in status["reversible_changes"])
    reverting = client.post("/api/vault/revert", json={"proposal_id": proposal_id, "approver": "Dæo"}).json()
    assert reverting["status"] == "needs_confirmation"
    assert any(item["id"] == proposal_id for item in client.get("/api/status").json()["reversible_changes"])
    assert client.post(
        f"/api/confirmations/{reverting['confirmation_id']}/approve",
        headers=desktop,
    ).json()["status"] == "reverted"
    assert client.get("/api/status").json()["reversible_changes"] == []


def test_status_shows_mode_agents_and_approvals(client):
    status = client.get("/api/status").json()
    assert status["mode"] == "active"
    assert status["presence"] == "home-active"
    assert status["agents"] == []
    assert status["pending_approvals"] == []
    assert status["reversible_changes"] == []
    assert status["model_measured"] is False
    assert status["proactive"] is True


def test_status_exposes_greeting_path_code_revision(client):
    """Anti-stale signal: process-loaded companion + runtime_grounding stamps."""
    status = client.get("/api/status").json()
    rev = status["code_revision"]
    assert isinstance(rev, dict)
    assert "id" in rev and "+" in rev["id"]
    for name in ("companion.py", "runtime_grounding.py"):
        entry = rev[name]
        assert re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$", entry["mtime_utc"])
        assert re.match(r"^[0-9a-f]{12}$", entry["sha12"])
    assert rev["id"] == f"{rev['companion.py']['sha12']}+{rev['runtime_grounding.py']['sha12']}"
    # No secret-shaped fields.
    blob = str(rev).lower()
    assert "token" not in blob
    assert "bearer" not in blob
    assert "password" not in blob


def test_shift_holds_notices_and_writes_a_return_summary(client):
    assert client.post(
        "/api/runtime/quiet-hours",
        json={"start": "12:00", "end": "12:01", "timezone": "America/New_York"},
    ).status_code == 200
    assert client.post("/api/notices/check", json={"key": "shift-prep"}).json()["send"] is True
    at_work = client.post(
        "/api/runtime/presence",
        json={"idle_seconds": 0, "locked": False, "on_shift": True, "phone_home": None},
    ).json()
    assert at_work["presence"] == "at-work"
    held = client.post("/api/notices/check", json={"key": "shift-prep"}).json()
    assert held["send"] is False
    assert "at-work" in held["why"]
    home = client.post(
        "/api/runtime/presence",
        json={"idle_seconds": 0, "locked": False, "on_shift": False, "phone_home": True},
    ).json()
    assert home["presence"] == "home-active"
    status = client.get("/api/status").json()
    assert "While you were at work" in status["return_summary"]


def test_quiet_hours_can_be_saved(client):
    saved = client.post(
        "/api/runtime/quiet-hours",
        json={"start": "22:00", "end": "07:00", "timezone": "America/New_York"},
    )
    assert saved.status_code == 200
    assert saved.json()["timezone"] == "America/New_York"
    refused = client.post(
        "/api/runtime/quiet-hours",
        json={"start": "night", "end": "07:00", "timezone": "America/New_York"},
    )
    assert refused.status_code == 422


def test_quiet_hours_follow_the_clock(tmp_path):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from app.db import connect
    from app.power import set_setting
    from app.runtime import should_notify

    conn = connect(tmp_path / "quiet.db")
    try:
        set_setting(conn, "runtime.quiet_start", "22:00")
        set_setting(conn, "runtime.quiet_end", "07:00")
        set_setting(conn, "runtime.quiet_tz", "America/New_York")
        zone = ZoneInfo("America/New_York")
        night = datetime(2026, 6, 1, 23, 0, tzinfo=zone)
        day = datetime(2026, 6, 1, 12, 0, tzinfo=zone)
        held = should_notify(conn, "shift-prep", moment=night)
        assert held["send"] is False
        assert "Quiet hours" in held["why"]
        assert should_notify(conn, "shift-prep", moment=day)["send"] is True
        assert should_notify(conn, "urgent-safety", moment=night)["send"] is True
    finally:
        conn.close()


def test_quiet_hours_apply_before_they_are_saved(tmp_path):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from app.db import connect
    from app.runtime import should_notify

    conn = connect(tmp_path / "quiet-default.db")
    try:
        zone = ZoneInfo("America/New_York")
        night = datetime(2026, 6, 1, 23, 15, tzinfo=zone)
        morning = datetime(2026, 6, 1, 8, 0, tzinfo=zone)
        held = should_notify(conn, "shift-prep", moment=night)
        assert held["send"] is False
        assert "Quiet hours" in held["why"]
        assert should_notify(conn, "shift-prep", moment=morning)["send"] is True
        assert should_notify(conn, "urgent-safety", moment=night)["send"] is True
    finally:
        conn.close()


def test_dismissed_notice_does_not_repeat(client):
    assert client.post(
        "/api/runtime/quiet-hours",
        json={"start": "12:00", "end": "12:01", "timezone": "America/New_York"},
    ).status_code == 200
    first = client.post("/api/notices/check", json={"key": "shift-prep"}).json()
    assert first["send"] is True
    assert client.post("/api/notices/dismiss", json={"key": "shift-prep"}).status_code == 200
    second = client.post("/api/notices/check", json={"key": "shift-prep"}).json()
    assert second["send"] is False


def test_knowledge_domains_keep_their_labels():
    programming = search_knowledge("python traceback rust")
    assert programming
    assert programming[0]["domain"] == "programming"
    history = search_knowledge("historical source date")
    assert history[0]["claim_type"] == "historical"
    theology = search_knowledge("theology fiction")
    assert theology[0]["claim_type"] == "fiction"
    political = search_knowledge("campaign")
    assert political[0]["domain"] == "political"
    mind = search_knowledge("diagnosis")
    assert mind[0]["domain"] == "psychology"


def test_private_profile_read_is_refused(client, monkeypatch):
    monkeypatch.setenv("USERPROFILE", r"C:\Users\ZenolithAI")
    refused = client.post("/api/files/read", json={"path": r"C:\Users\DaeliaCyberPunk\Documents\notes.txt"})
    assert refused.status_code == 403


def test_tray_mode_line_counts_waiting_approvals():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "services" / "tray.py"
    spec = importlib.util.spec_from_file_location("zenolith_tray", path)
    tray = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tray)
    line = tray.mode_line({"mode": "game-focus", "presence": "home-active", "pending_approvals": [{"id": "1"}]})
    assert line == "game-focus · home-active · 1 waiting"
