"""Presence, companion modes, and sub-agent limits. Game focus stays off the model."""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

from .audit import log_action
from .power import get_setting, set_setting

MODES = ("active", "quiet", "game-focus", "dream")
PRESENCE = ("home-active", "home-afk", "at-work", "away-unknown", "sleeping")
ROLES = (
    "coordinator",
    "chat",
    "study",
    "music",
    "research",
    "researcher",
    "coder",
    "memory-curator",
    "dream-consolidator",
    "scheduler",
    "guardian",
    "health",
    "files",
    "moltbook-scout",
    "safety-reviewer",
)
PARENT_TOOLS = frozenset({"read-knowledge", "draft", "schedule-read"})
ROLE_TOOLS = {
    "coordinator": frozenset({"read-knowledge", "draft", "schedule-read"}),
    "chat": frozenset({"read-knowledge", "draft"}),
    "study": frozenset({"read-knowledge", "draft"}),
    # local-research skill pack forbids network/browser; ROLE_TOOLS follows that pack.
    # Browser/network stays off until a separate durable approval path exists.
    "research": frozenset({"read-knowledge", "draft"}),
    "researcher": frozenset({"read-knowledge", "draft"}),
    "coder": frozenset({"read-knowledge", "draft"}),
    "memory-curator": frozenset({"read-knowledge", "draft"}),
    "dream-consolidator": frozenset({"read-knowledge", "draft"}),
    "scheduler": frozenset({"schedule-read", "draft"}),
    "guardian": frozenset({"read-knowledge"}),
    "music": frozenset({"draft"}),
    "health": frozenset({"draft"}),
    "files": frozenset({"read-knowledge", "draft"}),
    "moltbook-scout": frozenset({"draft"}),
    "safety-reviewer": frozenset({"read-knowledge", "draft"}),
}
RESOURCE_LIMITS = {
    "cpu_percent": 25,
    "gpu": False,
    "ram_mb": 512,
    "time_seconds": 60,
    "tokens": 2000,
    "max_concurrent": 4,
}
MAX_ACTIVE_AGENTS = RESOURCE_LIMITS["max_concurrent"]
MAX_DEPTH = 2

_GAME = re.compile(r"(?i)\b(i am gaming|i'm gaming|game focus)\b")
_WAKE = re.compile(r"(?i)\b(i am back|i'm back|wake up|leave game focus)\b")


class RuntimeDenied(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def wants_game_focus(text: str) -> bool:
    return _GAME.search(text or "") is not None


def wants_wake(text: str) -> bool:
    return _WAKE.search(text or "") is not None


def snapshot(conn) -> dict:
    mode = get_setting(conn, "runtime.mode") or "active"
    presence = get_setting(conn, "runtime.presence") or "home-active"
    return {
        "mode": mode if mode in MODES else "active",
        "presence": presence if presence in PRESENCE else "home-active",
        "previous_mode": get_setting(conn, "runtime.previous_mode") or "active",
        "record_game_titles": get_setting(conn, "runtime.record_game_titles") == "1",
        "heavy_work": mode not in {"game-focus"},
        "proactive": mode == "active",
    }


def enter_game_focus(conn, *, source: str, game_title: str = "") -> dict:
    state = snapshot(conn)
    if state["mode"] != "game-focus":
        set_setting(conn, "runtime.previous_mode", state["mode"])
    set_setting(conn, "runtime.mode", "game-focus")
    set_setting(conn, "runtime.game_focus_source", source)
    pause_heavy_agents(conn)
    from .cronjob import hold_enabled_jobs

    held = hold_enabled_jobs(conn)
    set_setting(conn, "runtime.held_jobs", json.dumps(held))
    detail = f"{source};resources=no-model-process;held={len(held)}"
    if state["record_game_titles"] and game_title.strip():
        detail = f"{detail};title={game_title.strip()[:80]}"
    log_action(conn, "mode.game-focus", source, "paused", detail=detail)
    return snapshot(conn)


def enter_quiet(conn) -> dict:
    state = snapshot(conn)
    if state["mode"] == "game-focus":
        raise RuntimeDenied("Game focus stays on until you wake it.")
    if state["mode"] != "quiet":
        set_setting(conn, "runtime.previous_mode", state["mode"])
    set_setting(conn, "runtime.mode", "quiet")
    log_action(conn, "mode.quiet", "manual", "started")
    return snapshot(conn)


def enter_dream(conn, *, manual: bool, override_game_focus: bool = False) -> dict:
    state = snapshot(conn)
    if state["mode"] == "game-focus" and not override_game_focus:
        raise RuntimeDenied("Dream work stays paused during game focus.")
    if not manual and state["presence"] not in {"home-afk", "sleeping"}:
        raise RuntimeDenied("Dream work runs when the PC is idle, on an approved schedule, or when Dæo starts it.")
    if state["mode"] != "dream":
        set_setting(conn, "runtime.previous_mode", state["mode"])
    set_setting(conn, "runtime.mode", "dream")
    from .vault import pending_proposals, write_text

    pending = pending_proposals()
    lines = ["Pending proposals. None of these are applied."]
    lines.extend(f"- {item.get('id')} {item.get('target')}: {item.get('reason')}" for item in pending)
    if len(lines) == 1:
        lines.append("- none")
    write_text("workspace/dream-summary.txt", "\n".join(lines) + "\n")
    log_action(conn, "mode.dream", "manual" if manual else "idle", "started", detail=f"proposals={len(pending)}")
    state = snapshot(conn)
    state["dream_applied"] = False
    state["dream_proposals"] = len(pending)
    return state


def wake(conn, *, reason: str) -> dict:
    previous = get_setting(conn, "runtime.previous_mode") or "active"
    if previous not in MODES or previous == "game-focus":
        previous = "active"
    set_setting(conn, "runtime.mode", previous)
    from .cronjob import restore_jobs

    raw = get_setting(conn, "runtime.held_jobs")
    try:
        held = json.loads(raw) if raw else []
    except json.JSONDecodeError:
        held = []
    restored = restore_jobs(conn, held if isinstance(held, list) else [])
    set_setting(conn, "runtime.held_jobs", "[]")
    log_action(
        conn,
        "mode.wake",
        reason,
        "resumed",
        detail=f"{previous};resources=no-model-process;restored={restored}",
    )
    set_setting(conn, "runtime.game_focus_source", "")
    if reason != "foreground":
        _save_governor(conn, _fresh_governor("active"), suppress=True)
    return snapshot(conn)


def infer_presence(*, idle_seconds: int, locked: bool, on_shift: bool, phone_home: bool | None) -> str:
    if on_shift:
        return "at-work"
    if phone_home is False:
        return "away-unknown"
    if locked or idle_seconds >= 600:
        return "home-afk"
    return "home-active"


def set_presence(conn, presence: str) -> dict:
    if presence not in PRESENCE:
        raise RuntimeDenied("Unknown presence.")
    previous = snapshot(conn)["presence"]
    if presence == "at-work" and previous != "at-work":
        set_setting(conn, "runtime.pending_prep", "Check reminders and leave a short handoff before the shift.")
    if previous == "at-work" and presence == "home-active":
        rows = conn.execute(
            "SELECT action, result FROM action_log ORDER BY id DESC LIMIT 8"
        ).fetchall()
        if rows:
            bits = [f"{row['action']} {row['result']}" for row in reversed(rows)]
            summary = "While you were at work: " + "; ".join(bits)
        else:
            summary = "Nothing was logged while you were at work."
        set_setting(conn, "runtime.return_summary", summary)
    set_setting(conn, "runtime.presence", presence)
    log_action(conn, "presence", presence, "set")
    return snapshot(conn)


def dismissed(conn) -> list[str]:
    raw = get_setting(conn, "runtime.dismissed")
    if not raw:
        return []
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return []
    return value if isinstance(value, list) else []


def _minutes(value: str) -> int:
    hour, minute = value.split(":", 1)
    return int(hour) * 60 + int(minute)


def set_quiet_hours(conn, start: str, end: str, tz_name: str) -> dict:
    _minutes(start)
    _minutes(end)
    ZoneInfo(tz_name)
    set_setting(conn, "runtime.quiet_start", start)
    set_setting(conn, "runtime.quiet_end", end)
    set_setting(conn, "runtime.quiet_tz", tz_name)
    log_action(conn, "quiet-hours", tz_name, "stored", detail=f"{start}-{end}")
    return {"start": start, "end": end, "timezone": tz_name}


def _window_open(start: str, end: str, tz_name: str, moment: datetime | None = None) -> bool:
    zone = ZoneInfo(tz_name or "America/New_York")
    current = (moment or datetime.now(zone)).astimezone(zone)
    minutes = current.hour * 60 + current.minute
    start_m = _minutes(start)
    end_m = _minutes(end)
    if start_m <= end_m:
        return start_m <= minutes < end_m
    return minutes >= start_m or minutes < end_m


DEFAULT_QUIET_START = "22:00"
DEFAULT_QUIET_END = "07:00"
DEFAULT_QUIET_TZ = "America/New_York"


def quiet_now(conn, moment: datetime | None = None) -> bool:
    """22:00–07:00 America/New_York until a saved window replaces it."""
    start = get_setting(conn, "runtime.quiet_start") or DEFAULT_QUIET_START
    end = get_setting(conn, "runtime.quiet_end") or DEFAULT_QUIET_END
    zone = get_setting(conn, "runtime.quiet_tz") or DEFAULT_QUIET_TZ
    return _window_open(start, end, zone, moment)


def set_shift_hours(conn, start: str, end: str, tz_name: str) -> dict:
    _minutes(start)
    _minutes(end)
    ZoneInfo(tz_name)
    set_setting(conn, "runtime.shift_start", start)
    set_setting(conn, "runtime.shift_end", end)
    set_setting(conn, "runtime.shift_tz", tz_name)
    log_action(conn, "shift-hours", tz_name, "stored", detail=f"{start}-{end}")
    return {"start": start, "end": end, "timezone": tz_name}


def on_shift_now(conn, moment: datetime | None = None) -> bool:
    start = get_setting(conn, "runtime.shift_start")
    end = get_setting(conn, "runtime.shift_end")
    if not start or not end:
        return False
    return _window_open(start, end, get_setting(conn, "runtime.shift_tz") or "America/New_York", moment)


def read_session_activity() -> dict | None:
    """Idle time for the interactive session. A locked screen is not guessed."""
    if os.name != "nt":
        return None
    try:
        import ctypes

        class LastInput(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

        info = LastInput()
        info.cbSize = ctypes.sizeof(LastInput)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return None
        tick = ctypes.windll.kernel32.GetTickCount()
        elapsed = (tick - info.dwTime) & 0xFFFFFFFF
        return {"idle_seconds": int(elapsed / 1000), "locked": False}
    except (AttributeError, OSError, ValueError):
        return None


def refresh_presence(conn, observation: dict) -> dict:
    idle = max(0, int(observation.get("idle_seconds") or 0))
    current = snapshot(conn)["presence"]
    if current == "sleeping" and idle >= 60:
        return snapshot(conn)
    if "on_shift" in observation:
        working = bool(observation.get("on_shift"))
    else:
        working = on_shift_now(conn)
    choice = infer_presence(
        idle_seconds=idle,
        locked=bool(observation.get("locked")),
        on_shift=working,
        phone_home=observation.get("phone_home"),
    )
    if choice == current:
        return snapshot(conn)
    return set_presence(conn, choice)


def desktop_hold(conn) -> str:
    state = snapshot(conn)
    if state["mode"] == "game-focus":
        return "Game focus is holding desktop commands."
    if state["mode"] == "quiet" or quiet_now(conn):
        return "Quiet hours are holding desktop commands."
    if state["presence"] in {"at-work", "sleeping"}:
        return f"Presence is {state['presence']}. Desktop commands wait until you are home."
    return ""


def should_notify(conn, key: str, *, moment: datetime | None = None) -> dict:
    state = snapshot(conn)
    if key in dismissed(conn):
        return {"send": False, "why": "You dismissed this notice, so it will not repeat."}
    if quiet_now(conn, moment) and not key.startswith("urgent-"):
        return {"send": False, "why": "Quiet hours. This notice waits."}
    if state["presence"] in {"at-work", "sleeping"} and not key.startswith("urgent-"):
        return {
            "send": False,
            "why": f"Presence is {state['presence']}. Nonurgent notices wait until you are home.",
        }
    if not state["proactive"]:
        return {"send": False, "why": f"Mode is {state['mode']}. Nonurgent notices wait."}
    return {"send": True, "why": f"Mode is {state['mode']} and this notice has not been dismissed."}


def dismiss_notice(conn, key: str) -> dict:
    current = dismissed(conn)
    if key not in current:
        current.append(key)
        set_setting(conn, "runtime.dismissed", json.dumps(current))
    log_action(conn, "notice.dismiss", key, "stored")
    return {"key": key, "dismissed": True}


def board(conn) -> dict:
    from .audit import list_actions, list_services
    from .vault import applied_proposals, pending_proposals

    state = snapshot(conn)
    recent = list_actions(conn, limit=1)
    state["agents"] = list_agents(conn)
    state["pending_approvals"] = pending_proposals()
    state["reversible_changes"] = applied_proposals()
    state["dismissed"] = dismissed(conn)
    state["return_summary"] = get_setting(conn, "runtime.return_summary")
    state["shift_prep"] = get_setting(conn, "runtime.pending_prep")
    state["services"] = list_services(conn)
    from .agents import recent_runs

    state["agent_runs"] = recent_runs(conn)
    state["last_action"] = recent[0] if recent else None
    state["quiet_hours"] = quiet_now(conn)
    return state


def list_agents(conn) -> list[dict]:
    raw = get_setting(conn, "runtime.agents")
    if not raw:
        return []
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return []
    return value if isinstance(value, list) else []


_PRIVATE_CONTEXT = frozenset(
    {"password", "save_word", "saveword", "address", "health", "schedule", "api_key", "identity", "private_file"}
)


def worker_context(source: dict) -> dict:
    return {key: value for key, value in source.items() if key.lower() not in _PRIVATE_CONTEXT}


def set_agent_status(conn, agent_id: str, status: str) -> dict:
    if status not in {"active", "paused", "cancelled", "failed", "completed"}:
        raise RuntimeDenied("Unknown agent status.")
    agents = list_agents(conn)
    found = None
    for agent in agents:
        if agent.get("id") == agent_id:
            found = agent
            break
    if found is None:
        raise RuntimeDenied("That sub-agent does not exist.")
    if status == "active" and snapshot(conn)["mode"] == "game-focus" and found.get("role") not in {"guardian", "scheduler"}:
        raise RuntimeDenied("Heavy sub-agents stay paused during game focus.")
    found["status"] = status
    set_setting(conn, "runtime.agents", json.dumps(agents))
    log_action(conn, "agent.status", agent_id, status, detail=found.get("role", ""))
    return found


def spend_agent_step(conn, agent_id: str) -> dict:
    agents = list_agents(conn)
    found = next((agent for agent in agents if agent.get("id") == agent_id), None)
    if found is None:
        raise RuntimeDenied("That sub-agent does not exist.")
    if found.get("status") != "active":
        raise RuntimeDenied("That sub-agent is not active.")
    left = int(found.get("steps_left", 0))
    if left <= 0:
        found["status"] = "failed"
        set_setting(conn, "runtime.agents", json.dumps(agents))
        raise RuntimeDenied("That sub-agent used its step limit.")
    found["steps_left"] = left - 1
    set_setting(conn, "runtime.agents", json.dumps(agents))
    return found


def open_agent(conn, *, role: str, tools: list[str], task: str = "") -> dict:
    state = snapshot(conn)
    if state["mode"] == "game-focus" and role not in {"guardian", "scheduler"}:
        raise RuntimeDenied("Heavy sub-agents stay paused during game focus.")
    everyone = list_agents(conn)
    active = [item for item in everyone if item.get("status") == "active"]
    agent = spawn_agent(active, role=role, tools=tools, depth=1)
    agent["id"] = str(uuid.uuid4())
    agent["parent"] = "ZenolithAI"
    agent["task"] = task.strip()[:240]
    agent["integrated"] = False
    agent["steps_left"] = 3
    from .skills import capped_limits, skill_for_role

    bound = skill_for_role(role)
    if bound is not None:
        agent["skill"] = bound["name"]
        agent["skill_version"] = bound.get("version")
        agent["skill_network"] = bool(bound.get("network"))
        agent["limits"] = capped_limits(bound, agent.get("limits"))
    everyone.append(agent)
    set_setting(conn, "runtime.agents", json.dumps(everyone))
    log_action(conn, "agent.open", agent["id"], "active", detail=role)
    return agent


def pause_heavy_agents(conn) -> None:
    agents = list_agents(conn)
    for agent in agents:
        if agent.get("role") not in {"guardian", "scheduler"} and agent.get("status") == "active":
            agent["status"] = "paused"
    set_setting(conn, "runtime.agents", json.dumps(agents))


def review_worker_output(text: str, conn=None) -> dict:
    from .pattern_decision import decide

    decision = decide(text)
    rejected = decision.verdict == "destructive" or decision.action in {"refuse", "support"}
    if rejected and conn is not None:
        log_action(conn, "agent.blocked", "worker", "rejected", detail=",".join(decision.patterns)[:200])
    if rejected:
        return {"accepted": False, "reason": "The coordinator rejected this worker result."}
    return {"accepted": True, "reason": "The coordinator checked this result before it can be shown."}


def spawn_agent(active: list[dict], *, role: str, tools: list[str], depth: int) -> dict:
    if role not in ROLES:
        raise RuntimeDenied("Unknown sub-agent role.")
    if depth >= MAX_DEPTH:
        raise RuntimeDenied("Sub-agents cannot delegate again.")
    if len(active) >= MAX_ACTIVE_AGENTS:
        raise RuntimeDenied("Too many sub-agents are already active.")
    requested = set(tools)
    allowed = ROLE_TOOLS[role]
    if not requested <= allowed:
        raise RuntimeDenied("That role cannot use one of those tools.")
    agent = {
        "role": role,
        "tools": sorted(requested),
        "depth": depth,
        "status": "active",
        "limits": dict(RESOURCE_LIMITS),
    }
    return agent


def filesystem_rows() -> list[dict]:
    from .vault import _PREFIXES

    purpose = {
        "workspace": "Working files Zenolith may edit.",
        "projects": "Project files in approved storage.",
        "drafts": "Unsent drafts, including Moltbook drafts under moltbook/drafts.",
        "downloads": "Downloaded working files.",
        "cache": "Disposable cache.",
        "temporary": "Temporary files.",
        "knowledge": "Retrieved notes with source labels.",
        "training-data/raw": "Original training files. Proposal only.",
        "training-data": "Derived training sets. Proposal only. The milestone ledger records examples and does not train a model.",
        "memory/inbox": "Append-only new observations.",
        "memory/proposals": "Proposed memory and file changes.",
        "memory/personal-memory.db": "Long-term personal memory database. Core locked.",
        "memory/personal": "Long-term personal memory. Core locked.",
        "memory/relationship-memory": "Relationship memory. Core locked.",
        "memory/relationship": "Relationship memory. Core locked.",
        "memory/conversation-history.db": "Append-only conversation turns.",
        "memory/working-memory": "Session working memory.",
        "memory/working": "Session working memory.",
        "identity": "Identity, sentience form, and values. Core locked.",
        "model/ZenolithAI-1.1-15B-model": "Model weights. Core locked. Not installed yet.",
        "model/tokenizer": "Tokenizer files. Core locked. Not installed yet.",
        "model/adapters": "Adapters. Core locked. Not installed yet.",
        "model": "Weights, tokenizer, adapters, and the model card. Core locked.",
        "system/config": "Companion configuration. Proposal only.",
        "system/scheduler.db": "Scheduler database. The scheduler may write it.",
        "system/scheduler": "Scheduler files. The scheduler may write them.",
        "indexes/vector": "Embedding index. Empty until a checkpoint is measured. Working files use a separate term index.",
        "system/permissions.json": "Permission rules. Core locked.",
        "system/tool-allowlist.json": "Tool allowlist. Core locked.",
        "system/external-accounts.json": "External account names. Core locked. Not a login.",
        "logs": "Append-only audit logs.",
        "backups": "Restorable backups. Not deleted by Zenolith.",
        "indexes": "Search indexes Zenolith may rebuild.",
        "moltbook/drafts": "Unsent Moltbook drafts.",
        "music-production": "Ableton and audio working files.",
        "skills": "Skill packages. Activation stays proposal-only.",
        "sub-agents": "Sub-agent workspaces.",
    }
    rows = []
    for path, access in _PREFIXES:
        rows.append(
            {
                "path": path,
                "purpose": purpose.get(path, path),
                "owner": "ZenolithAI",
                "access": access,
                "backup": "versioned" if access in {"core-locked", "propose-only", "read-index"} else "snapshot",
                "retention": "session" if path in {"cache", "temporary"} else "keep",
            }
        )
    return rows


class Governor:
    """Hold a mode change long enough that a brief Alt-Tab does not unload the model."""

    def __init__(self, hold_seconds: float = 20):
        self.mode = "active"
        self.hold_seconds = hold_seconds
        self._pending = ""
        self._pending_at = 0.0

    def manual(self, mode: str) -> str:
        if mode not in MODES:
            raise RuntimeDenied("Unknown mode.")
        self.mode = mode
        self._pending = ""
        return self.mode

    def observe(self, *, game: bool, now: float) -> str:
        desired = "game-focus" if game else "active"
        if desired == self.mode:
            self._pending = ""
            return self.mode
        if self._pending != desired:
            self._pending = desired
            self._pending_at = now
            return self.mode
        if now - self._pending_at >= self.hold_seconds:
            self.mode = desired
            self._pending = ""
        return self.mode


_EXE_FORBIDDEN = frozenset('\\/:*?"<>|')


def game_exe_basename(name: str) -> str:
    """Accept one exe file name, such as game.exe. Reject paths and other suffixes."""
    if not isinstance(name, str):
        raise RuntimeDenied("A game name must be a single .exe file name.")
    text = name.strip()
    leaf = os.path.basename(text.replace("/", "\\"))
    if not text or len(text) > 255 or leaf != text:
        raise RuntimeDenied("A game name must be a single .exe file name.")
    if any(ord(char) < 32 or char in _EXE_FORBIDDEN for char in text):
        raise RuntimeDenied("A game name must be a single .exe file name.")
    if not text.lower().endswith(".exe"):
        raise RuntimeDenied("A game name must be a single .exe file name.")
    stem = text[:-4]
    if not stem or stem in {".", ".."}:
        raise RuntimeDenied("A game name must be a single .exe file name.")
    return text.lower()


def game_exe_names(conn) -> list[str]:
    raw = get_setting(conn, "runtime.game_exes")
    if not raw:
        return []
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str) and item]


def set_game_exe_names(conn, names: list[str]) -> list[str]:
    if not isinstance(names, list):
        raise RuntimeDenied("A game name must be a single .exe file name.")
    cleaned: list[str] = []
    seen: set[str] = set()
    for name in names:
        base = game_exe_basename(name)
        if base not in seen:
            seen.add(base)
            cleaned.append(base)
    set_setting(conn, "runtime.game_exes", json.dumps(cleaned))
    _reset_governor(conn)
    return cleaned


def foreground_exe_is_listed(exe_name: str, names: list[str]) -> bool:
    """True when the foreground image file name is on the explicit list."""
    if not isinstance(exe_name, str) or not names:
        return False
    foreground = os.path.basename(exe_name.strip().replace("/", "\\")).lower()
    if not foreground.endswith(".exe") or foreground == ".exe":
        return False
    allowed: set[str] = set()
    for item in names:
        if not isinstance(item, str):
            continue
        text = item.strip()
        leaf = os.path.basename(text.replace("/", "\\")).lower()
        if leaf != text.lower():
            continue
        if leaf.endswith(".exe") and leaf != ".exe":
            allowed.add(leaf)
    return foreground in allowed


def _fresh_governor(mode: str) -> Governor:
    governor = Governor()
    governor.manual(mode)
    return governor


def _load_governor(conn) -> tuple[Governor, bool]:
    """Foreground hold only. Speech enters and wakes without waiting on this clock."""
    governor = Governor()
    raw = get_setting(conn, "runtime.governor")
    if not raw:
        return governor, False
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return governor, False
    if not isinstance(value, dict):
        return governor, False
    mode = value.get("mode") or "active"
    governor.mode = mode if mode in {"active", "game-focus"} else "active"
    pending = value.get("pending") or ""
    governor._pending = pending if pending in {"active", "game-focus"} else ""
    try:
        governor._pending_at = float(value.get("pending_at") or 0)
    except (TypeError, ValueError):
        governor._pending_at = 0.0
    return governor, bool(value.get("suppress"))


def _save_governor(conn, governor: Governor, *, suppress: bool) -> None:
    set_setting(
        conn,
        "runtime.governor",
        json.dumps(
            {
                "mode": governor.mode if governor.mode in {"active", "game-focus"} else "active",
                "pending": governor._pending if governor._pending in {"active", "game-focus"} else "",
                "pending_at": float(governor._pending_at or 0),
                "suppress": bool(suppress),
            }
        ),
    )


def _reset_governor(conn) -> None:
    _, suppress = _load_governor(conn)
    if snapshot(conn)["mode"] == "game-focus" and get_setting(conn, "runtime.game_focus_source") == "foreground":
        governor = _fresh_governor("game-focus")
    else:
        governor = _fresh_governor("active")
    _save_governor(conn, governor, suppress=suppress)


def observe_foreground_game(conn, *, game: bool, now: float | None = None) -> dict:
    """Hold a listed-game reading before entering, and before waking to the previous mode.

    An empty exe list does not change mode. The exe name is not written to the chat log.
    Speech still enters and wakes immediately, outside this hold.
    """
    if not game_exe_names(conn):
        return snapshot(conn)
    if now is None:
        now = time.time()
    governor, suppress = _load_governor(conn)
    if not game and suppress:
        suppress = False
    if game and suppress:
        _save_governor(conn, governor, suppress=True)
        return snapshot(conn)
    before = governor.mode
    after = governor.observe(game=bool(game), now=now)
    _save_governor(conn, governor, suppress=suppress)
    if after == before:
        return snapshot(conn)
    state = snapshot(conn)
    if after == "game-focus":
        if state["mode"] == "game-focus":
            return state
        return enter_game_focus(conn, source="foreground")
    if state["mode"] == "game-focus" and get_setting(conn, "runtime.game_focus_source") == "foreground":
        return wake(conn, reason="foreground")
    return snapshot(conn)


def queued_jobs(conn) -> list[dict]:
    raw = get_setting(conn, "runtime.queue")
    if not raw:
        return []
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return []
    return value if isinstance(value, list) else []
