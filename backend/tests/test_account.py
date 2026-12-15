import json
import re
from pathlib import Path

from app.db import connect
from app.desktop import perform
from app.home import (
    ACCOUNT_NAME,
    acl_allows_world,
    assert_background_session,
    assert_removable,
    assert_service_account,
    install_plan,
)
from app.launcher import launch_target
from app.tray_session import process_once


def test_account_is_standard_and_separate():
    plan = install_plan("Daelia", [r"D:\Music"])
    assert plan["account"] == ACCOUNT_NAME
    assert plan["account_type"] == "standard-local-user"
    assert plan["administrator"] is False
    assert plan["groups"] == ["Users"]
    assert str(plan["paths"]["profile"]).endswith(r"\Users\ZenolithAI")
    assert plan["administrator_session"] == "remains-active"
    assert plan["interactive_logon"] is False
    assert plan["fast_user_switching"] is False
    assert "Administrators" in plan["forbidden_groups"]
    assert plan["system_administrator"] is False
    assert plan["auto_admin_logon"] is False
    assert plan["own_files"] == "full-control-of-own-home"
    background = [task for task in plan["tasks"] if task["session"] == "background"]
    assert [task["role"] for task in background] == ["backend", "scheduler", "frontend"]
    for task in background:
        assert task["run_as"] == ACCOUNT_NAME
        assert task["logon_type"] == "password"
        assert task["run_whether_logged_on"] is True
        assert task["interactive_logon"] is False
        assert task["fast_user_switching"] is False
        assert task["interactive_desktop"] is False
        assert task["interrupts_administrator_session"] is False
        assert task["run_level"] == "Limited"
        assert "microphone" not in task["handles"]
        assert "speaker" not in task["handles"]
    tray = next(task for task in plan["tasks"] if task["role"] == "tray")
    assert tray["run_as"] == "Daelia"
    assert tray["interactive_desktop"] is True
    assert tray["fast_user_switching"] is False
    assert tray["interrupts_administrator_session"] is False
    assert tray["session"] == "existing-administrator-desktop"
    assert "microphone" in tray["handles"]
    assert "speaker" in tray["handles"]
    assert plan["environment_scope"] == "scheduled-task"
    assert "ZenolithAI" in plan["paths"]["database"]
    assert r"D:\Music" in plan["approved_folders"]


def test_tray_cannot_be_the_service_account():
    try:
        install_plan("ZenolithAI")
    except RuntimeError as exc:
        assert "your own account" in str(exc)
    else:
        raise AssertionError("tray account was accepted")


def test_background_session_stays_noninteractive(monkeypatch):
    monkeypatch.setenv("ZENOLITH_ROLE", "backend")
    monkeypatch.setenv("ZENOLITH_REQUIRE_ACCOUNT", "1")
    monkeypatch.setenv("USERNAME", "ZenolithAI")
    monkeypatch.setenv("ZENOLITH_HOME", r"C:\Users\ZenolithAI\AppData\Local\ZenolithAI")
    monkeypatch.setenv("ZENOLITH_SESSION", "interactive")
    try:
        assert_background_session()
    except RuntimeError as exc:
        assert "interactive logon" in str(exc)
    else:
        raise AssertionError("interactive session was accepted")
    monkeypatch.setenv("ZENOLITH_SESSION", "background")
    assert_background_session() is None


def test_service_refuses_the_wrong_user(monkeypatch):
    monkeypatch.setenv("ZENOLITH_REQUIRE_ACCOUNT", "1")
    monkeypatch.setenv("USERNAME", "Daelia")
    try:
        assert_service_account()
    except RuntimeError as exc:
        assert "ZenolithAI" in str(exc)
    else:
        raise AssertionError("wrong account was accepted")


def test_removal_stays_inside_the_account():
    assert_removable(Path(r"C:\Users\ZenolithAI\AppData\Local\ZenolithAI\data\zenolith.db"))
    try:
        assert_removable(Path(r"C:\Users\Daelia\Documents"))
    except RuntimeError as exc:
        assert "Refusing" in str(exc)
    else:
        raise AssertionError("main profile was treated as removable")


def test_account_scripts_keep_the_boundary():
    root = Path(__file__).resolve().parents[2] / "services" / "account"
    install = (root / "install.ps1").read_text(encoding="utf-8")
    remove = (root / "remove.ps1").read_text(encoding="utf-8")
    backup = (root / "backup.ps1").read_text(encoding="utf-8")
    disable = (root / "disable.ps1").read_text(encoding="utf-8")
    assert "Administrators" in install
    assert "must not be an administrator" in install
    assert "must be a member of Users" in install
    assert "CreateProfile" in install
    assert "NTUSER.DAT" in install
    assert "C:\\Users\\ZenolithAI" in install
    assert r"\ZenolithAI\Backend" in install
    assert r"\ZenolithAI\Scheduler" in install
    assert r"\ZenolithAI\Frontend" in install
    assert r"\ZenolithAI\Tray" in install
    assert "<LogonType>Password</LogonType>" in install
    assert 'Register-BackgroundTask "Backend"' in install
    assert 'Register-BackgroundTask "Scheduler"' in install
    assert 'Register-BackgroundTask "Frontend"' in install
    assert "<RunLevel>LeastPrivilege</RunLevel>" in install
    assert "SeBatchLogonRight" in install
    assert "0x00000800 | 0x00000010" in install
    assert "0x00000800 | 0x00000008" not in install
    assert "Write-Host $password" not in install
    assert "/IT" not in install
    assert "LockWorkStation" not in install
    assert "tsdiscon" not in install.lower()
    assert r"\ZenolithAI\Scheduler" in disable
    assert r"\ZenolithAI\Frontend" in remove
    launchers = (root / "run-backend.cmd").read_text(encoding="utf-8")
    launchers += (root / "run-scheduler.cmd").read_text(encoding="utf-8")
    launchers += (root / "run-frontend.cmd").read_text(encoding="utf-8")
    assert "ZENOLITH_SESSION=background" in launchers
    assert "tray.py" not in launchers
    assert "C:\\Users\\ZenolithAI" in remove
    assert "Refusing to delete" in remove
    assert "C:\\Users\\Daelia" not in remove
    assert "Refusing to back up" in backup
    assert "DISABLE" in disable


def test_installer_fields_fit_windows_limits():
    install = (Path(__file__).resolve().parents[2] / "services" / "account" / "install.ps1").read_text(encoding="utf-8")
    descriptions = re.findall(r'-Description "([^"]*)"', install)
    assert descriptions
    assert all(len(text) <= 48 for text in descriptions)
    assert "ZenolithAI local companion standard user" in descriptions
    assert len("ZenolithAI local companion standard user") == 40

    account = re.search(r'(?m)^\$Account = "([^"]*)"', install).group(1)
    assert 1 <= len(account) <= 20
    assert not any(char in '"/\\[]:;|=,+*?<>@' for char in account)
    assert account not in {".", ".."}

    password_bytes = int(re.search(r"New-Object byte\[\] (\d+)", install).group(1))
    password_length = ((password_bytes + 2) // 3) * 4
    assert password_length <= 127

    profile = re.search(r'(?m)^\$AccountProfile = "([^"]*)"', install).group(1)
    assert len(profile) < 260
    assert profile == r"C:\Users\ZenolithAI"

    task_names = re.findall(r'\\ZenolithAI\\[A-Za-z]+', install)
    assert task_names
    assert all(len(name) <= 238 for name in task_names)


def test_installer_can_resume_a_partial_run():
    install = (Path(__file__).resolve().parents[2] / "services" / "account" / "install.ps1").read_text(encoding="utf-8")
    assert "Set-LocalUser" in install
    assert "-Description \"ZenolithAI local companion standard user\"" in install.split("else {", 1)[1]
    assert "Test-Path -LiteralPath $profileKey" in install
    assert "0x800700B7" in install
    assert "Test-Path -LiteralPath $tokenPath" in install
    assert "New-Item -ItemType Directory -Force" in install
    assert "schtasks /Create /TN" in install and " /F " in install


def test_world_acl_is_detected():
    private = r"C:\ProgramData\ZenolithAI\api.token NT AUTHORITY\SYSTEM:(R)"
    world = r"C:\ProgramData\ZenolithAI\api.token BUILTIN\Users:(R)"
    assert acl_allows_world(private) is False
    assert acl_allows_world(world) is True


def test_sensitive_launch_waits_and_tray_runs_it(tmp_path):
    import hashlib

    from app.desktop_key import register_desktop_key_hash
    from tests.conftest import outside_quiet_hours

    conn = connect(tmp_path / "launch.db")
    outside_quiet_hours(conn)
    register_desktop_key_hash(conn, hashlib.sha256(b"desktop-test-key").hexdigest())
    program = tmp_path / "tool.exe"
    program.write_bytes(b"")
    conn.execute(
        "INSERT INTO launch_allowlist (name, kind, spec, sensitive, elevated, enabled) VALUES (?,?,?,?,?,1)",
        ("Tool", "argv", json.dumps([str(program)]), 1, 0),
    )
    conn.commit()
    allow_id = conn.execute("SELECT id FROM launch_allowlist WHERE name = 'Tool'").fetchone()["id"]
    waiting = launch_target(conn, allow_id, source="api", confirmed=False)
    assert waiting["status"] == "needs_confirmation"
    spawned = []

    def dialog(item):
        return True

    process_once(
        conn,
        dialog,
        desktop_key="desktop-test-key",
        spawn=lambda argv, elevated=False: spawned.append((argv, elevated)),
        open_browser=lambda url, profile: None,
        speak=lambda text: None,
        notify=lambda title, body: None,
    )
    assert spawned == [([str(program)], False)]
    assert "launch" in " ".join(row["action"] for row in conn.execute("SELECT action FROM action_log"))
    conn.close()


def test_game_focus_holds_desktop_commands_until_wake(tmp_path):
    from app.desktop import enqueue
    from app.runtime import enter_game_focus, wake

    from tests.conftest import outside_quiet_hours

    conn = connect(tmp_path / "desk.db")
    outside_quiet_hours(conn)
    enqueue(conn, "speak", {"text": "hello", "name": "speak"})
    enqueue(conn, "open_ui", {"url": "http://127.0.0.1:5173", "profile": str(tmp_path), "name": "Open Zenolith"})
    enqueue(conn, "notify", {"title": "Zenolith", "body": "now", "urgent": True, "name": "notify"})
    enter_game_focus(conn, source="test")
    spoken = []
    opened = []
    notified = []
    handlers = dict(
        spawn=lambda argv, elevated=False: None,
        open_browser=lambda url, profile: opened.append(url),
        speak=lambda text: spoken.append(text),
        notify=lambda title, body: notified.append(body),
    )
    held = process_once(conn, lambda item: True, **handlers)
    assert spoken == []
    assert opened == []
    assert notified == ["now"]
    assert any(item.get("status") == "paused" for item in held)
    pending = conn.execute("SELECT COUNT(*) AS n FROM desktop_commands WHERE status = 'pending'").fetchone()["n"]
    assert pending == 2
    wake(conn, reason="test")
    process_once(conn, lambda item: True, **handlers)
    assert spoken == ["hello"]
    assert opened == ["http://127.0.0.1:5173"]
    conn.close()


def test_quiet_hours_hold_desktop_commands(tmp_path):
    from app.desktop import enqueue
    from app.runtime import enter_quiet, wake

    from tests.conftest import outside_quiet_hours

    conn = connect(tmp_path / "quiet-desk.db")
    outside_quiet_hours(conn)
    enqueue(conn, "speak", {"text": "hello", "name": "speak"})
    enter_quiet(conn)
    spoken = []
    held = process_once(
        conn,
        lambda item: True,
        spawn=lambda argv, elevated=False: None,
        open_browser=lambda url, profile: None,
        speak=lambda text: spoken.append(text),
        notify=lambda title, body: None,
    )
    assert spoken == []
    assert any(item.get("detail") == "Quiet hours are holding desktop commands." for item in held)
    wake(conn, reason="test")
    process_once(
        conn,
        lambda item: True,
        spawn=lambda argv, elevated=False: None,
        open_browser=lambda url, profile: None,
        speak=lambda text: spoken.append(text),
        notify=lambda title, body: None,
    )
    assert spoken == ["hello"]
    conn.close()


def test_asleep_tray_waits_on_speech_listening_and_launches(client, tmp_path):
    from app.db import connect
    from app.desktop import enqueue
    from app.runtime import set_presence
    from tests.conftest import outside_quiet_hours

    outside_quiet_hours(connect(tmp_path / "zenolith.db"))
    assert client.post("/api/voice/speak", json={"text": "good night"}).status_code == 200
    assert client.post("/api/voice/listen").status_code == 200
    conn = connect(tmp_path / "zenolith.db")
    try:
        enqueue(conn, "launch", {"allowlist_id": 1, "argv": ["tool.exe"], "name": "tool"})
        enqueue(conn, "notify", {"title": "Zenolith", "body": "wake", "urgent": True, "name": "notify"})
        set_presence(conn, "sleeping")
    finally:
        conn.close()
    held = client.get("/api/tray/pending").json()
    assert [item["kind"] for item in held["commands"]] == ["notify"]
    assert held["confirmations"] == []
    conn = connect(tmp_path / "zenolith.db")
    try:
        waiting = [row["kind"] for row in conn.execute(
            "SELECT kind FROM desktop_commands WHERE status = 'pending' ORDER BY id"
        ).fetchall()]
        set_presence(conn, "home-active")
    finally:
        conn.close()
    assert waiting == ["speak", "listen", "launch", "notify"]
    released = client.get("/api/tray/pending").json()
    assert [item["kind"] for item in released["commands"]] == ["speak", "listen", "launch", "notify"]


def test_being_away_holds_desktop_commands_until_home(tmp_path):
    from app.desktop import enqueue
    from app.runtime import set_presence

    from tests.conftest import outside_quiet_hours

    conn = connect(tmp_path / "away-desk.db")
    outside_quiet_hours(conn)
    enqueue(conn, "speak", {"text": "hello", "name": "speak"})
    set_presence(conn, "at-work")
    spoken = []
    handlers = dict(
        spawn=lambda argv, elevated=False: None,
        open_browser=lambda url, profile: None,
        speak=lambda text: spoken.append(text),
        notify=lambda title, body: None,
    )
    held = process_once(conn, lambda item: True, **handlers)
    assert spoken == []
    assert any("at-work" in item.get("detail", "") for item in held)
    set_presence(conn, "home-active")
    process_once(conn, lambda item: True, **handlers)
    assert spoken == ["hello"]
    conn.close()


def test_denied_confirmation_does_not_launch(tmp_path):
    from tests.conftest import outside_quiet_hours

    conn = connect(tmp_path / "deny.db")
    outside_quiet_hours(conn)
    program = tmp_path / "tool.exe"
    program.write_bytes(b"")
    conn.execute(
        "INSERT INTO launch_allowlist (name, kind, spec, sensitive, elevated, enabled) VALUES (?,?,?,?,?,1)",
        ("Tool", "argv", json.dumps([str(program)]), 1, 1),
    )
    conn.commit()
    allow_id = conn.execute("SELECT id FROM launch_allowlist WHERE name = 'Tool'").fetchone()["id"]
    launch_target(conn, allow_id, source="api", confirmed=False)
    spawned = []
    process_once(
        conn,
        lambda item: False,
        spawn=lambda argv, elevated=False: spawned.append(argv),
        open_browser=lambda url, profile: None,
        speak=lambda text: None,
        notify=lambda title, body: None,
    )
    assert spawned == []
    denied = conn.execute("SELECT result FROM action_log WHERE result = 'denied'").fetchall()
    assert denied
    conn.close()


def test_mismatched_argv_is_refused():
    caught = []

    def spawn(argv, elevated=False):
        caught.append(argv)

    try:
        perform(
            "launch",
            {"allowlist_id": 1, "argv": ["C:\\nope.exe"], "elevated": False, "confirmed": True},
            [{"id": 1, "spec": json.dumps(["C:\\real.exe"]), "elevated": False, "enabled": True}],
            spawn=spawn,
            open_browser=lambda url, profile: None,
            speak=lambda text: None,
            notify=lambda title, body: None,
        )
    except RuntimeError as exc:
        assert "do not match" in str(exc)
    else:
        raise AssertionError("mismatched launch ran")
    assert caught == []


def test_open_ui_uses_the_separate_browser_profile(tmp_path, monkeypatch):
    profile = tmp_path / "browser-profile"
    monkeypatch.setenv("ZENOLITH_BROWSER_PROFILE", str(profile))
    from tests.conftest import outside_quiet_hours

    conn = connect(tmp_path / "ui.db")
    outside_quiet_hours(conn)
    from app.launcher import launch_target as launch

    queued = launch(conn, "open_ui", source="api", confirmed=True)
    assert queued["status"] == "queued"
    opened = {}

    def open_browser(url, path):
        opened["url"] = url
        opened["path"] = path

    process_once(
        conn,
        lambda item: False,
        spawn=lambda argv, elevated=False: None,
        open_browser=open_browser,
        speak=lambda text: None,
        notify=lambda title, body: None,
    )
    assert opened["url"].endswith(":5173")
    assert opened["path"] == str(profile)
    conn.close()


def test_reviewed_setup_prints_the_plan_and_refuses_to_apply():
    import subprocess

    script = Path(__file__).resolve().parents[2] / "services" / "account" / "setup-reviewed.ps1"
    text = script.read_text(encoding="utf-8")
    for forbidden in ("New-LocalUser", "icacls", "schtasks", "Register-ScheduledTask"):
        assert forbidden not in text
    plan = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert plan.returncode == 0
    assert r"C:\Users\ZenolithAI" in plan.stdout
    assert "Nothing is applied" in plan.stdout
    assert "No Switch User" in plan.stdout
    apply = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-Apply"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert apply.returncode != 0
    dry = Path(__file__).resolve().parents[2] / "services" / "account" / "permissions-dry-run.ps1"
    printed = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(dry)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert printed.returncode == 0
    assert "Nothing is applied" in printed.stdout
    assert r"C:\Users\ZenolithAI" in printed.stdout
    assert "REFUSED. Do not add ZenolithAI to Administrators." in printed.stdout
    assert "REFUSED. Do not set AutoAdminLogon" in printed.stdout
    assert "KEPT. ZenolithAI:(OI)(CI)(F)" in printed.stdout
    assert "STEP 4 is held." in printed.stdout
    refused = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(dry), "-Apply"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert refused.returncode != 0
