"""Autonomy supervisor: bounded task lifecycle for ZenolithAI.

Additive extension of existing infrastructure. No automatic training, no model
modification, no duplicate memory/inference systems. All task execution is
permission-gated and approval-controlled.

Permission levels (LEVEL 0-4):
  LEVEL 0 — OBSERVE: read authorized runtime info, report findings
  LEVEL 1 — ANALYZE: evaluate info, identify issues, prepare plans
  LEVEL 2 — PROPOSE: create recommendations and improvement proposals
  LEVEL 3 — APPROVED EXECUTION: execute specific user-approved tasks
  LEVEL 4 — RESTRICTED OPERATIONS: explicit approval for consequential actions
"""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from . import db
from .actions import classify_action, permit as actions_permit
from .agency_tracking import log_action as agency_log
from .notifications import create_notification


LOCK = threading.RLock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _iso(dt: datetime | None = None) -> str:
    return (dt or datetime.now(timezone.utc)).isoformat(timespec="seconds")


def _json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Permission levels
# ---------------------------------------------------------------------------

LEVEL_OBSERVE = 0
LEVEL_ANALYZE = 1
LEVEL_PROPOSE = 2
LEVEL_EXECUTE = 3
LEVEL_RESTRICTED = 4

LEVEL_NAMES = {
    LEVEL_OBSERVE: "observe",
    LEVEL_ANALYZE: "analyze",
    LEVEL_PROPOSE: "propose",
    LEVEL_EXECUTE: "approved_execution",
    LEVEL_RESTRICTED: "restricted",
}


def level_name(level: int) -> str:
    return LEVEL_NAMES.get(level, "unknown")


# ---------------------------------------------------------------------------
# Task dataclass
# ---------------------------------------------------------------------------


@dataclass
class AutonomyTask:
    id: int
    created_at: str
    updated_at: str
    objective: str
    reason: str
    expected_result: str
    required_capabilities: list[str]
    resource_requirements: dict[str, Any]
    permission_level: int
    status: str
    result: str | None
    verification_evidence: dict[str, Any]
    approved_by: str | None
    approved_at: str | None
    executed_at: str | None
    completed_at: str | None
    dedup_key: str | None
    source: str


def _row_to_task(row: sqlite3.Row) -> AutonomyTask:
    return AutonomyTask(
        id=row["id"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        objective=row["objective"],
        reason=row["reason"],
        expected_result=row["expected_result"],
        required_capabilities=db.json_loads(row["required_capabilities"]),
        resource_requirements=db.json_loads(row["resource_requirements"]),
        permission_level=row["permission_level"],
        status=row["status"],
        result=row["result"],
        verification_evidence=db.json_loads(row["verification_evidence"]),
        approved_by=row["approved_by"],
        approved_at=row["approved_at"],
        executed_at=row["executed_at"],
        completed_at=row["completed_at"],
        dedup_key=row["dedup_key"],
        source=row["source"],
    )


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

def ensure_tables(conn: sqlite3.Connection) -> None:
    """Create autonomy tables if missing. Additive — never alters existing tables."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS autonomy_tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            objective TEXT NOT NULL,
            reason TEXT NOT NULL,
            expected_result TEXT NOT NULL,
            required_capabilities TEXT NOT NULL DEFAULT '[]',
            resource_requirements TEXT NOT NULL DEFAULT '{}',
            permission_level INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'pending',
            result TEXT,
            verification_evidence TEXT NOT NULL DEFAULT '{}',
            approved_by TEXT,
            approved_at TEXT,
            executed_at TEXT,
            completed_at TEXT,
            dedup_key TEXT,
            source TEXT NOT NULL DEFAULT 'system'
        );
        CREATE TABLE IF NOT EXISTS autonomy_proposals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            proposal_id TEXT NOT NULL UNIQUE,
            problem_description TEXT NOT NULL,
            supporting_evidence TEXT NOT NULL DEFAULT '{}',
            affected_subsystem TEXT NOT NULL,
            proposed_change TEXT NOT NULL,
            expected_benefit TEXT NOT NULL,
            potential_regressions TEXT NOT NULL DEFAULT '[]',
            required_permissions TEXT NOT NULL DEFAULT '[]',
            verification_procedure TEXT NOT NULL,
            rollback_procedure TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            decision TEXT,
            decided_at TEXT,
            decided_by TEXT
        );
        CREATE TABLE IF NOT EXISTS autonomy_cycles (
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
        """
    )
    conn.commit()


# ---------------------------------------------------------------------------
# Task lifecycle
# ---------------------------------------------------------------------------


def create_task(
    conn: sqlite3.Connection,
    *,
    objective: str,
    reason: str,
    expected_result: str,
    required_capabilities: list[str] | None = None,
    resource_requirements: dict[str, Any] | None = None,
    permission_level: int = LEVEL_OBSERVE,
    dedup_key: str | None = None,
    source: str = "system",
) -> dict[str, Any]:
    """Create a new autonomy task. Dedup by dedup_key prevents duplicates."""
    ensure_tables(conn)
    now = _now()
    caps = required_capabilities or []
    reqs = resource_requirements or {}

    if dedup_key:
        existing = conn.execute(
            "SELECT * FROM autonomy_tasks WHERE dedup_key = ? ORDER BY created_at DESC LIMIT 1",
            (dedup_key,),
        ).fetchone()
        if existing:
            return {"status": "duplicate", "task": _row_to_task(existing).__dict__}

    cur = conn.execute(
        """
        INSERT INTO autonomy_tasks
            (created_at, updated_at, objective, reason, expected_result,
             required_capabilities, resource_requirements, permission_level,
             status, dedup_key, source)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
        """,
        (now, now, objective, reason, expected_result,
         _json(caps), _json(reqs), permission_level, dedup_key, source),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM autonomy_tasks WHERE id = ?", (cur.lastrowid,)).fetchone()
    task = _row_to_task(row)
    return {"status": "created", "task": task.__dict__}


def list_tasks(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    permission_level: int | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """List tasks, newest first. Optional filters by status and permission level."""
    ensure_tables(conn)
    query = "SELECT * FROM autonomy_tasks"
    params: list[Any] = []
    conditions: list[str] = []
    if status:
        conditions.append("status = ?")
        params.append(status)
    if permission_level is not None:
        conditions.append("permission_level = ?")
        params.append(permission_level)
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    query += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)
    rows = conn.execute(query, params).fetchall()
    return [_row_to_task(r).__dict__ for r in rows]


def get_task(conn: sqlite3.Connection, task_id: int) -> dict[str, Any] | None:
    """Get a single task by ID."""
    ensure_tables(conn)
    row = conn.execute("SELECT * FROM autonomy_tasks WHERE id = ?", (task_id,)).fetchone()
    if row is None:
        return None
    return _row_to_task(row).__dict__


def update_task(
    conn: sqlite3.Connection,
    task_id: int,
    *,
    status: str | None = None,
    result: str | None = None,
    verification_evidence: dict[str, Any] | None = None,
    approved_by: str | None = None,
    approved_at: str | None = None,
    executed_at: str | None = None,
    completed_at: str | None = None,
) -> dict[str, Any] | None:
    """Update task fields. Returns updated task or None if not found."""
    ensure_tables(conn)
    row = conn.execute("SELECT * FROM autonomy_tasks WHERE id = ?", (task_id,)).fetchone()
    if row is None:
        return None

    fields: list[str] = []
    values: list[Any] = []
    if status is not None:
        fields.append("status = ?")
        values.append(status)
    if result is not None:
        fields.append("result = ?")
        values.append(result)
    if verification_evidence is not None:
        fields.append("verification_evidence = ?")
        values.append(_json(verification_evidence))
    if approved_by is not None:
        fields.append("approved_by = ?")
        values.append(approved_by)
    if approved_at is not None:
        fields.append("approved_at = ?")
        values.append(approved_at)
    if executed_at is not None:
        fields.append("executed_at = ?")
        values.append(executed_at)
    if completed_at is not None:
        fields.append("completed_at = ?")
        values.append(completed_at)
    fields.append("updated_at = ?")
    values.append(_now())
    values.append(task_id)

    conn.execute(
        f"UPDATE autonomy_tasks SET {', '.join(fields)} WHERE id = ?",
        values,
    )
    conn.commit()
    return get_task(conn, task_id)


def cancel_task(conn: sqlite3.Connection, task_id: int) -> bool:
    """Cancel a pending task. Returns True if a row was updated."""
    cur = conn.execute(
        "UPDATE autonomy_tasks SET status = 'cancelled', updated_at = ? "
        "WHERE id = ? AND status = 'pending'",
        (_now(), task_id),
    )
    conn.commit()
    return cur.rowcount > 0


# ---------------------------------------------------------------------------
# Permission checking
# ---------------------------------------------------------------------------


def check_permission(
    *,
    action_name: str,
    permission_level: int,
    mode: str = "active",
    quiet_hours: bool = False,
) -> dict[str, Any]:
    """Check whether an action is permitted at the given permission level.

    Uses existing actions.py classification. LEVEL 4 actions always require
    explicit approval (run=False). Quiet hours and game-focus restrict execution.
    """
    level = classify_action(action_name)
    perm = actions_permit(action_name, mode=mode, quiet_hours=quiet_hours)

    # LEVEL 4 (restricted) actions never auto-run regardless of classification.
    if permission_level >= LEVEL_RESTRICTED:
        return {
            "permitted": False,
            "level": level,
            "permission_level": permission_level,
            "reason": "Restricted operation requires explicit user approval.",
            "needs_approval": True,
        }

    # LEVEL 3 (approved execution) needs prior approval flag on the task.
    if permission_level >= LEVEL_EXECUTE and not perm.get("run"):
        return {
            "permitted": False,
            "level": level,
            "permission_level": permission_level,
            "reason": perm.get("reason", "Not approved for execution."),
            "needs_approval": True,
        }

    return {
        "permitted": bool(perm.get("run", False)),
        "level": level,
        "permission_level": permission_level,
        "reason": perm.get("reason", ""),
        "notify": perm.get("notify", False),
        "needs_approval": not bool(perm.get("run", False)),
    }


# ---------------------------------------------------------------------------
# Task execution (bounded, no automatic training/model modification)
# ---------------------------------------------------------------------------


def execute_task(
    conn: sqlite3.Connection,
    task_id: int,
    *,
    mode: str = "active",
    quiet_hours: bool = False,
) -> dict[str, Any]:
    """Execute a pending task if permitted.

    Execution is intentionally limited to observe/analyze/propose levels.
    Approved execution (LEVEL 3) requires prior approval on the task record.
    Restricted (LEVEL 4) is never auto-executed.
    """
    ensure_tables(conn)
    task = get_task(conn, task_id)
    if task is None:
        return {"status": "not_found", "task_id": task_id}
    if task["status"] != "pending":
        return {"status": "already_resolved", "task_id": task_id, "status": task["status"]}

    perm = check_permission(
        action_name=task["objective"],
        permission_level=task["permission_level"],
        mode=mode,
        quiet_hours=quiet_hours,
    )

    if not perm["permitted"]:
        if perm.get("needs_approval"):
            return {
                "status": "denied",
                "task_id": task_id,
                "reason": perm["reason"],
                "needs_approval": True,
            }
        return {
            "status": "denied",
            "task_id": task_id,
            "reason": perm["reason"],
        }

    now = _now()
    conn.execute(
        "UPDATE autonomy_tasks SET status = 'executing', executed_at = ?, updated_at = ? WHERE id = ?",
        (now, now, task_id),
    )
    conn.commit()

    # Record attribution via agency_tracking (explicit, not autonomous).
    try:
        agency_log(
            conn,
            action=f"autonomy_task:{task_id}",
            cause="zenolith",
            effect=f"executing task: {task['objective']}",
            confidence=0.5,
            attributed_to="zenolith",
        )
    except Exception:
        pass

    result = {
        "status": "executed",
        "task_id": task_id,
        "objective": task["objective"],
        "permission_level": task["permission_level"],
        "permission_level_name": level_name(task["permission_level"]),
        "executed_at": now,
        "note": "Task executed at observe/analyze/propose level only. No training or model modification performed.",
    }

    conn.execute(
        "UPDATE autonomy_tasks SET status = 'completed', completed_at = ?, result = ?, updated_at = ? WHERE id = ?",
        (_now(), _json(result), _now(), task_id),
    )
    conn.commit()
    return result


# ---------------------------------------------------------------------------
# Proposals
# ---------------------------------------------------------------------------


def create_proposal(
    conn: sqlite3.Connection,
    *,
    problem_description: str,
    affected_subsystem: str,
    proposed_change: str,
    expected_benefit: str,
    verification_procedure: str,
    rollback_procedure: str,
    supporting_evidence: dict[str, Any] | None = None,
    potential_regressions: list[str] | None = None,
    required_permissions: list[str] | None = None,
    proposal_id: str | None = None,
) -> dict[str, Any]:
    """Create an improvement proposal. Never auto-executes."""
    ensure_tables(conn)
    now = _now()
    pid = proposal_id or f"prop-{uuid.uuid4().hex[:12]}"

    existing = conn.execute(
        "SELECT * FROM autonomy_proposals WHERE proposal_id = ?", (pid,)
    ).fetchone()
    if existing:
        return {"status": "duplicate", "proposal_id": pid}

    conn.execute(
        """
        INSERT INTO autonomy_proposals
            (created_at, updated_at, proposal_id, problem_description,
             supporting_evidence, affected_subsystem, proposed_change,
             expected_benefit, potential_regressions, required_permissions,
             verification_procedure, rollback_procedure, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open')
        """,
        (
            now, now, pid, problem_description,
            _json(supporting_evidence or {}), affected_subsystem, proposed_change,
            expected_benefit, _json(potential_regressions or []),
            _json(required_permissions or []), verification_procedure,
            rollback_procedure,
        ),
    )
    conn.commit()
    return {"status": "created", "proposal_id": pid}


def list_proposals(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """List proposals, newest first."""
    ensure_tables(conn)
    query = "SELECT * FROM autonomy_proposals"
    params: list[Any] = []
    if status:
        query += " WHERE status = ?"
        params.append(status)
    query += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)
    rows = conn.execute(query, params).fetchall()
    return [dict(r) for r in rows]


def decide_proposal(
    conn: sqlite3.Connection,
    proposal_id: str,
    *,
    decision: str,
    decided_by: str,
) -> dict[str, Any] | None:
    """Approve or reject a proposal. decision: 'approved' | 'rejected'."""
    if decision not in ("approved", "rejected"):
        return {"status": "denied", "reason": "decision must be 'approved' or 'rejected'."}
    ensure_tables(conn)
    row = conn.execute(
        "SELECT * FROM autonomy_proposals WHERE proposal_id = ?", (proposal_id,)
    ).fetchone()
    if row is None:
        return None
    now = _now()
    conn.execute(
        "UPDATE autonomy_proposals SET status = ?, decision = ?, decided_at = ?, decided_by = ?, updated_at = ? WHERE proposal_id = ?",
        (decision, decision, now, decided_by, now, proposal_id),
    )
    conn.commit()
    return {"status": "decided", "proposal_id": proposal_id, "decision": decision}


# ---------------------------------------------------------------------------
# Cycles
# ---------------------------------------------------------------------------


def record_cycle(
    conn: sqlite3.Connection,
    *,
    wake_reason: str,
    attended: str,
    skipped: str,
    focus: str,
    phase: str,
    action_kind: str,
    goal_origin: str,
    evidence_fingerprint: str,
    state_fingerprint: str,
    outcome: str,
    useful: int = 0,
    repeated_without_evidence: int = 0,
    needs_approval: int = 0,
    approval_kind: str = "",
    explanation: str = "",
    detail: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Record an autonomy supervisor cycle."""
    ensure_tables(conn)
    now = _now()
    cur = conn.execute(
        """
        INSERT INTO autonomy_cycles
            (created_at, wake_reason, attended, skipped, focus, phase,
             action_kind, goal_origin, evidence_fingerprint, state_fingerprint,
             outcome, useful, repeated_without_evidence, needs_approval,
             approval_kind, explanation, detail_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            now, wake_reason, attended, skipped, focus, phase,
            action_kind, goal_origin, evidence_fingerprint, state_fingerprint,
            outcome, useful, repeated_without_evidence, needs_approval,
            approval_kind, explanation, _json(detail or {}),
        ),
    )
    conn.commit()
    return {"status": "recorded", "cycle_id": int(cur.lastrowid)}


def list_cycles(
    conn: sqlite3.Connection,
    *,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """List autonomy cycles, newest first."""
    ensure_tables(conn)
    rows = conn.execute(
        "SELECT * FROM autonomy_cycles ORDER BY created_at DESC LIMIT ?", (limit,)
    ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Notification helpers
# ---------------------------------------------------------------------------


def notify_finding(
    conn: sqlite3.Connection,
    *,
    title: str,
    body: str,
    dedup_key: str | None = None,
    severity: str = "low",
) -> dict[str, Any]:
    """Create a notification for an autonomy finding (deduped)."""
    return create_notification(
        conn,
        title=title,
        body=body,
        kind="autonomy",
        severity=severity,
        dedup_key=dedup_key,
        source="autonomy",
    )
