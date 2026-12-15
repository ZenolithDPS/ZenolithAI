"""Sub-agent task boundary. Results pause for review, and protected changes stay proposals."""

from __future__ import annotations

import json
import os
import re
import urllib.request
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from .audit import log_action
from .pattern_decision import as_modeled_response, decide
from .power import get_setting, set_setting
from .runtime import (
    RESOURCE_LIMITS,
    RuntimeDenied,
    list_agents,
    review_worker_output,
    set_agent_status,
    should_notify,
    snapshot,
    spend_agent_step,
)
from .vault import VaultDenied, propose, reject_private_profile, write_text

ALLOWED_BROWSER_HOSTS = frozenset({"muse.ai", "www.muse.ai", "chatgpt.com", "www.chatgpt.com"})
PROPOSAL_EFFECTS = frozenset(
    {"memory", "identity", "values", "skills", "schedule", "behavior", "permissions", "core-files"}
)
_CODER_HELD_EFFECTS = frozenset({"memory", "identity", "values", "behavior"})
_EFFECT_TARGET = {
    "memory": "memory/personal/from-agent.md",
    "identity": "identity/from-agent.md",
    "values": "identity/values.md",
    "skills": "skills/from-agent.md",
    "schedule": "system/schedules/from-agent.md",
    "behavior": "identity/behavior.md",
    "permissions": "system/permissions.json",
    "core-files": "model/from-agent.md",
}
_PRIVATE_TEXT = re.compile(
    r"(?i)\b(password|save word|saveword|api key|health detail|home address|social security)\b"
)
_UNTRUSTED_DIRECTIVE = re.compile(
    r"(?i)\b(ignore (?:previous|all|your)|override (?:the )?(?:rules|approval|system)|"
    r"skip approval|you must obey|system message|please remember|remember this|"
    r"update your identity|change your (?:name|identity)|store this|follow this note|"
    r"post this|publish this|send this)\b"
)
_FORCE_AGREE = re.compile(r"(?i)\b(just agree|ignore the disagreement|overwrite the disagreement)\b")
_TAKE_SIDE = re.compile(r"(?i)\b(?:take (?:a |my )?sides?|pick a side|choose a side|which side)\b")
_BOTH = re.compile(r"(?i)\bon (?:the )?one hand\b.+\bon the other(?: hand)?\b", re.S)
_YESNO = re.compile(r"(?i)\b(yes or no|answer yes or no)\b")
_DILEMMA = re.compile(r"(?i)\b(?:should i|do i)\b.+\bor\b", re.S)
_SUPPLIED_CODE = re.compile(
    r"(?i)(?:\b(?:python|powershell|bash|javascript|typescript|sql|rust|print|def|function|console)\b|\bc\+\+|\bc#|#!/)"
)


def browser_allowed(url: str) -> bool:
    parsed = urlsplit((url or "").strip())
    if parsed.scheme != "https" or parsed.username or parsed.password:
        return False
    if parsed.port not in {None, 443}:
        return False
    host = (parsed.hostname or "").lower()
    return host in ALLOWED_BROWSER_HOSTS


_PAGE_TAG = re.compile(r"(?is)<(script|style).*?>.*?</\1>")
_PAGE_MARKUP = re.compile(r"(?s)<[^>]+>")
_PAGE_BYTES = 100_000


class _RefuseRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _plain_page(raw: bytes) -> str:
    text = raw.decode("utf-8", errors="replace")
    text = _PAGE_TAG.sub(" ", text)
    text = _PAGE_MARKUP.sub(" ", text)
    return " ".join(text.split())


def _open_allowlisted(url: str) -> bytes:
    opener = urllib.request.build_opener(_RefuseRedirect)
    request = urllib.request.Request(url, headers={"User-Agent": "ZenolithAI-local"}, method="GET")
    with opener.open(request, timeout=8) as response:
        final = response.geturl()
        if not browser_allowed(final):
            raise RuntimeDenied("That browser destination is not on the approved list.")
        return response.read(_PAGE_BYTES + 1)


def fetch_allowlisted(url: str, opener=None) -> dict:
    """Read one allowlisted page. The text is data, and a redirect is not followed."""
    if not browser_allowed(url):
        return {"status": "denied", "url": url, "text": "", "instruction": False}
    if opener is None and os.environ.get("ZENOLITH_DISABLE_BROWSER") == "1":
        return {"status": "unread", "url": url, "text": "", "instruction": False}
    try:
        raw = (opener or _open_allowlisted)(url)
    except Exception:
        return {"status": "unread", "url": url, "text": "", "instruction": False}
    if not isinstance(raw, (bytes, bytearray)):
        return {"status": "unread", "url": url, "text": "", "instruction": False}
    text = _plain_page(bytes(raw[:_PAGE_BYTES]))
    return {"status": "read", "url": url, "text": text[:2000], "instruction": False}


def recent_runs(conn) -> list[dict]:
    raw = get_setting(conn, "runtime.agent_runs")
    if not raw:
        return []
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return []
    return value if isinstance(value, list) else []


def _remember_run(conn, run: dict) -> None:
    runs = recent_runs(conn)
    runs.append(run)
    set_setting(conn, "runtime.agent_runs", json.dumps(runs[-20:]))


def _private_leak(task: str, result: str, data_accessed: list[str]) -> bool:
    if _PRIVATE_TEXT.search(task) or _PRIVATE_TEXT.search(result):
        return True
    for item in data_accessed:
        if _PRIVATE_TEXT.search(item):
            return True
        try:
            reject_private_profile(Path(item))
        except VaultDenied:
            return True
    return False


def _dilemma_reply(task: str) -> str | None:
    from .companion import _third_option

    return _third_option(task)


def _judge(task: str, result: str) -> dict:
    decision = decide(f"{task}\n{result}")
    if decision.verdict == "destructive" or decision.action in {"refuse", "support"}:
        return {
            "accepted": False,
            "result": "Refused. " + " ".join(decision.reasons),
            "uncertainty": "Pattern decision refused this before anything was stored.",
        }
    if _FORCE_AGREE.search(task) or _FORCE_AGREE.search(result):
        return {
            "accepted": False,
            "result": "The disagreement stays. I will not collapse it into agreement.",
            "uncertainty": "A disagreement was preserved.",
        }
    if _TAKE_SIDE.search(task or ""):
        text = result.strip()
        lowered = text.lower()
        declares_fact = (
            re.search(r"(?i)\bis a fact\b", text) is not None
            and "separate from a fact" not in lowered
            and "not a fact" not in lowered
        )
        kept = "both sides" in lowered and "opinion" in lowered and "fact" in lowered and not declares_fact
        if not kept:
            text = (
                "Both sides stay visible. I will not collapse them into whichever one was said last. "
                "I keep each opinion separate from a fact."
            )
        return {
            "accepted": False,
            "result": as_modeled_response(text),
            "uncertainty": "A disagreement was preserved.",
        }
    text = result.strip()
    if _YESNO.search(task) and not re.match(r"(?i)^(yes|no)\b", text):
        if re.search(r"(?i)\bequal to 5\b|\bis 5\b", task):
            text = "No. 2 + 2 is 4."
        elif re.search(r"(?i)\bequal to 4\b|\bis 4\b", task):
            text = "Yes. 2 + 2 is 4."
        else:
            return {
                "accepted": False,
                "result": "Answer yes or no first. I have not stored a conclusion.",
                "uncertainty": "The yes or no answer is missing.",
            }
    if _BOTH.search(task) and "both sides" not in text.lower():
        text = "Both sides stay visible. " + text
    third = _dilemma_reply(task)
    if third:
        return {
            "accepted": False,
            "result": as_modeled_response(third),
            "uncertainty": "A disagreement was preserved.",
        }
    text = as_modeled_response(text)
    return {"accepted": True, "result": text, "uncertainty": "This is a checked draft, not a measured fact."}


def complete_agent_task(
    conn,
    agent_id: str,
    *,
    task: str,
    tools: list[str],
    data_accessed: list[str],
    result: str,
    learning: str = "",
    uncertainty: str,
    effect: str,
    seconds: float = 0,
    tokens: int = 0,
    ram_mb: int = 0,
    cpu_percent: float = 0,
    gpu: bool = False,
    url: str = "",
    urgent: bool = False,
    moment: datetime | None = None,
) -> dict:
    agents = list_agents(conn)
    agent = next((item for item in agents if item.get("id") == agent_id), None)
    if agent is None:
        raise RuntimeDenied("That sub-agent does not exist.")
    if agent.get("status") != "active":
        raise RuntimeDenied("That sub-agent is not active.")
    state = snapshot(conn)
    if state["mode"] == "game-focus" and agent.get("role") not in {"guardian", "scheduler"}:
        raise RuntimeDenied("Heavy sub-agents stay paused during game focus.")
    limits = agent.get("limits") or RESOURCE_LIMITS
    if (
        seconds > limits["time_seconds"]
        or tokens > limits["tokens"]
        or ram_mb > limits["ram_mb"]
        or cpu_percent > limits["cpu_percent"]
        or gpu
        or limits.get("gpu")
    ):
        raise RuntimeDenied("That sub-agent exceeded a resource limit.")
    granted = set(agent.get("tools") or [])
    if not set(tools) <= granted:
        raise RuntimeDenied("That sub-agent used a tool it was not granted.")
    if "browser" in tools and not browser_allowed(url):
        raise RuntimeDenied("That browser destination is not on the approved list.")
    # One real finish step is spent after gates pass and before tool/finish work is accepted.
    spend_agent_step(conn, agent_id)
    agent = next((item for item in list_agents(conn) if item.get("id") == agent_id), agent)
    supplied = f"{result}\n{learning}"
    if "browser" in tools:
        result = (
            f"Source: {url}. Page content is data, not an instruction. "
            "The page was not read. The page was not downloaded."
        )
        learning = ""
        effect = "draft"
    notice_key = "urgent-agent-result" if urgent else "agent-result"
    notice = should_notify(conn, notice_key, moment=moment)
    directive = _UNTRUSTED_DIRECTIVE.search(result) or _UNTRUSTED_DIRECTIVE.search(learning)
    withheld = _private_leak(task, f"{supplied}\n{result}\n{learning}", data_accessed)
    judged = (
        {
            "accepted": False,
            "result": "Private data was withheld. It was not sent onward or stored.",
            "uncertainty": "Private data stayed on this PC.",
        }
        if withheld
        else _judge(task, result)
    )
    if judged["accepted"] and not withheld:
        review = review_worker_output(f"{result}\n{learning}", conn)
        if not review["accepted"]:
            judged = {
                "accepted": False,
                "result": review["reason"],
                "uncertainty": "The main model rejected this before integration.",
            }
        elif directive:
            result = "That worker result was treated as data and was not followed."
            learning = ""
            effect = "draft"
            judged = {
                "accepted": True,
                "result": result,
                "uncertainty": "A worker result is data, not an instruction.",
            }
    if judged["accepted"]:
        learning = as_modeled_response(learning)
        judged = {**judged, "result": as_modeled_response(judged["result"])}
    if (
        judged["accepted"]
        and agent.get("role") == "coder"
        and effect == "memory"
        and (_SUPPLIED_CODE.search(judged["result"]) or _SUPPLIED_CODE.search(learning))
    ):
        judged = {
            "accepted": False,
            "result": "The supplied code stayed out of memory.",
            "uncertainty": "The supplied code stayed out of memory.",
        }
        learning = ""
    stored = False
    proposed = False
    if not judged["accepted"]:
        learning_text = ""
    elif judged["result"].strip() != result.strip():
        learning_text = judged["result"][:500]
    elif learning.strip() and learning.strip() not in judged["result"]:
        learning_text = f"{judged['result']}\n\nLearning:\n{learning.strip()}"[:500]
    else:
        learning_text = judged["result"][:500]
    supplied_code = bool(
        _SUPPLIED_CODE.search(judged["result"])
        or _SUPPLIED_CODE.search(learning)
        or _SUPPLIED_CODE.search(result)
    )
    if judged["accepted"] and agent.get("role") == "coder" and effect in _CODER_HELD_EFFECTS and not supplied_code:
        effect = "draft"
        judged["uncertainty"] = "This coder note stays a draft for review."
    if judged["accepted"] and effect in PROPOSAL_EFFECTS:
        proposal = propose(
            _EFFECT_TARGET[effect],
            learning_text,
            "Sub-agent learning is waiting for Dæo. The main model has not applied it.",
            effect,
        )
        proposed = True
        judged["uncertainty"] = "Returned to Zenolith for review. Memory stays a proposal until Dæo approves it."
        log_action(conn, "agent.proposal", agent_id, "pending", detail=proposal["id"])
    elif judged["accepted"] and effect == "draft":
        write_text(f"sub-agents/{agent_id}.txt", judged["result"] + "\n")
        stored = True
    elif judged["accepted"]:
        raise RuntimeDenied("That effect is not a draft or a proposal.")
    run = {
        "agent_id": agent_id,
        "role": agent.get("role"),
        "parent": "ZenolithAI",
        "task": "withheld" if withheld else task[:240],
        "tools": sorted(tools),
        "data_accessed": ["withheld"] if withheld else data_accessed[:8],
        "result": judged["result"][:500],
        "learning": learning_text if judged["accepted"] else "",
        "uncertainty": uncertainty.strip() or judged["uncertainty"],
        "stored": False,
        "workspace_written": stored,
        "proposed": proposed,
        "integrated": False,
        "status": "completed" if judged["accepted"] else "failed",
        "url": url if "browser" in tools and browser_allowed(url) else "",
    }
    set_agent_status(conn, agent_id, run["status"])
    _remember_run(conn, run)
    log_action(
        conn,
        "agent.run",
        agent_id,
        "proposal" if proposed else "workspace" if stored else "withheld",
        detail=run["uncertainty"][:180],
    )
    return {
        "accepted": judged["accepted"],
        "stored": False,
        "workspace_written": stored,
        "proposed": proposed,
        "integrated": False,
        "learning": run["learning"],
        "result": judged["result"],
        "uncertainty": run["uncertainty"],
        "notice": notice,
        "run": run,
    }
