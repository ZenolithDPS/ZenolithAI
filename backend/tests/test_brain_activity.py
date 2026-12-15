"""ZP-20 adaptive brain-activity: not fixed-timer cron; rest/approval/anti-repeat."""

from __future__ import annotations

from app.brain_activity import run_cycle, set_paused, simulate_acceptance
from app.db import connect


def test_schema_links_auto_cron_and_refuses_windows_apply(client):
    body = client.get("/api/brain-activity/schema").json()
    assert body["adaptive"] is True
    assert body["fixed_timer_cron"] is False
    assert body["silence_is_not_approval"] is True
    assert body["windows_apply_allowed"] is False
    assert "auto_cron" in body["relationship_to_auto_cron"]


def test_status_reports_paused_and_no_sentience_claim(client):
    status = client.get("/api/brain-activity/status").json()
    assert status["service"] == "brain-activity"
    assert status["linked_propose_only_auto_cron"] is True
    assert status["claims"]["sentience"] is False
    assert status["windows_apply_allowed"] is False


def test_pause_blocks_cycles_until_resumed(client):
    paused = client.post("/api/brain-activity/pause", json={"paused": True}).json()
    assert paused["paused"] is True
    blocked = client.post("/api/brain-activity/run", json={"wake_reason": "manual"}).json()
    assert blocked["outcome"] == "paused"
    client.post("/api/brain-activity/pause", json={"paused": False})
    ran = client.post(
        "/api/brain-activity/run",
        json={
            "wake_reason": "event:quiet",
            "overlay": {
                "quiet_hours": True,
                "game_focus": False,
                "services_failed": [],
                "pending_approvals_count": 0,
                "storage_warning": False,
                "user_feedback": None,
                "unfinished_goals": [],
                "corpus": {
                    "blocked": False,
                    "ready_for_10000": True,
                    "approved_training_examples": 10000,
                },
            },
        },
    ).json()
    assert ran.get("paused") is not True
    assert ran["action_kind"] == "rest"
    assert ran["claims"]["sentience"] is False


def test_destructive_cleanup_stays_approval_gated(client):
    cycle = client.post(
        "/api/brain-activity/run",
        json={
            "wake_reason": "event:storage",
            "overlay": {
                "quiet_hours": False,
                "game_focus": False,
                "services_failed": [],
                "storage_warning": True,
                "pending_approvals_count": 0,
            },
        },
    ).json()
    assert cycle["needs_approval"] is True
    assert cycle["approval_kind"] == "destructive_cleanup"
    assert cycle["silence_is_not_approval"] is True
    assert cycle["windows_apply_allowed"] is False


def test_simulate_acceptance_suite_passes(client):
    body = client.post("/api/brain-activity/simulate-acceptance").json()
    assert body["ok"] is True, body.get("proofs")
    assert body["adaptive"] is True
    assert body["fixed_timer_cron"] is False
    proofs = body["proofs"]
    assert proofs["rests_when_quiet_and_idle"] is True
    assert proofs["focus_changes_on_service_fail"] is True
    assert proofs["repeat_without_new_evidence_blocked_or_marked"] is True
    assert proofs["destructive_cleanup_asks_approval"] is True
    assert proofs["feedback_changes_focus"] is True
    assert proofs["game_focus_prefers_rest_over_corpus_nag"] is True
    assert proofs["no_sentience_claim"] is True
    assert proofs["windows_apply_still_forbidden"] is True


def test_direct_simulate_acceptance_on_temp_db(tmp_path):
    conn = connect(tmp_path / "brain.db")
    try:
        set_paused(conn, False)
        # Identical evidence should not invent a second health_check act.
        first = run_cycle(
            conn,
            wake_reason="event:service_fail",
            overlay={
                "quiet_hours": False,
                "game_focus": False,
                "services_failed": [{"name": "scheduler", "state": "failed"}],
                "pending_approvals_count": 0,
                "storage_warning": False,
                "corpus": {
                    "blocked": False,
                    "ready_for_10000": True,
                    "approved_training_examples": 10000,
                },
            },
        )
        second = run_cycle(
            conn,
            wake_reason="event:service_fail",
            overlay={
                "quiet_hours": False,
                "game_focus": False,
                "services_failed": [{"name": "scheduler", "state": "failed"}],
                "pending_approvals_count": 0,
                "storage_warning": False,
                "corpus": {
                    "blocked": False,
                    "ready_for_10000": True,
                    "approved_training_examples": 10000,
                },
            },
        )
        assert first["action_kind"] == "health_check"
        assert second["action_kind"] == "rest" or second["repeated_without_evidence"]

        fresh = connect(tmp_path / "brain-sim.db")
        try:
            set_paused(fresh, False)
            result = simulate_acceptance(fresh)
            assert result["ok"] is True, result["proofs"]
        finally:
            fresh.close()
    finally:
        conn.close()
