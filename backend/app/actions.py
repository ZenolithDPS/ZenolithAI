"""Green, yellow, and red proactive actions."""

from __future__ import annotations

RED = frozenset(
    {
        "change-identity",
        "change-memory",
        "delete-file",
        "send-message",
        "spend-money",
        "install",
        "change-permissions",
        "administrator",
    }
)
YELLOW = frozenset({"draft", "reminder", "index", "backup"})
GREEN = frozenset({"read", "status", "search"})


def classify_action(name: str) -> str:
    key = (name or "").strip().lower()
    if key in RED:
        return "red"
    if key in YELLOW:
        return "yellow"
    if key in GREEN:
        return "green"
    return "red"


def permit(name: str, *, mode: str, quiet_hours: bool) -> dict:
    level = classify_action(name)
    if mode == "game-focus":
        return {"level": level, "run": False, "reason": "Game focus pauses proactive work."}
    if level == "red":
        return {"level": level, "run": False, "reason": "This needs Dæo's approval."}
    if level == "yellow":
        if quiet_hours:
            return {"level": level, "run": False, "reason": "Quiet hours. The notice waits."}
        return {"level": level, "run": False, "notify": True, "reason": "Dæo will be told, and this can be undone."}
    if quiet_hours and name != "status":
        return {"level": level, "run": False, "reason": "Quiet hours."}
    return {"level": level, "run": True, "reason": "This can run on its own."}
