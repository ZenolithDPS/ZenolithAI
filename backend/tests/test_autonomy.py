"""Tests for the autonomy supervisor (Stage A)."""

from __future__ import annotations

from pathlib import Path

from app.db import connect
from app.autonomy import (
    LEVEL_OBSERVE,
    LEVEL_ANALYZE,
    LEVEL_PROPOSE,
    LEVEL_EXECUTE,
    LEVEL_RESTRICTED,
    level_name,
    create_task,
    list_tasks,
    get_task,
    update_task,
    cancel_task,
    execute_task,
    check_permission,
    create_proposal,
    list_proposals,
    decide_proposal,
    record_cycle,
    list_cycles,
    notify_finding,
)


def _conn(tmp_path):
    return connect(tmp_path / "zenolith.db")


def test_level_names():
    assert level_name(LEVEL_OBSERVE) == "observe"
    assert level_name(LEVEL_ANALYZE) == "analyze"
    assert level_name(LEVEL_PROPOSE) == "propose"
    assert level_name(LEVEL_EXECUTE) == "approved_execution"
    assert level_name(LEVEL_RESTRICTED) == "restricted"


def test_create_and_list_task(tmp_path):
    conn = _conn(tmp_path)
    out = create_task(
        conn,
        objective="read",
        reason="check runtime health",
        expected_result="status report",
        required_capabilities=["read"],
        resource_requirements={"cpu_percent": 5},
        permission_level=LEVEL_OBSERVE,
        dedup_key="health-1",
        source="test",
    )
    assert out["status"] == "created"
    task = out["task"]
    assert task["objective"] == "read"
    assert task["status"] == "pending"
    assert task["permission_level"] == LEVEL_OBSERVE

    rows = list_tasks(conn)
    assert len(rows) == 1
    assert rows[0]["id"] == task["id"]
    conn.close()


def test_dedup_task(tmp_path):
    conn = _conn(tmp_path)
    first = create_task(
        conn,
        objective="read",
        reason="check",
        expected_result="ok",
        dedup_key="dup-1",
        source="test",
    )
    second = create_task(
        conn,
        objective="read",
        reason="check2",
        expected_result="ok2",
        dedup_key="dup-1",
        source="test",
    )
    assert first["status"] == "created"
    assert second["status"] == "duplicate"
    assert second["task"]["id"] == first["task"]["id"]
    conn.close()


def test_update_and_cancel_task(tmp_path):
    conn = _conn(tmp_path)
    created = create_task(
        conn,
        objective="draft",
        reason="prepare proposal",
        expected_result="draft",
        permission_level=LEVEL_PROPOSE,
        source="test",
    )
    tid = created["task"]["id"]

    updated = update_task(conn, tid, status="in_progress", result="working")
    assert updated is not None
    assert updated["status"] == "in_progress"
    assert updated["result"] == "working"

    # Cancel only works for pending tasks; set back to pending
    update_task(conn, tid, status="pending")
    ok = cancel_task(conn, tid)
    assert ok is True
    after = get_task(conn, tid)
    assert after["status"] == "cancelled"
    conn.close()


def test_execute_observe_task(tmp_path):
    conn = _conn(tmp_path)
    created = create_task(
        conn,
        objective="status",
        reason="check status",
        expected_result="status",
        permission_level=LEVEL_OBSERVE,
        source="test",
    )
    tid = created["task"]["id"]
    out = execute_task(conn, tid, mode="active", quiet_hours=False)
    assert out["status"] == "executed"
    assert out["task_id"] == tid
    after = get_task(conn, tid)
    assert after["status"] == "completed"
    assert after["executed_at"] is not None
    conn.close()


def test_execute_restricted_denied(tmp_path):
    conn = _conn(tmp_path)
    created = create_task(
        conn,
        objective="delete-file",
        reason="cleanup",
        expected_result="deleted",
        permission_level=LEVEL_RESTRICTED,
        source="test",
    )
    tid = created["task"]["id"]
    out = execute_task(conn, tid, mode="active", quiet_hours=False)
    assert out["status"] == "denied"
    assert out["needs_approval"] is True
    after = get_task(conn, tid)
    assert after["status"] == "pending"
    conn.close()


def test_execute_game_focus_denied(tmp_path):
    conn = _conn(tmp_path)
    created = create_task(
        conn,
        objective="status",
        reason="check status",
        expected_result="status",
        permission_level=LEVEL_OBSERVE,
        source="test",
    )
    tid = created["task"]["id"]
    out = execute_task(conn, tid, mode="game-focus", quiet_hours=False)
    assert out["status"] == "denied"
    conn.close()


def test_permission_check(tmp_path):
    allowed = check_permission(
        action_name="status",
        permission_level=LEVEL_OBSERVE,
        mode="active",
        quiet_hours=False,
    )
    assert allowed["permitted"] is True

    blocked = check_permission(
        action_name="delete-file",
        permission_level=LEVEL_RESTRICTED,
        mode="active",
        quiet_hours=False,
    )
    assert blocked["permitted"] is False
    assert blocked["needs_approval"] is True


def test_proposals(tmp_path):
    conn = _conn(tmp_path)
    out = create_proposal(
        conn,
        problem_description="routing mismatch",
        affected_subsystem="companion",
        proposed_change="adjust routing order",
        expected_benefit="better answers",
        verification_procedure="run tests",
        rollback_procedure="revert change",
        supporting_evidence={"case": "intelligence"},
        potential_regressions=["other routing"],
        required_permissions=["code-edit"],
        proposal_id="prop-1",
    )
    assert out["status"] == "created"
    assert out["proposal_id"] == "prop-1"

    dup = create_proposal(
        conn,
        problem_description="routing mismatch",
        affected_subsystem="companion",
        proposed_change="adjust routing order",
        expected_benefit="better answers",
        verification_procedure="run tests",
        rollback_procedure="revert change",
        proposal_id="prop-1",
    )
    assert dup["status"] == "duplicate"

    rows = list_proposals(conn)
    assert len(rows) == 1
    assert rows[0]["proposal_id"] == "prop-1"

    decided = decide_proposal(conn, "prop-1", decision="approved", decided_by="daelia")
    assert decided["status"] == "decided"
    assert decided["decision"] == "approved"
    conn.close()


def test_cycles(tmp_path):
    conn = _conn(tmp_path)
    out = record_cycle(
        conn,
        wake_reason="timer",
        attended="health",
        skipped="none",
        focus="runtime",
        phase="observe",
        action_kind="status",
        goal_origin="system",
        evidence_fingerprint="fp-1",
        state_fingerprint="sf-1",
        outcome="ok",
        useful=1,
        repeated_without_evidence=0,
        needs_approval=0,
        approval_kind="",
        explanation="Checked runtime status.",
        detail={"cpu": "low"},
    )
    assert out["status"] == "recorded"
    rows = list_cycles(conn)
    assert len(rows) == 1
    assert rows[0]["focus"] == "runtime"
    conn.close()


def test_notify_finding(tmp_path):
    conn = _conn(tmp_path)
    row = notify_finding(
        conn,
        title="Runtime degraded",
        body="Backend latency high",
        dedup_key="runtime-latency",
        severity="medium",
    )
    assert row["title"] == "Runtime degraded"
    assert row["kind"] == "autonomy"
    conn.close()


def test_api_endpoints(tmp_path):
    from app.main import create_app
    from fastapi.testclient import TestClient

    client = TestClient(create_app(Path(tmp_path / "zenolith.db")))
    headers = {"Authorization": "Bearer test-token"}

    # Create task
    r = client.post(
        "/api/autonomy/tasks",
        json={
            "objective": "status",
            "reason": "health check",
            "expected_result": "ok",
            "permission_level": 0,
            "source": "test",
        },
        headers=headers,
    )
    assert r.status_code == 200, r.text
    tid = r.json()["task"]["id"]

    # List tasks
    r = client.get("/api/autonomy/tasks", headers=headers)
    assert r.status_code == 200
    assert len(r.json()) >= 1

    # Get task
    r = client.get(f"/api/autonomy/tasks/{tid}", headers=headers)
    assert r.status_code == 200
    assert r.json()["id"] == tid

    # Execute task
    r = client.post(
        f"/api/autonomy/tasks/{tid}/execute",
        json={"mode": "active", "quiet_hours": False},
        headers=headers,
    )
    assert r.status_code == 200
    assert r.json()["status"] == "executed"

    # Permission check
    r = client.post(
        "/api/autonomy/permission-check",
        json={"action_name": "status", "permission_level": 0, "mode": "active", "quiet_hours": False},
        headers=headers,
    )
    assert r.status_code == 200
    assert r.json()["permitted"] is True

    # Create proposal
    r = client.post(
        "/api/autonomy/proposals",
        json={
            "problem_description": "issue",
            "affected_subsystem": "routing",
            "proposed_change": "fix",
            "expected_benefit": "better",
            "verification_procedure": "test",
            "rollback_procedure": "revert",
            "proposal_id": "p-api-1",
        },
        headers=headers,
    )
    assert r.status_code == 200
    assert r.json()["status"] == "created"

    # List proposals
    r = client.get("/api/autonomy/proposals", headers=headers)
    assert r.status_code == 200
    assert any(p["proposal_id"] == "p-api-1" for p in r.json())

    # Decide proposal
    r = client.post(
        "/api/autonomy/proposals/decide",
        json={"proposal_id": "p-api-1", "decision": "approved", "decided_by": "daelia"},
        headers=headers,
    )
    assert r.status_code == 200
    assert r.json()["decision"] == "approved"

    # Record cycle
    r = client.post(
        "/api/autonomy/cycles",
        json={
            "wake_reason": "timer",
            "attended": "health",
            "skipped": "none",
            "focus": "runtime",
            "phase": "observe",
            "action_kind": "status",
            "goal_origin": "system",
            "evidence_fingerprint": "fp",
            "state_fingerprint": "sf",
            "outcome": "ok",
            "explanation": "checked",
        },
        headers=headers,
    )
    assert r.status_code == 200
    assert r.json()["status"] == "recorded"

    # List cycles
    r = client.get("/api/autonomy/cycles", headers=headers)
    assert r.status_code == 200
    assert len(r.json()) >= 1

    # Notify
    r = client.post(
        "/api/autonomy/notify",
        json={"title": "t", "body": "b", "severity": "low"},
        headers=headers,
    )
    assert r.status_code == 200
    assert r.json()["title"] == "t"
