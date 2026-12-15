"""Paths that belong to the ZenolithAI Windows account, not the interactive user."""

from __future__ import annotations

import os
from pathlib import Path

ACCOUNT_NAME = "ZenolithAI"


def profile_root() -> Path:
    return Path(os.environ.get("SystemDrive", "C:") + "\\") / "Users" / ACCOUNT_NAME


def program_data() -> Path:
    return Path(os.environ.get("ProgramData", r"C:\ProgramData")) / ACCOUNT_NAME


def canonical_paths() -> dict[str, Path]:
    home = zenolith_home()
    store = home / "store"
    project_raw = os.environ.get("ZENOLITH_PROJECT", "").strip()
    project = Path(project_raw) if project_raw else Path(__file__).resolve().parents[2]

    def chosen(name: str, default: Path) -> Path:
        raw = os.environ.get(name, "").strip()
        return Path(raw) if raw else default

    return {
        "ZENOLITH_HOME": home,
        "ZENOLITH_PROJECT": project,
        "ZENOLITH_WORKSPACE": chosen("ZENOLITH_WORKSPACE", store / "workspace"),
        "ZENOLITH_MODEL": chosen("ZENOLITH_MODEL", store / "model"),
        "ZENOLITH_KNOWLEDGE": chosen("ZENOLITH_KNOWLEDGE", store / "knowledge"),
        "ZENOLITH_TRAINING": chosen("ZENOLITH_TRAINING", store / "training-data"),
        "ZENOLITH_MEMORY": chosen("ZENOLITH_MEMORY", store / "memory"),
        "ZENOLITH_IDENTITY": chosen("ZENOLITH_IDENTITY", store / "identity"),
        "ZENOLITH_LOGS": chosen("ZENOLITH_LOGS", store / "logs"),
        "ZENOLITH_CACHE": chosen("ZENOLITH_CACHE", store / "cache"),
        "ZENOLITH_TEMP": chosen("ZENOLITH_TEMP", store / "temporary"),
        "ZENOLITH_BACKUPS": chosen("ZENOLITH_BACKUPS", store / "backups"),
    }


def zenolith_home() -> Path:
    override = os.environ.get("ZENOLITH_HOME", "").strip()
    if override:
        return Path(override)
    local = os.environ.get("LOCALAPPDATA", "").strip()
    if local:
        return Path(local) / ACCOUNT_NAME
    return profile_root() / "AppData" / "Local" / ACCOUNT_NAME


def browser_profile() -> Path:
    override = os.environ.get("ZENOLITH_BROWSER_PROFILE", "").strip()
    if override:
        return Path(override)
    return zenolith_home() / "browser-profile"


def token_file() -> Path:
    override = os.environ.get("ZENOLITH_API_TOKEN_FILE", "").strip()
    if override:
        return Path(override)
    return program_data() / "api.token"


def log_dir() -> Path:
    return zenolith_home() / "logs"


def assert_service_account() -> None:
    if os.environ.get("ZENOLITH_REQUIRE_ACCOUNT") != "1":
        return
    user = os.environ.get("USERNAME", "").strip()
    if user.lower() != ACCOUNT_NAME.lower():
        raise RuntimeError(f"This process must run as {ACCOUNT_NAME}, not {user or 'an unknown user'}.")
    home = zenolith_home().resolve(strict=False)
    root = profile_root().resolve(strict=False)
    try:
        home.relative_to(root)
    except ValueError as exc:
        raise RuntimeError("ZENOLITH_HOME must stay inside the ZenolithAI Windows profile.") from exc


BACKGROUND_ROLES = frozenset({"service", "backend", "scheduler", "frontend"})


def assert_background_session() -> None:
    """Background work stays in a non-interactive scheduled task.

    It runs as ZenolithAI whether that account is logged on or not.
    It does not sign in on the console, lock the administrator session,
    or use Fast User Switching.
    """
    role = os.environ.get("ZENOLITH_ROLE", "").strip().lower()
    required = os.environ.get("ZENOLITH_REQUIRE_ACCOUNT") == "1"
    if role not in BACKGROUND_ROLES and not required:
        return
    if role == "tray":
        raise RuntimeError("The tray companion stays in the administrator session.")
    session = os.environ.get("ZENOLITH_SESSION", "").strip().lower()
    if session != "background":
        raise RuntimeError(
            "ZenolithAI background processes run only as a non-interactive scheduled task "
            "with a password logon. They do not use an interactive logon or Fast User Switching."
        )
    assert_service_account()


def removal_roots() -> tuple[Path, Path]:
    return (profile_root(), program_data())


def assert_removable(path: Path) -> Path:
    resolved = path.resolve(strict=False)
    for root in removal_roots():
        try:
            resolved.relative_to(root.resolve(strict=False))
            return resolved
        except ValueError:
            continue
    raise RuntimeError(
        "Refusing to delete outside the ZenolithAI profile and ProgramData\\ZenolithAI."
    )


def install_plan(interactive_user: str, approved_folders: list[str] | None = None) -> dict:
    owner = interactive_user.strip()
    if not owner or owner.lower() == ACCOUNT_NAME.lower():
        raise RuntimeError("The tray companion must run as your own account, not as ZenolithAI.")
    folders = [str(Path(folder)) for folder in (approved_folders or [])]
    home = profile_root() / "AppData" / "Local" / ACCOUNT_NAME
    return {
        "account": ACCOUNT_NAME,
        "account_type": "standard-local-user",
        "administrator": False,
        "system_administrator": False,
        "auto_admin_logon": False,
        "own_files": "full-control-of-own-home",
        "groups": ["Users"],
        "forbidden_groups": ["Administrators"],
        "interactive_user": owner,
        "approved_folders": folders,
        "environment_scope": "scheduled-task",
        "administrator_session": "remains-active",
        "interactive_logon": False,
        "fast_user_switching": False,
        "paths": {
            "profile": str(profile_root()),
            "home": str(home),
            "database": str(home / "data" / "zenolith.db"),
            "logs": str(home / "logs"),
            "browser_profile": str(home / "browser-profile"),
            "token": str(program_data() / "api.token"),
            "program_data": str(program_data()),
        },
        "tasks": [
            {
                "name": r"\ZenolithAI\Backend",
                "role": "backend",
                "run_as": ACCOUNT_NAME,
                "trigger": "startup",
                "logon_type": "password",
                "run_whether_logged_on": True,
                "interactive_logon": False,
                "fast_user_switching": False,
                "interactive_desktop": False,
                "interrupts_administrator_session": False,
                "run_level": "Limited",
                "session": "background",
                "handles": [],
            },
            {
                "name": r"\ZenolithAI\Scheduler",
                "role": "scheduler",
                "run_as": ACCOUNT_NAME,
                "trigger": "startup",
                "logon_type": "password",
                "run_whether_logged_on": True,
                "interactive_logon": False,
                "fast_user_switching": False,
                "interactive_desktop": False,
                "interrupts_administrator_session": False,
                "run_level": "Limited",
                "session": "background",
                "handles": [],
            },
            {
                "name": r"\ZenolithAI\Frontend",
                "role": "frontend",
                "run_as": ACCOUNT_NAME,
                "trigger": "startup",
                "logon_type": "password",
                "run_whether_logged_on": True,
                "interactive_logon": False,
                "fast_user_switching": False,
                "interactive_desktop": False,
                "interrupts_administrator_session": False,
                "run_level": "Limited",
                "session": "background",
                "handles": [],
            },
            {
                "name": r"\ZenolithAI\Tray",
                "role": "tray",
                "run_as": owner,
                "trigger": "logon",
                "logon_type": "interactive",
                "run_whether_logged_on": False,
                "interactive_logon": False,
                "fast_user_switching": False,
                "interactive_desktop": True,
                "interrupts_administrator_session": False,
                "run_level": "Limited",
                "session": "existing-administrator-desktop",
                "handles": ["notifications", "approved-app-launch", "microphone", "speaker"],
            },
        ],
    }


WORLD_ACE_NAMES = ("everyone", "builtin\\users", "authenticated users", "\\users:")


def acl_allows_world(icacls_text: str) -> bool:
    for line in (icacls_text or "").splitlines():
        lower = line.lower()
        if "(d)" in lower or "(deny)" in lower:
            continue
        if any(name in lower for name in WORLD_ACE_NAMES):
            return True
    return False
