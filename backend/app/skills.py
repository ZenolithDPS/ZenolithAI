"""Versioned skills. Broader tools or network access stay inactive until Dæo approves."""

from __future__ import annotations

import json
import os
from pathlib import Path

from .identity import CREATOR_NAME
from .runtime import PARENT_TOOLS, RESOURCE_LIMITS

REQUIRED = ("name", "version", "author", "tools", "files", "network", "resource_limits", "approval")


class SkillDenied(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


ROLE_SKILL = {
    "coordinator": "local-chat",
    "chat": "local-chat",
    "study": "local-study",
    "music": "local-music",
    "research": "local-research",
    "researcher": "local-research",
    "coder": "local-programming",
    "memory-curator": "local-study",
    "dream-consolidator": "local-study",
    "scheduler": "local-planning",
    "guardian": "local-guardian",
    "health": "local-health",
    "files": "local-files",
    "moltbook-scout": "local-moltbook",
    "safety-reviewer": "local-guardian",
}


def skills_root() -> Path:
    raw = os.environ.get("ZENOLITH_SKILLS", "").strip()
    if raw:
        return Path(raw)
    return Path(__file__).resolve().parents[2] / "skills"


def list_skills() -> list[dict]:
    root = skills_root()
    found = []
    if not root.is_dir():
        return found
    for folder in sorted(path for path in root.iterdir() if path.is_dir()):
        manifest_path = folder / "manifest.json"
        skill_path = folder / "SKILL.md"
        if not manifest_path.is_file() or not skill_path.is_file():
            continue
        record = json.loads(manifest_path.read_text(encoding="utf-8"))
        missing = [key for key in REQUIRED if key not in record]
        if missing:
            found.append({"name": folder.name, "status": "invalid", "missing": missing})
            continue
        found.append({**record, "status": "available", "path": folder.name})
    return found


def capped_limits(skill: dict, parent: dict | None = None) -> dict:
    """A skill may tighten a limit. It cannot raise one, and it cannot turn the GPU on."""
    limits = dict(parent or RESOURCE_LIMITS)
    requested = skill.get("resource_limits") or {}
    for key in ("cpu_percent", "ram_mb", "time_seconds", "tokens"):
        if key not in requested or key not in limits:
            continue
        try:
            asked = float(requested[key])
        except (TypeError, ValueError):
            continue
        if asked < 0:
            continue
        limits[key] = min(float(limits[key]), asked)
        if key != "cpu_percent":
            limits[key] = int(limits[key])
    limits["gpu"] = False
    return limits


_FILE_DOMAINS = {
    "music-production": ("music",),
    "health": ("health", "psychology"),
}


def corpus_domains(skill: dict | None) -> list[str] | None:
    """None searches the whole corpus. An empty list does not read knowledge cards.

    An explicit domains list limits that skill. The word knowledge, with no list, still searches the whole corpus.
    """
    if not skill:
        return None
    listed = skill.get("domains")
    if isinstance(listed, list):
        names = []
        for item in listed:
            text = str(item).strip()
            if text and text not in names:
                names.append(text)
        return names
    files = set(skill.get("files") or [])
    if "knowledge" in files:
        return None
    domains: list[str] = []
    for name in files:
        domains.extend(_FILE_DOMAINS.get(name, ()))
    return domains


def skill_for_role(role: str) -> dict | None:
    name = ROLE_SKILL.get(role)
    if not name:
        return None
    matches = [item for item in list_skills() if item.get("name") == name and item.get("status") == "available"]
    if not matches:
        return None
    skill = matches[0]
    tools = set(skill.get("tools") or [])
    if skill.get("network") or not tools <= PARENT_TOOLS:
        return None
    return skill


def activate_skill(name: str, *, approver: str = "", mode: str = "active") -> dict:
    matches = [item for item in list_skills() if item.get("name") == name and item.get("status") == "available"]
    if not matches:
        raise SkillDenied("That skill is not available.")
    skill = matches[0]
    tools = set(skill.get("tools") or [])
    broader = not tools <= PARENT_TOOLS or bool(skill.get("network"))
    if mode == "game-focus":
        raise SkillDenied("Skills stay paused during game focus.")
    if broader and approver != CREATOR_NAME:
        return {"name": name, "status": "proposed", "reason": "Network access or extra tools need Dæo's approval."}
    return {"name": name, "status": "active", "tools": sorted(tools), "network": bool(skill.get("network"))}
