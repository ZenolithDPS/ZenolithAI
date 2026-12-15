"""Local API token. The browser never sees it; the tray and frontend proxy do."""

from __future__ import annotations

import os

from .home import token_file


PHONE_PATHS = frozenset(
    {
        ("GET", "/api/status"),
        ("POST", "/api/notices/check"),
        ("GET", "/api/identity"),
        ("POST", "/api/phone/presence"),
    }
)
CONVERSATION_PATHS = frozenset(
    {
        ("POST", "/api/chat"),
        ("POST", "/api/chat/clear"),
        ("POST", "/api/voice/speak"),
        ("POST", "/api/voice/listen"),
    }
)
LOCAL_CLIENTS = frozenset({"127.0.0.1", "::1", "localhost", "testclient"})


def local_client(host: str | None) -> bool:
    return (host or "") in LOCAL_CLIENTS


def refuse_secret_file(path: str) -> None:
    lowered = path.replace("/", "\\").lower()
    if lowered.endswith(".env") or "credential" in lowered or lowered.endswith(".log"):
        raise RuntimeError("Secrets stay in Windows Credential Manager. They are not written into the project, logs, or .env files.")
    raise RuntimeError("Secrets stay in Windows Credential Manager. They are not written into project files.")


def phone_token() -> str:
    return os.environ.get("ZENOLITH_PHONE_TOKEN", "").strip()


def phone_allowed(method: str, path: str) -> bool:
    return (method.upper(), path) in PHONE_PATHS


def expected_token() -> str:
    env = os.environ.get("ZENOLITH_API_TOKEN", "").strip()
    if env:
        return env
    path = token_file()
    if path.is_file():
        return path.read_text(encoding="utf-8").strip()
    raise RuntimeError("No local API token is configured.")
