"""Tray companion for the interactive Windows session. It is not the ZenolithAI account."""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

API = os.environ.get("ZENOLITH_API", "http://127.0.0.1:8787")
_DESKTOP_KEY = ""


def desktop_key() -> str:
    """Raw tray key. A restart reads the same key back from the desktop key file."""
    global _DESKTOP_KEY
    if _DESKTOP_KEY:
        return _DESKTOP_KEY
    from app.desktop_key import assert_desktop_key_file_location, desktop_key_path

    path = desktop_key_path()
    if path is None:
        raise RuntimeError("The desktop companion key file path is unset.")
    assert_desktop_key_file_location(path)
    if path.is_file():
        loaded = path.read_text(encoding="utf-8").strip()
        if loaded:
            _DESKTOP_KEY = loaded
            return _DESKTOP_KEY
    _DESKTOP_KEY = secrets.token_urlsafe(32)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_DESKTOP_KEY, encoding="utf-8")
    return _DESKTOP_KEY


def register_desktop_key() -> None:
    digest = hashlib.sha256(desktop_key().encode("utf-8")).hexdigest()
    _request("POST", "/api/tray/desktop-key", {"sha256": digest}, present_desktop_key=True)


def _token() -> str:
    env = os.environ.get("ZENOLITH_API_TOKEN", "").strip()
    if env:
        return env
    path = os.environ.get("ZENOLITH_API_TOKEN_FILE", "").strip()
    if path:
        return Path(path).read_text(encoding="utf-8").strip()
    raise RuntimeError("The tray companion has no local API token.")


def _request(method: str, path: str, payload: dict | None = None, *, present_desktop_key: bool = False) -> dict:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(API + path, data=data, method=method)
    request.add_header("Authorization", f"Bearer {_token()}")
    if present_desktop_key:
        request.add_header("X-Zenolith-Desktop-Key", desktop_key())
    if data is not None:
        request.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(request, timeout=30) as response:
        body = response.read().decode("utf-8")
    return json.loads(body) if body else {}


def confirm_dialog(item: dict) -> bool:
    name = item.get("target") or item.get("action")
    text = f"Zenolith wants to {item.get('action')} {name}. Allow this once?"
    answer = ctypes.windll.user32.MessageBoxW(None, text, "Zenolith", 0x4 | 0x20 | 0x1000)
    return answer == 6


def notify(title: str, body: str) -> None:
    ctypes.windll.user32.MessageBoxW(None, body[:300], title[:80], 0x40 | 0x1000)


def open_browser(url: str, profile: str) -> None:
    Path(profile).mkdir(parents=True, exist_ok=True)
    candidates = [
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
    ]
    for candidate in candidates:
        if candidate.is_file():
            subprocess.Popen(
                [str(candidate), f"--user-data-dir={profile}", "--new-window", url],
                shell=False,
            )
            return
    os.startfile(url)  # noqa: S606 - last resort opens the UI only


def spawn(argv: list[str], elevated: bool = False) -> None:
    if elevated:
        params = subprocess.list2cmdline(argv[1:])
        ctypes.windll.shell32.ShellExecuteW(None, "runas", argv[0], params, None, 1)
        return
    subprocess.Popen(argv, shell=False)


def mode_line(status: dict) -> str:
    mode = status.get("mode") or "active"
    presence = status.get("presence") or "home-active"
    waiting = len(status.get("pending_approvals") or [])
    return f"{mode} · {presence} · {waiting} waiting"


CURRENT_LINE = ""


def _report_presence() -> None:
    try:
        from app.runtime import read_session_activity

        reading = read_session_activity()
        if not reading:
            return
        _request(
            "POST",
            "/api/runtime/presence/observe",
            {"idle_seconds": reading["idle_seconds"], "locked": reading["locked"]},
        )
    except Exception:
        return


def read_foreground_exe() -> str | None:
    """File name of the foreground process. None when the read fails."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.QueryFullProcessImageNameW.argtypes = (
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.LPWSTR,
            ctypes.POINTER(wintypes.DWORD),
        )
        kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
        kernel32.CloseHandle.restype = wintypes.BOOL

        window = user32.GetForegroundWindow()
        if not window:
            return None
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
        if not pid.value:
            return None
        handle = kernel32.OpenProcess(0x1000, False, pid.value)
        if not handle:
            return None
        try:
            size = wintypes.DWORD(32768)
            buffer = ctypes.create_unicode_buffer(size.value)
            if not kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
                return None
            name = os.path.basename(buffer.value)
        finally:
            kernel32.CloseHandle(handle)
        return name or None
    except (AttributeError, OSError, ValueError):
        return None


def _report_foreground_game() -> None:
    """Report a listed foreground exe. An empty list or a failed read leaves the mode alone."""
    try:
        from app.runtime import foreground_exe_is_listed

        payload = _request("GET", "/api/runtime/game-exes")
        names = payload.get("names") if isinstance(payload, dict) else None
        if not isinstance(names, list) or not names:
            return
        exe = read_foreground_exe()
        if not exe:
            return
        _request(
            "POST",
            "/api/runtime/game-focus/observe",
            {"game": foreground_exe_is_listed(exe, names)},
        )
    except Exception:
        return


def poll_once() -> None:
    global CURRENT_LINE
    from app.desktop import perform

    _report_presence()
    try:
        _report_foreground_game()
    except Exception:
        pass
    try:
        CURRENT_LINE = mode_line(_request("GET", "/api/status"))
    except Exception:
        pass
    pending = _request("GET", "/api/tray/pending")
    for item in pending.get("confirmations") or []:
        allowed = confirm_dialog(item)
        path = "approve" if allowed else "deny"
        _request(
            "POST",
            f"/api/confirmations/{item['id']}/{path}",
            {},
            present_desktop_key=allowed,
        )
    pending = _request("GET", "/api/tray/pending")
    allowlist = _request("GET", "/api/allowlist")
    for command in pending.get("commands") or []:
        try:
            detail = perform(
                command["kind"],
                command["payload"],
                allowlist,
                spawn=spawn,
                open_browser=open_browser,
                speak=_speak,
                notify=notify,
                listen=_listen,
            )
            _request(
                "POST",
                f"/api/tray/commands/{command['id']}/finish",
                {"status": "done", "result": detail},
            )
        except Exception as exc:
            _request(
                "POST",
                f"/api/tray/commands/{command['id']}/finish",
                {"status": "failed", "result": str(exc)},
            )


def _speak(text: str) -> None:
    from app.voice import speak_on_device

    speak_on_device(text)


def _listen() -> str:
    from app.voice import listen

    return listen()


def main() -> None:
    user = os.environ.get("USERNAME", "")
    if user.lower() == "zenolithai":
        raise SystemExit("The tray companion runs in your desktop session, not as the ZenolithAI account.")
    desktop_key()
    registered = False
    while True:
        try:
            if not registered:
                register_desktop_key()
                registered = True
            poll_once()
        except Exception as exc:
            print(exc, file=sys.stderr)
        time.sleep(2)


if __name__ == "__main__":
    main()
