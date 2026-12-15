import sys
from pathlib import Path

from app.db import connect
from app.guard import Guard, Spec, apply_commands, service_specs
from app.home import zenolith_home


def test_service_commands_are_separate_and_local():
    root = Path(__file__).resolve().parents[2]
    specs = service_specs(sys.executable, root)
    names = [spec.name for spec in specs]
    assert names == ["backend", "frontend", "scheduler"]
    backend = specs[0].args
    assert "127.0.0.1" in backend
    assert "0.0.0.0" not in backend
    assert any("frontend_server.py" in arg for arg in specs[1].args)
    assert any("worker.py" in arg for arg in specs[2].args)


def test_guard_starts_and_restarts(tmp_path):
    events = []
    spec = Spec("sleeper", [sys.executable, "-c", "import time; time.sleep(30)"], str(tmp_path))
    guard = Guard([spec], lambda name, event, detail: events.append((name, event)), health_grace=0)
    guard.start_all()
    try:
        assert guard.procs["sleeper"].poll() is None
        guard.procs["sleeper"].kill()
        guard.procs["sleeper"].wait(timeout=5)
        restarted = guard.reconcile()
        assert restarted == ["sleeper"]
        assert guard.restarts["sleeper"] == 1
        assert guard.procs["sleeper"].poll() is None
        assert any(event == "restarted" for _, event in events)
    finally:
        guard.stop_all()


def test_service_restart_waits_for_the_tray(client, monkeypatch, tmp_path):
    import hashlib

    from app.db import connect
    from app.desktop_key import register_desktop_key_hash

    monkeypatch.setenv("ZENOLITH_PHONE_TOKEN", "phone-token")
    assert client.post(
        "/api/services/backend/restart",
        headers={"Authorization": "Bearer phone-token"},
    ).status_code == 403
    waiting = client.post("/api/services/backend/restart").json()
    assert waiting["status"] == "needs_confirmation"
    conn = connect(tmp_path / "zenolith.db")
    try:
        register_desktop_key_hash(conn, hashlib.sha256(b"desktop-test-key").hexdigest())
        assert conn.execute("SELECT COUNT(*) AS n FROM service_commands").fetchone()["n"] == 0
        approved = client.post(
            f"/api/confirmations/{waiting['confirmation_id']}/approve",
            headers={"X-Zenolith-Desktop-Key": "desktop-test-key"},
        ).json()
        assert approved["status"] == "queued"
        row = conn.execute("SELECT target, status FROM service_commands").fetchone()
        assert row["target"] == "backend"
        assert row["status"] == "pending"
    finally:
        conn.close()


def test_service_restart_needs_the_desktop_key(tmp_path):
    import hashlib

    from app.desktop_key import DesktopKeyRequired, register_desktop_key_hash
    from app.launcher import approve_confirmation

    conn = connect(tmp_path / "restart-key.db")
    secret = "desktop-test-key"
    other = "other-desktop-key"
    register_desktop_key_hash(conn, hashlib.sha256(secret.encode("utf-8")).hexdigest())
    cur = conn.execute(
        "INSERT INTO confirmations (created_at, action, target, detail, status) VALUES (?,?,?,?,?)",
        ("now", "service.restart", "backend", "", "pending"),
    )
    conn.commit()
    confirmation_id = int(cur.lastrowid)

    def command_rows():
        return conn.execute("SELECT id, command, target, status FROM service_commands").fetchall()

    assert command_rows() == []
    hidden = []
    for presented in (None, other):
        try:
            approve_confirmation(conn, confirmation_id, desktop_key=presented)
        except DesktopKeyRequired as exc:
            text = str(exc)
            hidden.append(secret not in text and other not in text)
        else:
            hidden.append(False)
        assert command_rows() == []
        status = conn.execute(
            "SELECT status FROM confirmations WHERE id = ?",
            (confirmation_id,),
        ).fetchone()["status"]
        assert status == "pending"
    assert hidden == [True, True]

    approved = approve_confirmation(conn, confirmation_id, desktop_key=secret)
    rows = command_rows()
    assert len(rows) == 1
    assert rows[0]["command"] == "restart"
    assert rows[0]["target"] == "backend"
    assert rows[0]["status"] == "pending"
    assert approved["status"] == "queued"
    assert approved["target"] == "backend"
    stored = conn.execute(
        "SELECT status FROM confirmations WHERE id = ?",
        (confirmation_id,),
    ).fetchone()
    assert stored["status"] == "approved"
    conn.close()


def test_wake_approval_needs_the_desktop_key(tmp_path, monkeypatch):
    import hashlib

    from app.desktop_key import DesktopKeyRequired, register_desktop_key_hash
    from app.launcher import approve_confirmation

    conn = connect(tmp_path / "wake-key.db")
    secret = "desktop-test-key"
    other = "other-desktop-key"
    register_desktop_key_hash(conn, hashlib.sha256(secret.encode("utf-8")).hexdigest())
    cur = conn.execute(
        "INSERT INTO confirmations (created_at, action, target, detail, status) VALUES (?,?,?,?,?)",
        ("now", "wake", "aa:bb:cc:dd:ee:ff", "Send a Wake-on-LAN magic packet to the stored adapter.", "pending"),
    )
    conn.commit()
    confirmation_id = int(cur.lastrowid)
    calls = []
    accept = {"ready": False}

    def patched_send(*_args, **_kwargs):
        calls.append(1)
        if not accept["ready"]:
            raise AssertionError("send_configured_wake was called")
        return {"mac": "aa:bb:cc:dd:ee:ff", "bytes": 102}

    monkeypatch.setattr("app.power.send_configured_wake", patched_send)

    def pending_status():
        return conn.execute(
            "SELECT status FROM confirmations WHERE id = ?",
            (confirmation_id,),
        ).fetchone()["status"]

    hidden = []
    for presented in (None, other):
        try:
            approve_confirmation(conn, confirmation_id, desktop_key=presented)
        except DesktopKeyRequired as exc:
            text = str(exc)
            hidden.append(secret not in text and other not in text)
        else:
            hidden.append(False)
        assert calls == []
        assert pending_status() == "pending"
    assert hidden == [True, True]

    accept["ready"] = True
    approved = approve_confirmation(conn, confirmation_id, desktop_key=secret)
    assert len(calls) == 1
    assert approved["ok"] is True
    assert approved["mac"] == "aa:bb:cc:dd:ee:ff"
    assert pending_status() == "approved"
    conn.close()
    conn = connect(tmp_path / "svc.db")
    spec = Spec("backend", [sys.executable, "-c", "import time; time.sleep(30)"], str(tmp_path))
    guard = Guard([spec], lambda *args: None, health_grace=0)
    guard.start_all()
    try:
        conn.execute(
            "INSERT INTO service_commands (created_at, command, target, status, detail) VALUES (?,?,?,?,?)",
            ("now", "restart", "backend", "pending", ""),
        )
        conn.commit()
        assert apply_commands(conn, guard) == ["backend"]
        status = conn.execute("SELECT status FROM service_commands").fetchone()["status"]
        assert status == "done"
        assert guard.procs["backend"].poll() is None
    finally:
        guard.stop_all()
        conn.close()


def test_wake_address_save_needs_the_desktop_key(client, monkeypatch, tmp_path):
    import hashlib

    from app.desktop_key import DesktopKeyRequired, register_desktop_key_hash
    from app.power import get_setting, store_wake_address

    monkeypatch.setenv("ZENOLITH_PHONE_TOKEN", "phone-token")
    secret = "desktop-test-key"
    other = "other-desktop-key"
    mac = "AA:BB:CC:DD:EE:FF"
    replacement = "00:11:22:33:44:55"

    def reject_send(*_args, **_kwargs):
        raise AssertionError("send_configured_wake was called")

    def reject_broadcast(*_args, **_kwargs):
        raise AssertionError("a wake socket was opened")

    monkeypatch.setattr("app.power.send_configured_wake", reject_send)
    monkeypatch.setattr("app.power._broadcast", reject_broadcast)
    conn = connect(tmp_path / "zenolith.db")
    try:
        register_desktop_key_hash(conn, hashlib.sha256(secret.encode("utf-8")).hexdigest())

        def stored() -> str:
            return get_setting(conn, "wol_mac")

        assert stored() == ""
        hidden = []
        for presented in (None, other):
            try:
                store_wake_address(conn, mac, confirm=True, desktop_key=presented)
            except DesktopKeyRequired as exc:
                text = str(exc)
                hidden.append(secret not in text and other not in text)
            else:
                hidden.append(False)
            assert stored() == ""
        assert hidden == [True, True]

        for headers in ({}, {"X-Zenolith-Desktop-Key": other}):
            refused = client.post("/api/power/mac", headers=headers, json={"mac": mac, "confirm": True})
            assert refused.status_code == 403
            assert secret not in refused.text
            assert other not in refused.text
            assert stored() == ""

        phone = {
            "Authorization": "Bearer phone-token",
            "X-Zenolith-Desktop-Key": secret,
        }
        phone_save = client.post("/api/power/mac", headers=phone, json={"mac": mac, "confirm": True})
        assert phone_save.status_code == 403
        assert secret not in phone_save.text
        assert stored() == ""

        unconfirmed = client.post(
            "/api/power/mac",
            headers={"X-Zenolith-Desktop-Key": secret},
            json={"mac": mac, "confirm": False},
        )
        assert unconfirmed.status_code == 422
        assert secret not in unconfirmed.text
        assert stored() == ""

        saved = client.post(
            "/api/power/mac",
            headers={"X-Zenolith-Desktop-Key": secret},
            json={"mac": mac, "confirm": True},
        )
        assert saved.status_code == 200
        assert saved.json()["ok"] is True
        assert secret not in saved.text
        assert stored() == mac

        try:
            store_wake_address(conn, replacement, confirm=True, desktop_key=other)
        except DesktopKeyRequired as exc:
            assert secret not in str(exc)
            assert other not in str(exc)
        else:
            raise AssertionError("a wrong desktop key stored a wake address")
        assert stored() == mac

        replaced = client.post(
            "/api/power/mac",
            headers={"X-Zenolith-Desktop-Key": other},
            json={"mac": replacement, "confirm": True},
        )
        assert replaced.status_code == 403
        assert secret not in replaced.text
        assert other not in replaced.text
        assert stored() == mac

        phone_replace = client.post(
            "/api/power/mac",
            headers=phone,
            json={"mac": replacement, "confirm": True},
        )
        assert phone_replace.status_code == 403
        assert secret not in phone_replace.text
        assert stored() == mac
    finally:
        conn.close()


def test_frontend_server_starts(tmp_path):
    import socket
    import subprocess
    import urllib.request

    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("zenolith-ui", encoding="utf-8")
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    script = Path(__file__).resolve().parents[2] / "services" / "frontend_server.py"
    proc = subprocess.Popen(
        [sys.executable, str(script), "--dist", str(dist), "--port", str(port), "--api", "http://127.0.0.1:9"],
    )
    try:
        page = ""
        for _ in range(20):
            try:
                page = urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=1).read().decode()
                break
            except Exception:
                import time

                time.sleep(0.15)
        assert page == "zenolith-ui"
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def test_approved_folder_gate(tmp_path, monkeypatch):
    from app.policy import PolicyDenied, list_dir

    home = zenolith_home()
    inside = home / "notes"
    inside.mkdir()
    (inside / "song.txt").write_text("verse", encoding="utf-8")
    assert list_dir(inside)["entries"][0]["name"] == "song.txt"
    outside = tmp_path.parent / f"outside-{tmp_path.name}"
    outside.mkdir(exist_ok=True)
    try:
        list_dir(outside)
    except PolicyDenied as exc:
        assert "approved" in exc.reason
    else:
        raise AssertionError("unapproved folder was listed")
    finally:
        outside.rmdir()


def test_api_requires_token(tmp_path):
    from fastapi.testclient import TestClient

    from app.main import create_app

    raw = TestClient(create_app(tmp_path / "locked.db"))
    assert raw.get("/api/status").status_code == 401
    allowed = raw.get("/api/status", headers={"Authorization": "Bearer test-token"})
    assert allowed.status_code == 200
    assert allowed.json()["local"] is True


def _body_hides(response, *secrets: str) -> None:
    body = response.text
    if any(secret and secret in body for secret in secrets):
        raise AssertionError("the response included a desktop key")


def test_replacing_a_desktop_key_needs_the_current_key(client, monkeypatch, tmp_path):
    import hashlib

    from app.power import get_setting

    monkeypatch.setenv("ZENOLITH_PHONE_TOKEN", "phone-token")
    key_file = tmp_path / "desktop-key"
    monkeypatch.setenv("ZENOLITH_DESKTOP_KEY_FILE", str(key_file))
    current = "desktop-test-key"
    replacement = "other-desktop-key"
    digest_a = hashlib.sha256(current.encode("utf-8")).hexdigest()
    digest_b = hashlib.sha256(replacement.encode("utf-8")).hexdigest()

    first = client.post("/api/tray/desktop-key", json={"sha256": digest_a})
    if first.status_code != 200 or first.json() != {"ok": True}:
        raise AssertionError("the first desktop key registration failed")
    _body_hides(first, current, replacement)

    conn = connect(tmp_path / "zenolith.db")
    try:
        def stored() -> str:
            return get_setting(conn, "tray.desktop_key_sha256")

        if stored() != digest_a:
            raise AssertionError("the first desktop key hash was not stored")

        missing = client.post("/api/tray/desktop-key", json={"sha256": digest_b})
        if missing.status_code != 403:
            raise AssertionError("a missing desktop key replaced the stored hash")
        _body_hides(missing, current, replacement)
        if stored() != digest_a:
            raise AssertionError("a missing desktop key replaced the stored hash")

        wrong = client.post(
            "/api/tray/desktop-key",
            headers={"X-Zenolith-Desktop-Key": replacement},
            json={"sha256": digest_b},
        )
        if wrong.status_code != 403:
            raise AssertionError("a wrong desktop key replaced the stored hash")
        _body_hides(wrong, current, replacement)
        if stored() != digest_a:
            raise AssertionError("a wrong desktop key replaced the stored hash")

        phone = client.post(
            "/api/tray/desktop-key",
            headers={
                "Authorization": "Bearer phone-token",
                "X-Zenolith-Desktop-Key": current,
            },
            json={"sha256": digest_b},
        )
        if phone.status_code != 403:
            raise AssertionError("the phone token replaced the stored hash")
        _body_hides(phone, current, replacement)
        if stored() != digest_a:
            raise AssertionError("the phone token replaced the stored hash")

        changed = client.post(
            "/api/tray/desktop-key",
            headers={"X-Zenolith-Desktop-Key": current},
            json={"sha256": digest_b},
        )
        if changed.status_code != 200 or changed.json() != {"ok": True}:
            raise AssertionError("the current desktop key did not replace the stored hash")
        _body_hides(changed, current, replacement)
        if stored() != digest_b:
            raise AssertionError("the current desktop key did not replace the stored hash")

        raw = (tmp_path / "zenolith.db").read_bytes()
        if current.encode("utf-8") in raw or replacement.encode("utf-8") in raw:
            raise AssertionError("the database stored a raw desktop key")
    finally:
        conn.close()

    marker = "xqdeskkeymarker"
    key_file.write_text(marker + "\n", encoding="utf-8")
    refused = client.post("/api/files/read", json={"path": str(key_file)})
    if refused.status_code != 403 or "stays closed" not in refused.text or marker in refused.text:
        raise AssertionError("file read returned the desktop key file")
    searched = client.post("/api/files/search", json={"query": str(key_file)})
    if searched.status_code != 403 or "stays closed" not in searched.text or marker in searched.text:
        raise AssertionError("file search returned the desktop key file")
    listing = client.post("/api/files/list", json={"path": str(key_file.parent)})
    if listing.status_code != 200:
        raise AssertionError("the desktop key folder listing failed")
    names = [item.get("name") for item in listing.json().get("entries") or []]
    if key_file.name in names:
        raise AssertionError("file list returned the desktop key file")
    written = client.post("/api/files/write", json={"path": str(key_file), "text": "overwrite"})
    if (
        written.status_code != 403
        or "stays closed" not in written.text
        or marker not in key_file.read_text(encoding="utf-8")
    ):
        raise AssertionError("file write changed the desktop key file")

    note = tmp_path / "store" / "workspace" / "lamp.txt"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text("lampwick stays lit\n", encoding="utf-8")
    held = note.parent / "held-key.txt"
    held.write_text(marker + "\n", encoding="utf-8")
    monkeypatch.setenv("ZENOLITH_DESKTOP_KEY_FILE", str(held))
    index = tmp_path / "store" / "indexes" / "own-files.json"
    if index.exists():
        index.unlink()
    listed = client.post("/api/files/search", json={"query": "lampwick"})
    if listed.status_code != 200 or "lamp.txt" not in listed.text or marker in listed.text:
        raise AssertionError("file search returned the desktop key file")
    hidden = client.post("/api/files/read", json={"path": str(held)})
    if hidden.status_code != 403 or marker in hidden.text:
        raise AssertionError("file read returned the desktop key file")


def test_tray_restart_reuses_the_desktop_key(monkeypatch, tmp_path):
    import hashlib
    import importlib.util
    import os
    import subprocess

    key_file = tmp_path / "desktop-key"
    monkeypatch.setenv("ZENOLITH_DESKTOP_KEY_FILE", str(key_file))
    module_path = Path(__file__).resolve().parents[2] / "services" / "tray.py"
    spec = importlib.util.spec_from_file_location("zenolith_tray_key_restart", module_path)
    tray = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tray)
    tray._DESKTOP_KEY = ""
    first = tray.desktop_key()
    tray._DESKTOP_KEY = ""
    second = tray.desktop_key()
    if not first or first != second:
        raise AssertionError("a tray restart generated a new desktop key")
    loaded = key_file.read_text(encoding="utf-8").strip() if key_file.is_file() else ""
    if loaded != first:
        raise AssertionError("the tray did not persist its desktop key")
    try:
        key_file.resolve().relative_to(tmp_path.resolve())
    except ValueError:
        raise AssertionError("the tray key file left the temporary directory") from None
    repo = Path(__file__).resolve().parents[2]
    from app.vault import store_root

    for root, label in ((repo, "project"), (store_root(), "Zenolith store")):
        try:
            key_file.resolve().relative_to(root.resolve())
        except ValueError:
            continue
        raise AssertionError(f"the desktop key file is inside the {label}")
    code = (
        "import hashlib, importlib.util, sys\n"
        "from pathlib import Path\n"
        f"path = Path({str(module_path)!r})\n"
        "spec = importlib.util.spec_from_file_location('zenolith_tray_child', path)\n"
        "tray = importlib.util.module_from_spec(spec)\n"
        "spec.loader.exec_module(tray)\n"
        "sys.stdout.write(hashlib.sha256(tray.desktop_key().encode('utf-8')).hexdigest())\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=30,
        cwd=str(tmp_path),
        env=os.environ.copy(),
        check=False,
    )
    digest = hashlib.sha256(first.encode("utf-8")).hexdigest()
    if proc.returncode != 0 or proc.stdout.strip() != digest:
        raise AssertionError("a tray restart generated a new desktop key")
    seen = {}

    def capture(method, path, payload=None, *, present_desktop_key=False):
        blob = "" if payload is None else str(payload)
        digest_ok = (
            isinstance(payload, dict)
            and payload.get("sha256") == hashlib.sha256(first.encode("utf-8")).hexdigest()
        )
        seen["ok"] = (
            method == "POST"
            and path == "/api/tray/desktop-key"
            and present_desktop_key
            and digest_ok
            and first not in blob
        )
        return {"ok": True}

    tray._request = capture
    tray.register_desktop_key()
    if not seen.get("ok"):
        raise AssertionError("the tray did not register the persisted desktop key")


def test_unset_desktop_key_env_leaves_the_profile_file_uncreated(monkeypatch, tmp_path):
    local = tmp_path / "Local"
    local.mkdir()
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setenv("ZENOLITH_HOME", str(local / "ZenolithAI"))
    monkeypatch.delenv("ZENOLITH_DESKTOP_KEY_FILE", raising=False)
    from app.desktop_key import desktop_key_path

    if desktop_key_path() is not None:
        raise AssertionError("an unset desktop key path used a profile location during tests")
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    chosen = desktop_key_path()
    if chosen is None or chosen.exists() or (local / "Zenolith").exists():
        raise AssertionError("resolving the desktop key path created a file")
    from app.vault import store_root

    store = store_root().resolve(strict=False)
    try:
        chosen.resolve(strict=False).relative_to(local.resolve(strict=False))
    except ValueError:
        raise AssertionError("the desktop key path is outside LocalAppData") from None
    try:
        chosen.resolve(strict=False).relative_to(store)
    except ValueError:
        outside_store = True
    else:
        outside_store = False
    if not outside_store:
        raise AssertionError("the desktop key path is inside the Zenolith store")
    repo = Path(__file__).resolve().parents[2]
    try:
        chosen.resolve(strict=False).relative_to(repo.resolve(strict=False))
    except ValueError:
        outside_repo = True
    else:
        outside_repo = False
    if not outside_repo:
        raise AssertionError("the desktop key path is inside the project")
    if chosen.name != "desktop-key" or chosen.parent.name != "Zenolith":
        raise AssertionError("the desktop key folder name was unexpected")
