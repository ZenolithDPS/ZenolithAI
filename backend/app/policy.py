"""Path policy for local file help. Reading stays on this PC and away from secrets."""

from __future__ import annotations

import fnmatch
import os
from pathlib import Path

SECRET_GLOBS = (
    ".env",
    ".env.*",
    "id_rsa",
    "id_dsa",
    "id_ed25519",
    "*.pem",
    "*.key",
    "credentials.json",
    "secrets.json",
    "*.kdbx",
    "wallet.dat",
)
DENIED_FILE_NAMES = {"sam", "security", "system", "ntds.dit"}
TEXT_SUFFIXES = {
    ".txt",
    ".md",
    ".markdown",
    ".json",
    ".py",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".css",
    ".html",
    ".xml",
    ".yml",
    ".yaml",
    ".csv",
    ".log",
    ".ini",
    ".cfg",
    ".toml",
    ".rs",
    ".cs",
    ".cpp",
    ".h",
    ".sql",
}
MAX_READ_BYTES = 200_000
MAX_LIST = 300


class PolicyDenied(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _user_profile() -> Path | None:
    raw = os.environ.get("USERPROFILE", "").strip()
    if not raw:
        return None
    return Path(raw)


def _windows_root() -> Path | None:
    windir = os.environ.get("WINDIR", r"C:\Windows")
    path = Path(windir)
    return path if path.drive or path.anchor else None


def _is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.resolve(strict=False).relative_to(root.resolve(strict=False))
        return True
    except ValueError:
        return False


def _other_user(path: Path) -> bool:
    profile = _user_profile()
    if profile is None:
        return False
    users = profile.parent
    try:
        rel = path.resolve(strict=False).relative_to(users.resolve(strict=False))
    except ValueError:
        return False
    if not rel.parts:
        return True
    owner = rel.parts[0].lower()
    mine = profile.name.lower()
    public = {"public", "default", "default user", "all users"}
    return owner not in public and owner != mine


def _secret_name(path: Path) -> bool:
    name = path.name.lower()
    if name in DENIED_FILE_NAMES:
        return True
    return any(fnmatch.fnmatch(name, glob.lower()) for glob in SECRET_GLOBS)


def assert_location(resolved: Path) -> None:
    from .desktop_key import DESKTOP_KEY_FILE_CLOSED, path_is_desktop_key_file

    if path_is_desktop_key_file(resolved):
        raise PolicyDenied(DESKTOP_KEY_FILE_CLOSED)
    profile = _user_profile()
    if profile is not None and resolved == profile.parent.resolve(strict=False):
        raise PolicyDenied("Listing other accounts is closed.")
    windows = _windows_root()
    lower_parts = [part.lower() for part in resolved.parts]
    if "system32" in lower_parts or "syswow64" in lower_parts:
        raise PolicyDenied("Windows system folders stay closed.")
    if windows is not None and _is_relative_to(resolved, windows):
        raise PolicyDenied("Windows system folders stay closed.")
    if _other_user(resolved):
        raise PolicyDenied("Other people's folders stay closed.")
    if _secret_name(resolved):
        raise PolicyDenied("Secret files are not readable.")
    if profile is None and windows is not None:
        raise PolicyDenied("This session has no user profile, so file tools stay closed.")


def assert_executable(path: Path) -> Path:
    raw = str(path).strip()
    if not raw:
        raise PolicyDenied("Give a program path on this PC.")
    lowered = raw.lower()
    if lowered.startswith("\\\\") or lowered.startswith("//") or lowered.startswith("\\\\.\\"):
        raise PolicyDenied("Network and device paths stay closed.")
    resolved = Path(raw).expanduser().resolve(strict=False)
    assert_location(resolved)
    if resolved.suffix.lower() != ".exe":
        raise PolicyDenied("Only an .exe on this PC can be allowlisted.")
    if not resolved.is_file():
        raise PolicyDenied("That program does not exist.")
    return resolved


def approved_roots() -> list[Path]:
    from .home import zenolith_home

    roots = [zenolith_home()]
    extra = os.environ.get("ZENOLITH_APPROVED_FOLDERS", "")
    lines = [part for part in extra.split(";") if part.strip()]
    folder_file = zenolith_home() / "approved-folders.txt"
    if folder_file.is_file():
        lines.extend(folder_file.read_text(encoding="utf-8").splitlines())
    for line in lines:
        text = line.strip()
        if text and not text.startswith("#"):
            roots.append(Path(text))
    return roots


def assert_approved(resolved: Path) -> None:
    for root in approved_roots():
        try:
            resolved.resolve(strict=False).relative_to(root.expanduser().resolve(strict=False))
            return
        except ValueError:
            continue
    raise PolicyDenied("That path is outside the ZenolithAI profile and the approved folder list.")


def assert_readable(path: Path, *, listing: bool = False) -> Path:
    raw = str(path).strip()
    if not raw:
        raise PolicyDenied("Give a path on this PC.")
    lowered = raw.lower()
    if lowered.startswith("\\\\") or lowered.startswith("//") or lowered.startswith("\\\\.\\"):
        raise PolicyDenied("Network and device paths stay closed.")
    resolved = Path(raw).expanduser().resolve(strict=False)
    assert_location(resolved)
    if listing:
        assert_approved(resolved)
        return resolved
    if not resolved.exists():
        raise PolicyDenied("That path does not exist.")
    if not resolved.is_file():
        raise PolicyDenied("That path is not a file.")
    if resolved.suffix.lower() not in TEXT_SUFFIXES:
        raise PolicyDenied("Only text files can be read.")
    if resolved.stat().st_size > MAX_READ_BYTES:
        raise PolicyDenied("That file is too large to read here.")
    assert_approved(resolved)
    return resolved


def list_dir(path: Path) -> dict:
    from .desktop_key import path_is_desktop_key_file

    resolved = assert_readable(path, listing=True)
    if not resolved.exists():
        raise PolicyDenied("That folder does not exist.")
    if not resolved.is_dir():
        raise PolicyDenied("That path is not a folder.")
    entries = []
    for child in sorted(resolved.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower())):
        if _secret_name(child) or path_is_desktop_key_file(child):
            continue
        entries.append({"name": child.name, "dir": child.is_dir()})
        if len(entries) >= MAX_LIST:
            break
    return {"path": str(resolved), "entries": entries}


def read_text(path: Path) -> dict:
    resolved = assert_readable(path, listing=False)
    data = resolved.read_bytes()
    if b"\x00" in data:
        raise PolicyDenied("That file is not plain text.")
    return {"path": str(resolved), "text": data.decode("utf-8", errors="replace")}


def _under_home(resolved: Path) -> Path | None:
    from .home import zenolith_home

    home = zenolith_home().resolve(strict=False)
    try:
        return resolved.resolve(strict=False).relative_to(home)
    except ValueError:
        return None


def _is_approved_folders(resolved: Path) -> bool:
    from .home import zenolith_home

    wanted = zenolith_home() / "approved-folders.txt"
    left = os.path.normcase(os.path.normpath(str(resolved.resolve(strict=False))))
    right = os.path.normcase(os.path.normpath(str(wanted.resolve(strict=False))))
    return left == right


def _require_approved_folders_key(conn, desktop_key: str | None) -> None:
    from .desktop_key import DesktopKeyRequired, desktop_key_matches

    if conn is not None and desktop_key_matches(conn, desktop_key):
        return
    if conn is not None:
        from .audit import log_action

        log_action(
            conn,
            "permissions.folders",
            "approved-folders.txt",
            "refused",
            detail="desktop key required",
            confirmed=False,
        )
    raise DesktopKeyRequired("Changing the approved folder list needs the desktop companion key.")


def write_own_text(path: Path, text: str, *, conn=None, desktop_key: str | None = None) -> dict:
    """Edit a file inside the ZenolithAI home. Protected store files become proposals."""
    raw = str(path).strip()
    if not raw:
        raise PolicyDenied("Give a path inside the ZenolithAI home.")
    lowered = raw.lower()
    if lowered.startswith("\\\\") or lowered.startswith("//") or lowered.startswith("\\\\.\\"):
        raise PolicyDenied("Network and device paths stay closed.")
    resolved = Path(raw).expanduser().resolve(strict=False)
    assert_location(resolved)
    if resolved.name.lower() in {"api.token", "ntuser.dat"}:
        raise PolicyDenied("That file stays closed.")
    relative_home = _under_home(resolved)
    if relative_home is None:
        raise PolicyDenied("ZenolithAI can edit files inside its own home. That path is outside it.")
    if resolved.suffix.lower() not in TEXT_SUFFIXES:
        raise PolicyDenied("Only text files can be edited here.")
    payload = text if isinstance(text, str) else str(text)
    if len(payload.encode("utf-8")) > MAX_READ_BYTES:
        raise PolicyDenied("That text is too large to write here.")
    if _is_approved_folders(resolved):
        _require_approved_folders_key(conn, desktop_key)
    parts = relative_home.parts
    if parts and parts[0].lower() == "store":
        from .vault import CONTROLLED, LOCKED, PROPOSE, READ, SELF, VaultDenied, classify, propose, write_text

        relative = "/".join(parts[1:])
        if not relative:
            raise PolicyDenied("Name a file inside the store.")
        try:
            kind = classify(relative)
        except VaultDenied as exc:
            raise PolicyDenied(exc.reason) from exc
        if kind in {SELF, CONTROLLED}:
            written = write_text(relative, payload)
            return {"path": str(resolved), "class": written["class"], "written": True, "proposed": False}
        if kind in {LOCKED, PROPOSE, READ}:
            proposal = propose(
                relative,
                payload,
                "Dæo asked ZenolithAI to edit one of its own protected files.",
                "The file changes after Dæo approves the proposal.",
            )
            return {
                "path": str(resolved),
                "class": kind,
                "written": False,
                "proposed": True,
                "id": proposal["id"],
            }
        raise PolicyDenied(f"That store file is {kind}. Direct replacement is refused.")
    resolved.parent.mkdir(parents=True, exist_ok=True)
    resolved.write_text(payload, encoding="utf-8")
    return {"path": str(resolved), "class": "own-home", "written": True, "proposed": False}
