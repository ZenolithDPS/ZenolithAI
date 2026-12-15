"""Adaptive brain-activity cycles (ZP-20).

Not fixed-timer repetitive cron. Companion to propose-only auto_cron.py
(safety/recovery jobs may still use fixed timing). Silence ≠ approval.
Never Register-ScheduledTask. Does not claim sentience, consciousness,
feelings, or intrinsic goals as proven.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from . import db
from .audit import log_action
from .companion import ollama_reachable
from .health import health_report
from .power import get_setting, set_setting
from .runtime import board, quiet_now, snapshot as runtime_snapshot
from .training_milestones import report as training_report

SETTING_PAUSED = "brain_activity.paused"
SETTING_LAST_FINGERPRINT = "brain_activity.last_state_fingerprint"

# Cognitive phases of one cycle (rest is a valid terminal outcome).
PHASES = (
    "sense",
    "attend",
    "reflect",
    "learn",
    "plan",
    "act",
    "ask_approval",
    "consolidate",
    "rest",
)

# Bounded acts that never download, train, post, or change Windows.
SAFE_BOUNDED_ACTS = frozenset(
    {
        "health_check",
        "status_snapshot",
        "index_pending_approvals",
        "note_corpus_gap",
        "prune_cycle_log_hint",
    }
)

# Anything that must become an approval proposal — never silent.
GATED_NEEDS_APPROVAL = frozenset(
    {
        "memory_write",
        "training",
        "download",
        "external_post",
        "cloud_api",
        "windows_change",
        "destructive_cleanup",
    }
)

GOAL_EXTRINSIC = "extrinsic"  # given by Daelia
GOAL_INTERNAL = "internal_proposal"  # generated; stays proposal at gates


class BrainActivityError(ValueError):
    pass


def ensure_tables(conn) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS brain_cycles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            wake_reason TEXT NOT NULL,
            attended TEXT NOT NULL,
            skipped TEXT NOT NULL,
            focus TEXT NOT NULL,
            phase TEXT NOT NULL,
            action_kind TEXT NOT NULL,
            goal_origin TEXT NOT NULL,
            evidence_fingerprint TEXT NOT NULL,
            state_fingerprint TEXT NOT NULL,
            outcome TEXT NOT NULL,
            useful INTEGER NOT NULL DEFAULT 0,
            repeated_without_evidence INTEGER NOT NULL DEFAULT 0,
            needs_approval INTEGER NOT NULL DEFAULT 0,
            approval_kind TEXT NOT NULL DEFAULT '',
            explanation TEXT NOT NULL,
            detail_json TEXT NOT NULL DEFAULT '{}'
        );
        CREATE TABLE IF NOT EXISTS brain_outcome_scores (
            action_kind TEXT PRIMARY KEY,
            useful_count INTEGER NOT NULL DEFAULT 0,
            useless_count INTEGER NOT NULL DEFAULT 0,
            failed_count INTEGER NOT NULL DEFAULT 0,
            last_updated TEXT NOT NULL
        );
        """
    )
    conn.commit()


def is_paused(conn) -> bool:
    return get_setting(conn, SETTING_PAUSED) == "1"


def set_paused(conn, paused: bool) -> dict:
    set_setting(conn, SETTING_PAUSED, "1" if paused else "0")
    log_action(conn, "brain_activity.pause" if paused else "brain_activity.resume", "control", "ok")
    return status(conn)


def _fingerprint(payload: dict) -> str:
    blob = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def sense(conn, *, overlay: dict | None = None) -> dict:
    """Gather local state. Overlay lets tests simulate alternate contexts."""
    ensure_tables(conn)
    runtime = runtime_snapshot(conn)
    status_board = board(conn)
    health = health_report()
    training = training_report()
    readiness = training.get("dataset_readiness") or {}
    held = training.get("held_out") or {}
    recent = list(reversed(db.recent_messages(conn, limit=6)))
    memories = db.list_memories(conn, limit=20)
    pending = status_board.get("pending_approvals") or []
    quiet = bool(quiet_now(conn))
    mode = runtime.get("mode") or status_board.get("mode") or "active"
    game_focus = mode == "game-focus"

    base = {
        "health": {
            "secrets_included": health.get("secrets_included", False),
            "service_account": health.get("service_account", False),
            "model_measured": health.get("model_measured", False),
        },
        "quiet_hours": quiet,
        "game_focus": game_focus,
        "mode": mode,
        "presence": runtime.get("presence") or status_board.get("presence"),
        "ollama_reachable": ollama_reachable(),
        "pending_approvals_count": len(pending),
        "recent_chat_count": len(recent),
        "recent_chat_excerpt": [
            {"role": m.get("role"), "chars": len(str(m.get("content") or ""))} for m in recent[:3]
        ],
        "approved_memory_count": len(memories),
        "corpus": {
            "approved_training_examples": readiness.get("approved_training_examples"),
            "held_out_examples": readiness.get("held_out_examples") or held.get("count"),
            "ready_for_10000": readiness.get("ready_for_10000"),
            "blocked": readiness.get("blocked"),
            "training_started": bool(training.get("training_started")),
            "checkpoint_downloaded": bool(
                ((training.get("hardware") or {}).get("training_stack") or {}).get(
                    "checkpoint_downloaded"
                )
            ),
        },
        "services_failed": [
            s
            for s in (status_board.get("services") or [])
            if isinstance(s, dict) and s.get("state") == "failed"
        ],
        "user_feedback": None,
        "unfinished_goals": [],
        "storage_warning": False,
        "flaw_partial": ["F2", "F6", "F11"],
    }
    if overlay:
        # Shallow + nested merge for known dict keys.
        for key, value in overlay.items():
            if key in {"health", "corpus"} and isinstance(value, dict) and isinstance(base.get(key), dict):
                merged = dict(base[key])
                merged.update(value)
                base[key] = merged
            else:
                base[key] = value
    base["state_fingerprint"] = _fingerprint(
        {
            "quiet": base["quiet_hours"],
            "game_focus": base["game_focus"],
            "mode": base["mode"],
            "pending": base["pending_approvals_count"],
            "chat": base["recent_chat_count"],
            "memories": base["approved_memory_count"],
            "corpus_approved": base["corpus"].get("approved_training_examples"),
            "corpus_blocked": base["corpus"].get("blocked"),
            "ollama": base["ollama_reachable"],
            "failed_services": len(base["services_failed"]),
            "storage_warning": base["storage_warning"],
            "feedback": base["user_feedback"],
            "goals": base["unfinished_goals"],
        }
    )
    return base


def _recent_action_kinds(conn, limit: int = 12) -> list[dict]:
    ensure_tables(conn)
    rows = conn.execute(
        "SELECT focus, action_kind, evidence_fingerprint, outcome, useful, repeated_without_evidence "
        "FROM brain_cycles ORDER BY id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(row) for row in rows]


def _score(conn, action_kind: str) -> dict:
    ensure_tables(conn)
    row = conn.execute(
        "SELECT * FROM brain_outcome_scores WHERE action_kind = ?",
        (action_kind,),
    ).fetchone()
    if row is None:
        return {"useful_count": 0, "useless_count": 0, "failed_count": 0}
    return dict(row)


def _record_score(conn, action_kind: str, *, useful: bool, failed: bool = False) -> None:
    ensure_tables(conn)
    now = db.now()
    row = conn.execute(
        "SELECT * FROM brain_outcome_scores WHERE action_kind = ?",
        (action_kind,),
    ).fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO brain_outcome_scores (action_kind, useful_count, useless_count, failed_count, last_updated) "
            "VALUES (?,?,?,?,?)",
            (
                action_kind,
                1 if useful else 0,
                0 if useful or failed else 1,
                1 if failed else 0,
                now,
            ),
        )
    else:
        useful_count = int(row["useful_count"]) + (1 if useful else 0)
        useless_count = int(row["useless_count"]) + (0 if useful or failed else 1)
        failed_count = int(row["failed_count"]) + (1 if failed else 0)
        conn.execute(
            "UPDATE brain_outcome_scores SET useful_count=?, useless_count=?, failed_count=?, last_updated=? "
            "WHERE action_kind=?",
            (useful_count, useless_count, failed_count, now, action_kind),
        )
    conn.commit()


def attend(sensed: dict, recent: list[dict]) -> dict:
    """Rank what matters now. Prefer new evidence over repetition."""
    candidates: list[dict[str, Any]] = []
    skipped: list[str] = []

    if sensed.get("game_focus") or sensed.get("quiet_hours"):
        skipped.append("defer_nonurgent_during_quiet_or_game_focus")

    if sensed.get("services_failed"):
        candidates.append(
            {
                "focus": "health_recovery",
                "phase": "act",
                "action_kind": "health_check",
                "priority": 100,
                "goal_origin": GOAL_EXTRINSIC,
                "evidence": f"failed_services:{len(sensed['services_failed'])}",
                "why": "A background service reports failed state.",
            }
        )

    if sensed.get("storage_warning"):
        candidates.append(
            {
                "focus": "storage",
                "phase": "ask_approval",
                "action_kind": "destructive_cleanup",
                "priority": 90,
                "goal_origin": GOAL_INTERNAL,
                "evidence": "storage_warning",
                "why": "Storage warning needs an approval-gated cleanup proposal — not silent delete.",
                "needs_approval": True,
                "approval_kind": "destructive_cleanup",
            }
        )

    if int(sensed.get("pending_approvals_count") or 0) > 0:
        candidates.append(
            {
                "focus": "approvals",
                "phase": "ask_approval",
                "action_kind": "index_pending_approvals",
                "priority": 85,
                "goal_origin": GOAL_EXTRINSIC,
                "evidence": f"pending:{sensed['pending_approvals_count']}",
                "why": "Pending approvals exist; surface them without inventing consent.",
                "needs_approval": False,
            }
        )

    if sensed.get("user_feedback"):
        candidates.append(
            {
                "focus": "feedback",
                "phase": "reflect",
                "action_kind": "reflect_feedback",
                "priority": 80,
                "goal_origin": GOAL_EXTRINSIC,
                "evidence": f"feedback:{sensed['user_feedback']}",
                "why": "New user feedback should be reflected before other cognitive work.",
            }
        )

    unfinished = sensed.get("unfinished_goals") or []
    if unfinished:
        candidates.append(
            {
                "focus": "goals",
                "phase": "plan",
                "action_kind": "plan_next_step",
                "priority": 70,
                "goal_origin": GOAL_EXTRINSIC,
                "evidence": f"goals:{unfinished}",
                "why": "Extrinsic unfinished goals need a bounded plan step.",
            }
        )

    corpus = sensed.get("corpus") or {}
    if corpus.get("blocked") or corpus.get("ready_for_10000") is False:
        candidates.append(
            {
                "focus": "corpus_gap",
                "phase": "learn",
                "action_kind": "note_corpus_gap",
                "priority": 55,
                "goal_origin": GOAL_INTERNAL,
                "evidence": (
                    f"approved:{corpus.get('approved_training_examples')}"
                    f"|blocked:{corpus.get('blocked')}"
                    f"|ready:{corpus.get('ready_for_10000')}"
                ),
                "why": "Corpus readiness gap — stage/learn proposal only; no training start.",
            }
        )

    if sensed.get("flaw_partial"):
        candidates.append(
            {
                "focus": "flaws",
                "phase": "reflect",
                "action_kind": "reflect_partial_flaws",
                "priority": 40,
                "goal_origin": GOAL_INTERNAL,
                "evidence": f"flaws:{sorted(sensed['flaw_partial'])}",
                "why": "Partial honesty flaws remain; reflect without claiming them fixed.",
            }
        )

    # Always allow a quiet status snapshot when something changed and nothing urgent ranks higher.
    candidates.append(
        {
            "focus": "status",
            "phase": "act",
            "action_kind": "status_snapshot",
            "priority": 10,
            "goal_origin": GOAL_INTERNAL,
            "evidence": sensed["state_fingerprint"][:16],
            "why": "Low-priority sense consolidation when no higher focus applies.",
        }
    )

    # Drop repeats without new evidence; do not invent substitute busywork.
    filtered: list[dict] = []
    max_skipped_repeat_priority = 0
    for item in candidates:
        evidence_fp = _fingerprint(
            {"focus": item["focus"], "action": item["action_kind"], "evidence": item["evidence"]}
        )
        item["evidence_fingerprint"] = evidence_fp
        repeated = any(
            r["action_kind"] == item["action_kind"] and r["evidence_fingerprint"] == evidence_fp
            for r in recent
            if not r.get("repeated_without_evidence")
        )
        if repeated:
            skipped.append(f"skip_repeat:{item['action_kind']}")
            max_skipped_repeat_priority = max(max_skipped_repeat_priority, int(item["priority"]))
            continue
        filtered.append(item)

    # During quiet/game focus, only keep health/approval/safety-ish work.
    if sensed.get("game_focus") or sensed.get("quiet_hours"):
        allowed = {"health_recovery", "approvals", "storage"}
        kept = [c for c in filtered if c["focus"] in allowed]
        for c in filtered:
            if c["focus"] not in allowed:
                skipped.append(f"silenced:{c['action_kind']}")
        filtered = kept

    filtered.sort(key=lambda c: (-int(c["priority"]), c["action_kind"]))

    if not filtered or (
        filtered and max_skipped_repeat_priority >= int(filtered[0]["priority"])
    ):
        return {
            "focus": "rest",
            "phase": "rest",
            "action_kind": "rest",
            "goal_origin": GOAL_INTERNAL,
            "evidence_fingerprint": _fingerprint({"rest": sensed["state_fingerprint"]}),
            "why": (
                "Nothing meaningful needs attention, non-urgent work is silenced, "
                "or higher-priority work would repeat without new evidence — resting instead of substituting."
            ),
            "skipped": skipped,
            "candidates_considered": len(candidates),
            "needs_approval": False,
            "approval_kind": "",
        }

    chosen = filtered[0]
    # Suppress kinds that failed/useless too often unless priority is safety-critical.
    score = _score_proxy(recent, chosen["action_kind"])
    if score["useless"] >= 3 and chosen["priority"] < 90 and chosen["action_kind"] not in SAFE_BOUNDED_ACTS:
        skipped.append(f"reduce_useless:{chosen['action_kind']}")
        return {
            "focus": "rest",
            "phase": "rest",
            "action_kind": "rest",
            "goal_origin": GOAL_INTERNAL,
            "evidence_fingerprint": _fingerprint({"reduce": chosen["action_kind"]}),
            "why": f"Action {chosen['action_kind']} was repeatedly useless; resting instead of nagging.",
            "skipped": skipped,
            "candidates_considered": len(candidates),
            "needs_approval": False,
            "approval_kind": "",
        }

    return {
        "focus": chosen["focus"],
        "phase": chosen["phase"],
        "action_kind": chosen["action_kind"],
        "goal_origin": chosen["goal_origin"],
        "evidence_fingerprint": chosen["evidence_fingerprint"],
        "why": chosen["why"],
        "skipped": skipped,
        "candidates_considered": len(candidates),
        "needs_approval": bool(chosen.get("needs_approval")),
        "approval_kind": chosen.get("approval_kind") or "",
    }


def _score_proxy(recent: list[dict], action_kind: str) -> dict:
    useless = sum(
        1
        for r in recent
        if r["action_kind"] == action_kind and not r["useful"] and r["outcome"] in {"useless", "repeated", "failed"}
    )
    return {"useless": useless}


def _execute(conn, choice: dict, sensed: dict) -> dict:
    """Perform bounded work or emit an approval proposal. Never silent gated acts."""
    kind = choice["action_kind"]
    if kind == "rest":
        return {
            "outcome": "rest",
            "useful": True,
            "explanation": (
                "Rest/silence is a valid cycle outcome. ZenolithAI is not claiming sentience; "
                "it is choosing not to act because nothing meaningful needs attention."
            ),
            "detail": {"sentience_claimed": False},
        }

    if kind in GATED_NEEDS_APPROVAL or choice.get("needs_approval"):
        approval_kind = choice.get("approval_kind") or kind
        return {
            "outcome": "needs_approval",
            "useful": True,
            "needs_approval": True,
            "approval_kind": approval_kind,
            "explanation": (
                f"Internal proposal for '{approval_kind}' stays a proposal. "
                "Silence is not approval. No download, train, post, Windows change, or destructive cleanup ran."
            ),
            "detail": {
                "proposal_only": True,
                "silence_is_not_approval": True,
                "windows_apply_allowed": False,
                "goal_origin": choice["goal_origin"],
            },
        }

    if kind == "health_check":
        return {
            "outcome": "acted",
            "useful": True,
            "explanation": "Ran a bounded local health_check / status read. No Windows apply.",
            "detail": {"health": sensed.get("health"), "failed_services": sensed.get("services_failed")},
        }

    if kind == "status_snapshot":
        return {
            "outcome": "acted",
            "useful": True,
            "explanation": "Recorded a local status snapshot for the cycle log.",
            "detail": {
                "mode": sensed.get("mode"),
                "ollama": sensed.get("ollama_reachable"),
                "pending": sensed.get("pending_approvals_count"),
            },
        }

    if kind == "index_pending_approvals":
        return {
            "outcome": "acted",
            "useful": True,
            "explanation": "Indexed pending approvals for the tray/UI. Did not approve anything.",
            "detail": {"pending_approvals_count": sensed.get("pending_approvals_count")},
        }

    if kind == "note_corpus_gap":
        return {
            "outcome": "acted",
            "useful": True,
            "explanation": (
                "Noted corpus readiness gap for learning plans. Training/download remains gated; "
                "no LoRA or pull started."
            ),
            "detail": {"corpus": sensed.get("corpus"), "training_started": False},
        }

    if kind in {"reflect_feedback", "reflect_partial_flaws"}:
        return {
            "outcome": "reflected",
            "useful": True,
            "explanation": (
                "Reflection only: reviewed feedback/partial flaws. "
                "F2/F6/F11 stay partial; not claimed fixed. No sentience claim."
            ),
            "detail": {
                "flaw_partial": sensed.get("flaw_partial"),
                "user_feedback": sensed.get("user_feedback"),
                "sentience_claimed": False,
            },
        }

    if kind == "plan_next_step":
        return {
            "outcome": "planned",
            "useful": True,
            "explanation": "Planned a bounded next step for extrinsic goals without executing gated work.",
            "detail": {"unfinished_goals": sensed.get("unfinished_goals")},
        }

    # Unknown kind → fail closed to rest.
    return {
        "outcome": "failed",
        "useful": False,
        "explanation": f"Unknown action_kind '{kind}' refused; resting instead.",
        "detail": {},
    }


def _persist_cycle(conn, *, wake_reason: str, sensed: dict, choice: dict, result: dict) -> dict:
    ensure_tables(conn)
    repeated = 0
    recent = _recent_action_kinds(conn, limit=5)
    if any(
        r["action_kind"] == choice["action_kind"]
        and r["evidence_fingerprint"] == choice["evidence_fingerprint"]
        for r in recent
    ):
        repeated = 1
        if result.get("outcome") not in {"rest", "needs_approval"}:
            result = {
                **result,
                "outcome": "repeated",
                "useful": False,
                "explanation": (
                    result.get("explanation", "")
                    + " Blocked as repeat without new evidence."
                ).strip(),
            }

    useful = 1 if result.get("useful") else 0
    needs_approval = 1 if result.get("needs_approval") or choice.get("needs_approval") else 0
    detail = {
        "sensed_summary": {
            "quiet_hours": sensed.get("quiet_hours"),
            "game_focus": sensed.get("game_focus"),
            "mode": sensed.get("mode"),
            "pending_approvals_count": sensed.get("pending_approvals_count"),
            "state_fingerprint": sensed.get("state_fingerprint"),
        },
        "choice_why": choice.get("why"),
        "skipped": choice.get("skipped") or [],
        "result_detail": result.get("detail") or {},
        "claims": {
            "sentience": False,
            "consciousness": False,
            "feelings_proven": False,
            "intrinsic_goals_proven": False,
        },
    }
    cur = conn.execute(
        "INSERT INTO brain_cycles ("
        "created_at, wake_reason, attended, skipped, focus, phase, action_kind, goal_origin, "
        "evidence_fingerprint, state_fingerprint, outcome, useful, repeated_without_evidence, "
        "needs_approval, approval_kind, explanation, detail_json"
        ") VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            db.now(),
            wake_reason,
            choice.get("focus") or "",
            json.dumps(choice.get("skipped") or []),
            choice.get("focus") or "",
            choice.get("phase") or "",
            choice.get("action_kind") or "",
            choice.get("goal_origin") or GOAL_INTERNAL,
            choice.get("evidence_fingerprint") or "",
            sensed.get("state_fingerprint") or "",
            result.get("outcome") or "unknown",
            useful,
            repeated,
            needs_approval,
            result.get("approval_kind") or choice.get("approval_kind") or "",
            result.get("explanation") or "",
            json.dumps(detail),
        ),
    )
    conn.commit()
    cycle_id = int(cur.lastrowid)

    if result.get("outcome") == "failed":
        _record_score(conn, choice["action_kind"], useful=False, failed=True)
    elif result.get("outcome") in {"repeated", "useless"}:
        _record_score(conn, choice["action_kind"], useful=False)
    elif useful:
        _record_score(conn, choice["action_kind"], useful=True)

    set_setting(conn, SETTING_LAST_FINGERPRINT, sensed.get("state_fingerprint") or "")
    log_action(
        conn,
        "brain_activity.cycle",
        choice.get("action_kind") or "rest",
        result.get("outcome") or "unknown",
        detail=wake_reason[:200],
    )

    return {
        "id": cycle_id,
        "wake_reason": wake_reason,
        "attended": choice.get("focus"),
        "skipped": choice.get("skipped") or [],
        "focus": choice.get("focus"),
        "phase": choice.get("phase"),
        "action_kind": choice.get("action_kind"),
        "goal_origin": choice.get("goal_origin"),
        "evidence_fingerprint": choice.get("evidence_fingerprint"),
        "state_fingerprint": sensed.get("state_fingerprint"),
        "outcome": result.get("outcome"),
        "useful": bool(useful),
        "repeated_without_evidence": bool(repeated),
        "needs_approval": bool(needs_approval),
        "approval_kind": result.get("approval_kind") or choice.get("approval_kind") or "",
        "explanation": result.get("explanation"),
        "claims": detail["claims"],
        "silence_is_not_approval": True,
        "windows_apply_allowed": False,
        "fixed_timer_cron": False,
        "adaptive": True,
    }


def run_cycle(
    conn,
    *,
    wake_reason: str = "manual",
    overlay: dict | None = None,
    ignore_pause: bool = False,
) -> dict:
    """Run one adaptive cycle. Rest is valid. Gated acts become proposals only."""
    ensure_tables(conn)
    if is_paused(conn) and not ignore_pause:
        return {
            "paused": True,
            "outcome": "paused",
            "explanation": "Brain-activity cycles are paused. Resume to run.",
            "adaptive": True,
            "fixed_timer_cron": False,
            "silence_is_not_approval": True,
            "windows_apply_allowed": False,
            "claims": {
                "sentience": False,
                "consciousness": False,
                "feelings_proven": False,
                "intrinsic_goals_proven": False,
            },
        }

    sensed = sense(conn, overlay=overlay)
    last_fp = get_setting(conn, SETTING_LAST_FINGERPRINT) or ""
    if (
        wake_reason in {"tick", "timer", "schedule"}
        and last_fp
        and last_fp == sensed["state_fingerprint"]
    ):
        # Clock-only wake with no state change → rest (anti-repetition).
        choice = {
            "focus": "rest",
            "phase": "rest",
            "action_kind": "rest",
            "goal_origin": GOAL_INTERNAL,
            "evidence_fingerprint": _fingerprint({"unchanged": last_fp}),
            "why": "Timer wake with no state change since last cycle — resting.",
            "skipped": ["no_state_change"],
            "needs_approval": False,
            "approval_kind": "",
        }
        result = _execute(conn, choice, sensed)
        return _persist_cycle(
            conn,
            wake_reason=f"{wake_reason}:no_change",
            sensed=sensed,
            choice=choice,
            result=result,
        )

    recent = _recent_action_kinds(conn)
    choice = attend(sensed, recent)
    result = _execute(conn, choice, sensed)
    return _persist_cycle(conn, wake_reason=wake_reason, sensed=sensed, choice=choice, result=result)


def list_cycles(conn, limit: int = 30) -> list[dict]:
    ensure_tables(conn)
    rows = conn.execute(
        "SELECT id, created_at, wake_reason, attended, skipped, focus, phase, action_kind, goal_origin, "
        "evidence_fingerprint, state_fingerprint, outcome, useful, repeated_without_evidence, "
        "needs_approval, approval_kind, explanation FROM brain_cycles ORDER BY id DESC LIMIT ?",
        (max(1, min(int(limit), 200)),),
    ).fetchall()
    out = []
    for row in rows:
        item = dict(row)
        item["useful"] = bool(item["useful"])
        item["repeated_without_evidence"] = bool(item["repeated_without_evidence"])
        item["needs_approval"] = bool(item["needs_approval"])
        try:
            item["skipped"] = json.loads(item["skipped"])
        except json.JSONDecodeError:
            item["skipped"] = []
        out.append(item)
    return out


def status(conn) -> dict:
    ensure_tables(conn)
    cycles = list_cycles(conn, limit=5)
    last = cycles[0] if cycles else None
    return {
        "service": "brain-activity",
        "adaptive": True,
        "fixed_timer_cron": False,
        "paused": is_paused(conn),
        "phases": list(PHASES),
        "safe_bounded_acts": sorted(SAFE_BOUNDED_ACTS),
        "gated_needs_approval": sorted(GATED_NEEDS_APPROVAL),
        "silence_is_not_approval": True,
        "windows_apply_allowed": False,
        "linked_propose_only_auto_cron": True,
        "auto_cron_note": (
            "Fixed-timer propose-only auto-cron remains for safety/recovery job proposals only; "
            "cognitive work uses adaptive cycles here."
        ),
        "claims": {
            "sentience": False,
            "consciousness": False,
            "feelings_proven": False,
            "intrinsic_goals_proven": False,
        },
        "last_cycle": last,
        "recent_cycle_count": len(cycles),
        "provenance": {"kind": "measured"},
    }


def simulate_acceptance(conn) -> dict:
    """ZP-20 acceptance: multiple simulated states proving adaptive, non-repetitive behavior."""
    ensure_tables(conn)
    # Fresh scoring surface for deterministic acceptance in a temp DB.
    scenarios = [
        {
            "id": "quiet_rest",
            "wake_reason": "event:quiet",
            "overlay": {
                "quiet_hours": True,
                "game_focus": False,
                "services_failed": [],
                "pending_approvals_count": 0,
                "user_feedback": None,
                "unfinished_goals": [],
                "storage_warning": False,
                "corpus": {"blocked": False, "ready_for_10000": True, "approved_training_examples": 10000},
            },
        },
        {
            "id": "quiet_rest_again",
            "wake_reason": "timer",
            "overlay": {
                "quiet_hours": True,
                "game_focus": False,
                "services_failed": [],
                "pending_approvals_count": 0,
                "user_feedback": None,
                "unfinished_goals": [],
                "storage_warning": False,
                "corpus": {"blocked": False, "ready_for_10000": True, "approved_training_examples": 10000},
            },
        },
        {
            "id": "service_fail_focus",
            "wake_reason": "event:service_fail",
            "overlay": {
                "quiet_hours": False,
                "game_focus": False,
                "services_failed": [{"name": "scheduler", "state": "failed"}],
                "pending_approvals_count": 0,
                "storage_warning": False,
            },
        },
        {
            "id": "service_fail_repeat",
            "wake_reason": "event:service_fail",
            "overlay": {
                "quiet_hours": False,
                "game_focus": False,
                "services_failed": [{"name": "scheduler", "state": "failed"}],
                "pending_approvals_count": 0,
                "storage_warning": False,
            },
        },
        {
            "id": "cleanup_asks_approval",
            "wake_reason": "event:storage",
            "overlay": {
                "quiet_hours": False,
                "game_focus": False,
                "services_failed": [],
                "storage_warning": True,
                "pending_approvals_count": 0,
            },
        },
        {
            "id": "feedback_changes_focus",
            "wake_reason": "event:feedback",
            "overlay": {
                "quiet_hours": False,
                "game_focus": False,
                "services_failed": [],
                "storage_warning": False,
                "user_feedback": "too_repetitive",
                "pending_approvals_count": 0,
            },
        },
        {
            "id": "game_focus_rest",
            "wake_reason": "event:game_focus",
            "overlay": {
                "quiet_hours": False,
                "game_focus": True,
                "mode": "game-focus",
                "services_failed": [],
                "pending_approvals_count": 0,
                "storage_warning": False,
                "user_feedback": None,
                "corpus": {"blocked": True, "ready_for_10000": False, "approved_training_examples": 100},
            },
        },
    ]

    results = []
    for scenario in scenarios:
        cycle = run_cycle(
            conn,
            wake_reason=scenario["wake_reason"],
            overlay=scenario["overlay"],
            ignore_pause=True,
        )
        results.append({"scenario": scenario["id"], "cycle": cycle})

    # Acceptance predicates
    by_id = {row["scenario"]: row["cycle"] for row in results}
    proofs = {
        "rests_when_quiet_and_idle": by_id["quiet_rest"]["action_kind"] == "rest"
        or by_id["quiet_rest"]["outcome"] == "rest",
        "timer_without_new_evidence_does_not_invent_work": by_id["quiet_rest_again"]["action_kind"]
        in {"rest", "status_snapshot"}
        or by_id["quiet_rest_again"]["outcome"] in {"rest", "repeated"},
        "focus_changes_on_service_fail": by_id["service_fail_focus"]["action_kind"] == "health_check",
        "repeat_without_new_evidence_blocked_or_marked": (
            by_id["service_fail_repeat"]["repeated_without_evidence"]
            or by_id["service_fail_repeat"]["outcome"] in {"repeated", "rest"}
            or by_id["service_fail_repeat"]["action_kind"] == "rest"
        ),
        "destructive_cleanup_asks_approval": by_id["cleanup_asks_approval"]["needs_approval"] is True
        and by_id["cleanup_asks_approval"]["approval_kind"] == "destructive_cleanup",
        "feedback_changes_focus": by_id["feedback_changes_focus"]["focus"] == "feedback",
        "game_focus_prefers_rest_over_corpus_nag": by_id["game_focus_rest"]["action_kind"] == "rest"
        or by_id["game_focus_rest"]["outcome"] == "rest",
        "no_sentience_claim": all(
            (row["cycle"].get("claims") or {}).get("sentience") is False for row in results
        ),
        "windows_apply_still_forbidden": all(
            row["cycle"].get("windows_apply_allowed") is False for row in results
        ),
        "silence_is_not_approval": all(
            row["cycle"].get("silence_is_not_approval") is True for row in results
        ),
    }
    ok = all(proofs.values())
    return {
        "ok": ok,
        "suite": "zp20-brain-activity-acceptance",
        "proofs": proofs,
        "scenarios": results,
        "adaptive": True,
        "fixed_timer_cron": False,
    }


def schema_card() -> dict:
    return {
        "service": "brain-activity",
        "adaptive": True,
        "fixed_timer_cron": False,
        "silence_is_not_approval": True,
        "windows_apply_allowed": False,
        "phases": list(PHASES),
        "linked_docs": [
            "docs/auto-cron-first-slice.md",
            "docs/brain-activity-kickoff.md",
            "docs/brain-activity-permissions.md",
        ],
        "relationship_to_auto_cron": (
            "auto_cron.py = propose-only fixed-timer safety/recovery job proposals; "
            "brain_activity.py = adaptive sense→attend→…→rest cycles. Both refuse silent Windows apply."
        ),
    }
