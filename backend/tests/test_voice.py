from pathlib import Path

import pytest

from app.voice import clean_speech_text, synthesize


def test_speech_text_keeps_spoken_characters():
    assert "<" not in clean_speech_text("Hello <there>")
    assert clean_speech_text("Hello, Zenolith.") == "Hello, Zenolith."


def test_synthesize_puts_phrase_in_env_not_argv(monkeypatch, tmp_path):
    seen = {}

    def fake_run(argv, env, **kwargs):
        seen["argv"] = argv
        seen["env"] = env

        class Result:
            returncode = 0

        target = tmp_path / "out.wav"
        target.write_bytes(b"RIFF")
        return Result()

    monkeypatch.setattr("app.voice.subprocess.run", fake_run)
    wav = synthesize("remember the bridge", tmp_path / "out.wav")
    assert wav.is_file()
    assert "remember the bridge" not in " ".join(seen["argv"])
    assert seen["env"]["ZENOLITH_SAY"] == "remember the bridge"


def test_windows_speech_writes_a_wav(tmp_path):
    wav = synthesize("Hello from Zenolith.", tmp_path / "hello.wav")
    header = wav.read_bytes()[:4]
    assert header == b"RIFF"
    assert wav.stat().st_size > 44


def test_voice_scripts_stay_on_this_pc():
    from app.voice import _LISTEN, _SPEAK

    for script in (_LISTEN, _SPEAK):
        lowered = script.lower()
        assert "http://" not in lowered
        assert "https://" not in lowered
        assert "invoke-webrequest" not in lowered
        assert "invoke-restmethod" not in lowered
        assert "webclient" not in lowered
        assert "system.speech" in lowered


def test_missing_microphone_does_not_capture(monkeypatch):
    from app.voice import NO_MICROPHONE, listen

    monkeypatch.setattr("app.voice.microphone_available", lambda: False)

    def explode(*args, **kwargs):
        raise AssertionError("capture must stay closed")

    monkeypatch.setattr("app.voice.subprocess.run", explode)
    with pytest.raises(RuntimeError, match="No microphone is available on this PC") as caught:
        listen()
    assert str(caught.value) == NO_MICROPHONE


def test_unrecognized_audio_is_not_a_transcript(monkeypatch):
    from app.voice import listen

    monkeypatch.setattr("app.voice.microphone_available", lambda: True)

    def fake_run(argv, **kwargs):
        joined = " ".join(argv).lower()
        assert "http://" not in joined
        assert "https://" not in joined
        assert "system.speech" in joined

        class Result:
            returncode = 2
            stdout = "secret heard"
            stderr = ""

        return Result()

    monkeypatch.setattr("app.voice.subprocess.run", fake_run)
    with pytest.raises(RuntimeError, match="No speech was heard") as caught:
        listen()
    assert "secret heard" not in str(caught.value)


def test_listen_uses_the_local_speech_runtime(monkeypatch):
    from app.voice import listen

    monkeypatch.setattr("app.voice.microphone_available", lambda: True)
    seen = {}

    def fake_run(argv, **kwargs):
        seen["argv"] = list(argv)

        class Result:
            returncode = 0
            stdout = "lights off"
            stderr = ""

        return Result()

    monkeypatch.setattr("app.voice.subprocess.run", fake_run)
    assert listen() == "lights off"
    assert seen["argv"][:4] == ["powershell", "-NoProfile", "-NonInteractive", "-Command"]
    blob = seen["argv"][4].lower()
    assert "http://" not in blob
    assert "https://" not in blob
    assert "setinputtodefaultaudiodevice" in blob


def test_missing_speaker_does_not_play(monkeypatch, tmp_path):
    from app.voice import NO_SPEAKER, speak_on_device

    monkeypatch.setattr("app.voice.speaker_available", lambda: False)
    played = []

    def explode(*args, **kwargs):
        raise AssertionError("speech synthesis must stay idle")

    monkeypatch.setattr("app.voice.subprocess.run", explode)
    monkeypatch.setattr("app.voice.os.startfile", lambda path: played.append(path))
    dest = tmp_path / "out.wav"
    with pytest.raises(RuntimeError, match="No speaker is available on this PC") as caught:
        speak_on_device("remember the bridge", dest)
    assert str(caught.value) == NO_SPEAKER
    assert played == []
    assert not dest.exists()


def test_playback_stays_on_this_pc(monkeypatch, tmp_path):
    from app.voice import speak_on_device

    monkeypatch.setattr("app.voice.speaker_available", lambda: True)
    played = []

    def fake_run(argv, env, **kwargs):
        blob = " ".join(argv).lower()
        assert "http://" not in blob
        assert "https://" not in blob
        assert "system.speech" in blob
        assert "remember the porch" not in blob
        assert env["ZENOLITH_SAY"] == "remember the porch"
        target = Path(env["ZENOLITH_WAV"])
        target.write_bytes(b"RIFF" + b"\x00" * 60)

        class Result:
            returncode = 0
            stdout = ""
            stderr = ""

        return Result()

    monkeypatch.setattr("app.voice.subprocess.run", fake_run)
    monkeypatch.setattr("app.voice.os.startfile", lambda path: played.append(path))
    wav = speak_on_device("remember the porch", tmp_path / "porch.wav")
    assert played == [str(wav)]
    assert wav.is_file()
    assert "http" not in played[0].lower()


def test_tray_voice_fails_closed_and_typed_chat_still_answers(client, tmp_path, monkeypatch):
    from app.db import connect
    from app.tray_session import process_once
    from app.voice import listen, speak_on_device

    from tests.conftest import outside_quiet_hours

    outside_quiet_hours(connect(tmp_path / "zenolith.db"))
    monkeypatch.setattr("app.voice.microphone_available", lambda: False)
    monkeypatch.setattr("app.voice.speaker_available", lambda: False)

    def explode(*args, **kwargs):
        raise AssertionError("audio devices must stay closed")

    monkeypatch.setattr("app.voice.subprocess.run", explode)
    monkeypatch.setattr("app.voice.os.startfile", explode)

    listen_queued = client.post("/api/voice/listen").json()
    speak_queued = client.post("/api/voice/speak", json={"text": "hello from the speakers"}).json()
    before = client.get("/api/bootstrap").json()["messages"]
    conn = connect(tmp_path / "zenolith.db")
    try:
        process_once(
            conn,
            lambda item: False,
            spawn=lambda argv, elevated=False: None,
            open_browser=lambda url, profile: None,
            speak=speak_on_device,
            notify=lambda title, body: None,
            listen=listen,
        )
    finally:
        conn.close()

    heard = client.get(f"/api/voice/commands/{listen_queued['command_id']}").json()
    assert heard["status"] == "failed"
    assert heard["captured"] is False
    assert heard["played"] is False
    assert heard["applied"] is False
    assert "No microphone is available on this PC" in heard["text"]

    spoken = client.get(f"/api/voice/commands/{speak_queued['command_id']}").json()
    assert spoken["status"] == "failed"
    assert spoken["captured"] is False
    assert spoken["played"] is False
    assert spoken["applied"] is False
    assert "No speaker is available on this PC" in spoken["text"]
    assert client.get("/api/bootstrap").json()["messages"] == before

    chat = client.post("/api/chat", json={"message": "hello"}).json()
    assert (chat.get("reply") or "").strip()
