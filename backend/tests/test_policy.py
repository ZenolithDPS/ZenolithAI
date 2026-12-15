from pathlib import Path

import pytest

from app.policy import PolicyDenied, list_dir, read_text, write_own_text


def test_reads_a_text_file(tmp_path: Path):
    target = tmp_path / "notes.txt"
    target.write_text("local note", encoding="utf-8")
    assert read_text(target)["text"] == "local note"
    listing = list_dir(tmp_path)
    assert any(entry["name"] == "notes.txt" for entry in listing["entries"])


def test_system32_is_closed():
    with pytest.raises(PolicyDenied):
        list_dir(Path(r"C:\Windows\System32"))


def test_secret_name_is_closed(tmp_path: Path):
    secret = tmp_path / ".env"
    secret.write_text("TOKEN=nope", encoding="utf-8")
    with pytest.raises(PolicyDenied):
        read_text(secret)


def test_other_user_profile_is_closed():
    with pytest.raises(PolicyDenied):
        read_text(Path(r"C:\Users\NotARealZenolithUser\notes.txt"))


def test_edits_its_own_working_file_and_proposes_a_protected_one(tmp_path: Path):
    note = tmp_path / "store" / "workspace" / "note.txt"
    written = write_own_text(note, "porch light")
    assert written["written"] is True
    assert written["proposed"] is False
    assert note.read_text(encoding="utf-8") == "porch light"
    locked = tmp_path / "store" / "identity" / "values-and-boundaries.md"
    proposed = write_own_text(locked, "rewritten")
    assert proposed["written"] is False
    assert proposed["proposed"] is True
    assert not locked.exists() or "rewritten" not in locked.read_text(encoding="utf-8")


def test_approved_folder_list_needs_the_desktop_key(client, monkeypatch, tmp_path: Path):
    import hashlib

    from app.db import connect
    from app.desktop_key import DesktopKeyRequired, register_desktop_key_hash
    from app.policy import write_own_text

    monkeypatch.setenv("ZENOLITH_PHONE_TOKEN", "phone-token")
    secret = "desktop-test-key"
    other = "other-desktop-key"
    folder_file = tmp_path / "approved-folders.txt"
    original = str(tmp_path / "kept") + "\n"
    replacement = str(tmp_path / "clips") + "\n"
    folder_file.write_text(original, encoding="utf-8")
    conn = connect(tmp_path / "zenolith.db")
    try:
        register_desktop_key_hash(conn, hashlib.sha256(secret.encode("utf-8")).hexdigest())

        def stored() -> str:
            return folder_file.read_text(encoding="utf-8")

        hidden = []
        for presented in (None, other):
            try:
                write_own_text(folder_file, replacement, conn=conn, desktop_key=presented)
            except DesktopKeyRequired as exc:
                text = str(exc)
                hidden.append(secret not in text and other not in text)
            else:
                hidden.append(False)
            assert stored() == original
        assert hidden == [True, True]

        for headers in ({}, {"X-Zenolith-Desktop-Key": other}):
            refused = client.post(
                "/api/files/write",
                headers=headers,
                json={"path": str(folder_file), "text": replacement},
            )
            assert refused.status_code == 403
            assert secret not in refused.text
            assert other not in refused.text
            assert stored() == original

        chat = client.post(
            "/api/chat",
            headers={"X-Zenolith-Desktop-Key": other},
            json={"message": f"write own file {folder_file} :: {replacement.strip()}"},
        )
        assert chat.status_code == 200
        assert "approved folder list" in chat.text
        assert secret not in chat.text
        assert other not in chat.text
        assert stored() == original

        phone = {
            "Authorization": "Bearer phone-token",
            "X-Zenolith-Desktop-Key": secret,
        }
        phone_save = client.post(
            "/api/files/write",
            headers=phone,
            json={"path": str(folder_file), "text": replacement},
        )
        assert phone_save.status_code == 403
        assert secret not in phone_save.text
        assert stored() == original

        saved = client.post(
            "/api/files/write",
            headers={"X-Zenolith-Desktop-Key": secret},
            json={"path": str(folder_file), "text": replacement},
        )
        assert saved.status_code == 200
        assert saved.json()["written"] is True
        assert secret not in saved.text
        assert stored() == replacement

        replaced = client.post(
            "/api/files/write",
            headers={"X-Zenolith-Desktop-Key": other},
            json={"path": str(folder_file), "text": original},
        )
        assert replaced.status_code == 403
        assert secret not in replaced.text
        assert other not in replaced.text
        assert stored() == replacement
    finally:
        conn.close()


def test_own_file_edit_stays_inside_the_home(tmp_path: Path):
    with pytest.raises(PolicyDenied):
        write_own_text(Path(r"C:\Windows\System32\drivers\note.txt"), "no")
    with pytest.raises(PolicyDenied):
        write_own_text(tmp_path / "api.token", "secret")
    outside = Path(r"C:\Users\DaeliaCyberPunk\notes.txt")
    if outside.parent != tmp_path:
        with pytest.raises(PolicyDenied):
            write_own_text(outside, "no")
