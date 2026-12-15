"""Desktop confirmation key.

The tray keeps the raw key in its own file. This module stores a SHA-256 hash in settings.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
from pathlib import Path

from .power import get_setting, set_setting

DESKTOP_KEY_HEADER = "X-Zenolith-Desktop-Key"
DESKTOP_KEY_FILE_CLOSED = "The desktop companion key file stays closed."
_SETTING = "tray.desktop_key_sha256"
_HEX = re.compile(r"^[0-9a-f]{64}$")


class DesktopKeyRequired(Exception):
    def __init__(self, reason: str = "A protected file change needs the desktop companion key."):
        super().__init__(reason)
        self.reason = reason


def register_desktop_key_hash(conn, digest: str, *, desktop_key: str | None = None) -> dict:
    """Store a SHA-256 hex digest. A different hash needs the current raw key."""
    cleaned = (digest or "").strip().lower()
    if len(cleaned) != 64 or _HEX.fullmatch(cleaned) is None:
        raise ValueError("The desktop key registration is a SHA-256 hash.")
    stored = get_setting(conn, _SETTING)
    if _HEX.fullmatch(stored or "") is not None:
        if hmac.compare_digest(stored, cleaned):
            return {"ok": True}
        if not desktop_key_matches(conn, desktop_key):
            raise DesktopKeyRequired("Replacing the desktop companion key needs the current key.")
    set_setting(conn, _SETTING, cleaned)
    return {"ok": True}


def desktop_key_matches(conn, raw: str | None) -> bool:
    if raw is None or not str(raw).strip():
        return False
    stored = get_setting(conn, _SETTING)
    if _HEX.fullmatch(stored) is None:
        return False
    presented = hashlib.sha256(str(raw).encode("utf-8")).hexdigest()
    return hmac.compare_digest(presented, stored)


def desktop_key_path() -> Path | None:
    """Return the tray key path. This does not create the file."""
    override = os.environ.get("ZENOLITH_DESKTOP_KEY_FILE", "").strip()
    if override:
        return Path(override)
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return None
    return production_desktop_key_path()


def production_desktop_key_path() -> Path:
    """Choose the interactive user's LocalAppData path for the tray key. This does not create the file."""
    if os.environ.get("PYTEST_CURRENT_TEST"):
        raise RuntimeError("The desktop companion key file path is unset.")
    local = os.environ.get("LOCALAPPDATA", "").strip()
    if not local:
        profile = os.environ.get("USERPROFILE", "").strip()
        if profile:
            local = str(Path(profile) / "AppData" / "Local")
    if not local:
        raise RuntimeError("The interactive user has no LocalAppData folder for the desktop companion key.")
    candidate = Path(local) / "Zenolith" / "desktop-key"
    if _nested(candidate, _store_root()):
        candidate = Path(local) / "ZenolithTray" / "desktop-key"
    return candidate


def assert_desktop_key_file_location(path: Path) -> None:
    """Refuse a key file inside the project or the Zenolith store. This does not create it."""
    resolved = path.expanduser()
    if _nested(resolved, _repo_root()):
        raise RuntimeError("That desktop key path is inside the project.")
    if _nested(resolved, _store_root()):
        raise RuntimeError("That desktop key path is inside the Zenolith store.")


def path_is_desktop_key_file(path: Path | str | None) -> bool:
    target = desktop_key_path()
    if target is None:
        return False
    raw = "" if path is None else str(path).strip()
    if not raw:
        return False
    try:
        resolved = Path(raw).expanduser().resolve(strict=False)
        wanted = target.expanduser().resolve(strict=False)
    except OSError:
        return False
    return os.path.normcase(os.path.normpath(str(resolved))) == os.path.normcase(os.path.normpath(str(wanted)))


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _store_root() -> Path:
    from .vault import store_root

    return store_root()


def _nested(path: Path, root: Path) -> bool:
    left = os.path.normcase(os.path.normpath(str(path.resolve(strict=False))))
    right = os.path.normcase(os.path.normpath(str(root.resolve(strict=False))))
    return left == right or left.startswith(right.rstrip("\\/") + os.sep)
