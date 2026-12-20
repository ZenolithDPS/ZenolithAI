"""HTTP API for the local Zenolith companion."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.middleware.base import BaseHTTPMiddleware

from . import db
from .auth import CONVERSATION_PATHS, expected_token, local_client, phone_allowed, phone_token
from .companion import handle_message, ollama_reachable
from .runtime_grounding import code_revision
from .cronjob import list_jobs
from .desktop import enqueue
from .notifications import (
    create_notification,
    list_notifications,
    mark_read,
    mark_all_read,
    dismiss_notification,
    notification_count,
    cleanup_old_notifications,
)
from .autonomy import (
    LEVEL_OBSERVE, LEVEL_ANALYZE, LEVEL_PROPOSE, LEVEL_EXECUTE, LEVEL_RESTRICTED,
    level_name,
    create_task, list_tasks, get_task, update_task, cancel_task, execute_task,
    check_permission,
    create_proposal, list_proposals, decide_proposal,
    record_cycle, list_cycles, notify_finding,
    ensure_tables,
)
from .health import health_report
from .home import assert_background_session
from .identity import identity_record, model_card, propose_display_rename
from .ops_api import mount_ops
from .actions import permit
from .agents import complete_agent_task
from .moltbook import MoltbookDenied, read_posts, save_draft
from .evaluation import cycle_report
from .teacher_service import TeacherServiceError, get_teacher_service
from .intelligence_router import IntelligenceMode, MODEL_HIGH, MODEL_QUICK, get_intelligence_router
from .training_milestones import MilestoneDenied, add_example, record_evaluation, report as training_report
from .runtime import (
    RuntimeDenied,
    board,
    dismiss_notice,
    enter_dream,
    enter_quiet,
    open_agent,
    set_agent_status,
    filesystem_rows,
    game_exe_names,
    infer_presence,
    observe_foreground_game,
    refresh_presence,
    set_shift_hours,
    review_worker_output,
    set_game_exe_names,
    set_presence,
    quiet_now,
    set_quiet_hours,
    should_notify,
    snapshot as runtime_snapshot,
)
from .skills import SkillDenied, activate_skill, list_skills
from .vault import (
    VaultDenied,
    apply_proposal,
    classify,
    clear_conversation_history,
    propose_external_account,
    revert_proposal,
    search_knowledge,
    search_own_files,
    store_root,
    write_text,
)
from .pattern_decision import decide
from .policy import PolicyDenied, list_dir, read_text, write_own_text

MUSIC_GUIDE = [
    "Name the session and set tempo and key before recording.",
    "Gain-stage so peaks stay below clipping.",
    "Write the next arrangement change before you close the project.",
    "Bounce a safety copy into the project folder.",
]


class TextIn(BaseModel):
    text: str = ""


class SkillIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    approver: str = ""


class ActionIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    quiet_hours: bool = False


class DraftIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class MoltbookKeyIn(BaseModel):
    key: str = Field(min_length=1, max_length=200)


class RenameIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class NoticeIn(BaseModel):
    key: str = Field(min_length=1, max_length=80)


class WorkerIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class AgentIn(BaseModel):
    role: str = Field(min_length=1, max_length=40)
    tools: list[str] = ["draft"]
    task: str = ""


class AgentTaskIn(BaseModel):
    task: str = Field(min_length=1, max_length=2000)
    tools: list[str] = []
    data_accessed: list[str] = []
    result: str = ""
    learning: str = ""
    uncertainty: str = ""
    effect: str = "draft"
    seconds: float = 0
    tokens: int = 0
    ram_mb: int = 0
    cpu_percent: float = 0
    gpu: bool = False
    url: str = ""
    urgent: bool = False


class QuietHoursIn(BaseModel):
    start: str = Field(min_length=4, max_length=5)
    end: str = Field(min_length=4, max_length=5)
    timezone: str = Field(min_length=1, max_length=80)


class PresenceIn(BaseModel):
    idle_seconds: int = 0
    locked: bool = False
    on_shift: bool = False
    phone_home: bool | None = None


class GameExesIn(BaseModel):
    names: list[str] = Field(default_factory=list, max_length=64)


class ForegroundGameIn(BaseModel):
    game: bool


class PhoneHomeIn(BaseModel):
    phone_home: bool


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=8000)


class NotificationIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=2000)
    kind: str = Field(default="info", max_length=40)
    severity: str = Field(default="low", max_length=20)
    dedup_key: str | None = Field(default=None, max_length=200)
    source: str = Field(default="system", max_length=80)


class NotificationMarkReadIn(BaseModel):
    notification_id: int


class NotificationDismissIn(BaseModel):
    notification_id: int


# --- Autonomy supervisor models ---

class AutonomyTaskIn(BaseModel):
    objective: str = Field(min_length=1, max_length=500)
    reason: str = Field(min_length=1, max_length=1000)
    expected_result: str = Field(min_length=1, max_length=1000)
    required_capabilities: list[str] = Field(default_factory=list)
    resource_requirements: dict = Field(default_factory=dict)
    permission_level: int = Field(default=0, ge=0, le=4)
    dedup_key: str | None = Field(default=None, max_length=200)
    source: str = Field(default="system", max_length=80)


class AutonomyTaskUpdateIn(BaseModel):
    status: str | None = None
    result: str | None = None
    verification_evidence: dict | None = None
    approved_by: str | None = None
    approved_at: str | None = None
    executed_at: str | None = None
    completed_at: str | None = None


class AutonomyTaskExecuteIn(BaseModel):
    mode: str = Field(default="active", max_length=40)
    quiet_hours: bool = False


class AutonomyTaskCancelIn(BaseModel):
    task_id: int


class AutonomyPermissionCheckIn(BaseModel):
    action_name: str = Field(min_length=1, max_length=200)
    permission_level: int = Field(default=0, ge=0, le=4)
    mode: str = Field(default="active", max_length=40)
    quiet_hours: bool = False


class AutonomyProposalIn(BaseModel):
    problem_description: str = Field(min_length=1, max_length=2000)
    affected_subsystem: str = Field(min_length=1, max_length=200)
    proposed_change: str = Field(min_length=1, max_length=2000)
    expected_benefit: str = Field(min_length=1, max_length=1000)
    verification_procedure: str = Field(min_length=1, max_length=1000)
    rollback_procedure: str = Field(min_length=1, max_length=1000)
    supporting_evidence: dict | None = None
    potential_regressions: list[str] | None = None
    required_permissions: list[str] | None = None
    proposal_id: str | None = Field(default=None, max_length=100)


class AutonomyProposalDecideIn(BaseModel):
    proposal_id: str = Field(min_length=1, max_length=100)
    decision: str  # 'approved' | 'rejected'
    decided_by: str = Field(min_length=1, max_length=200)


class AutonomyCycleIn(BaseModel):
    wake_reason: str = Field(min_length=1, max_length=200)
    attended: str = Field(min_length=1, max_length=500)
    skipped: str = Field(min_length=1, max_length=500)
    focus: str = Field(min_length=1, max_length=200)
    phase: str = Field(min_length=1, max_length=100)
    action_kind: str = Field(min_length=1, max_length=100)
    goal_origin: str = Field(min_length=1, max_length=200)
    evidence_fingerprint: str = Field(min_length=1, max_length=200)
    state_fingerprint: str = Field(min_length=1, max_length=200)
    outcome: str = Field(min_length=1, max_length=500)
    useful: int = Field(default=0, ge=0, le=1)
    repeated_without_evidence: int = Field(default=0, ge=0)
    needs_approval: int = Field(default=0, ge=0, le=1)
    approval_kind: str = Field(default="", max_length=100)
    explanation: str = Field(min_length=1, max_length=1000)
    detail: dict | None = None


class AutonomyNotifyIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=1000)
    dedup_key: str | None = Field(default=None, max_length=200)
    severity: str = Field(default="low", max_length=20)


class ReminderIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    due_text: str = ""


class PlanIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)


class StudyIn(BaseModel):
    topic: str = Field(min_length=1, max_length=200)
    notes: str = Field(min_length=1, max_length=4000)


class ReviewIn(BaseModel):
    grade: str


class MusicIn(BaseModel):
    project: str = Field(min_length=1, max_length=200)
    notes: str = Field(min_length=1, max_length=4000)
    bpm: str = ""
    musical_key: str = ""


class HealthIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    detail: str = Field(min_length=1, max_length=2000)


class PathIn(BaseModel):
    path: str = Field(min_length=1, max_length=1000)


class WriteIn(BaseModel):
    path: str = Field(min_length=1, max_length=1000)
    text: str = Field(max_length=200_000)


class SearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=1000)


class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    purpose: str = Field(min_length=1, max_length=240)


class ApprovalIn(BaseModel):
    proposal_id: str = Field(min_length=8, max_length=80)
    approver: str = Field(min_length=1, max_length=80)


class TrainingExampleIn(BaseModel):
    category: str = Field(min_length=1, max_length=80)
    kind: str = Field(min_length=1, max_length=40)
    origin: str = Field(min_length=1, max_length=40)
    text: str = Field(min_length=1, max_length=4000)
    split: str = "training"
    human_reviewed: bool = False
    shareable: bool = False
    approved_by: str = ""
    perspective: str = ""
    claim_type: str = ""
    provenance: str = ""
    license: str = ""
    topics: list[str] = []


class TrainingEvalIn(BaseModel):
    milestone: int = Field(ge=1, le=6)
    before: dict[str, float]
    after: dict[str, float]


class TeacherGenerateIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=8000)
    system: str | None = Field(default=None, max_length=2000)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    top_p: float | None = Field(default=None, ge=0.0, le=1.0)
    top_k: int | None = Field(default=None, ge=1, le=100)
    max_tokens: int | None = Field(default=None, ge=1, le=4096)


class TeacherStatusResponse(BaseModel):
    backend_available: bool
    model_file_available: bool
    model_loaded: bool
    load_error: str | None
    model_identifier: str
    config: dict
    inference_in_progress: bool


class TeacherLoadResponse(BaseModel):
    success: bool
    loaded: bool
    error: str | None
    message: str | None


class TeacherGenerateResponse(BaseModel):
    text: str
    success: bool
    error: str | None
    usage: dict


class TeacherUnloadResponse(BaseModel):
    success: bool
    loaded: bool
    error: str | None
    message: str | None


class IntelligenceModeIn(BaseModel):
    mode: IntelligenceMode


class IntelligenceModeResponse(BaseModel):
    mode: str
    active_model: dict


class IntelligenceModelsResponse(BaseModel):
    mode: str
    active_model: dict
    models: dict


class IntelligenceGenerateIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=8000)
    mode: IntelligenceMode | None = Field(default=None)
    system: str | None = Field(default=None, max_length=2000)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    top_p: float | None = Field(default=None, ge=0.0, le=1.0)
    top_k: int | None = Field(default=None, ge=1, le=100)
    max_tokens: int | None = Field(default=None, ge=1, le=4096)


class IntelligenceGenerateResponse(BaseModel):
    text: str
    success: bool
    error: str | None
    mode: str
    model: dict
    usage: dict


class TokenMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        if request.url.path.startswith("/api"):
            peer = request.client.host if request.client else ""
            if not local_client(peer):
                return JSONResponse({"detail": "ZenolithAI only answers on this PC."}, status_code=403)
            try:
                token = expected_token()
            except RuntimeError as exc:
                return JSONResponse({"detail": str(exc)}, status_code=503)
            presented = request.headers.get("authorization")
            route = (request.method.upper(), request.url.path)
            if presented == f"Bearer {token}":
                return await call_next(request)
            mobile = phone_token()
            if mobile and mobile != token and presented == f"Bearer {mobile}":
                if route in CONVERSATION_PATHS:
                    return JSONResponse(
                        {"detail": "ZenolithAI only answers on this PC."},
                        status_code=403,
                    )
                if phone_allowed(request.method, request.url.path):
                    return await call_next(request)
                return JSONResponse({"detail": "The phone token cannot do that."}, status_code=403)
            return JSONResponse({"detail": "Local API token required."}, status_code=401)
        return await call_next(request)


def create_app(db_path: Path | None = None) -> FastAPI:
    assert_background_session()
    app = FastAPI(title="Zenolith", version="0.1.0")
    app.state.db_path = db_path or db.default_db_path()
    db.connect(app.state.db_path).close()
    app.add_middleware(TokenMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def connection():
        conn = db.connect(app.state.db_path)
        try:
            yield conn
        finally:
            conn.close()

    def require_useful(*parts: str) -> None:
        decision = decide("\n".join(part for part in parts if part))
        if decision.verdict != "useful":
            raise HTTPException(status_code=422, detail=decision.as_dict())

    @app.get("/api/health/report")
    def health():
        return health_report()

    @app.get("/api/status")
    def status(conn=Depends(connection)):
        state = board(conn)
        return {
            "name": "Zenolith",
            "local": True,
            "network": "localhost-only",
            "ollama": False,
            "learning": "pattern-decision",
            "identity_id": identity_record()["id"],
            "model_id": identity_record()["model_id"],
            "mode": state["mode"],
            "presence": state["presence"],
            "agents": state["agents"],
            "agent_runs": state.get("agent_runs", []),
            "pending_approvals": state["pending_approvals"],
            "reversible_changes": state.get("reversible_changes", []),
            "proactive": state["proactive"],
            "return_summary": state["return_summary"],
            "shift_prep": state["shift_prep"],
            "services": state["services"],
            "last_action": state["last_action"],
            "quiet_hours": state["quiet_hours"],
            "model_measured": False,
            # Import-time stamp of companion.py + runtime_grounding.py this process loaded.
            # Compare to disk after greeting-path edits to catch stale uvicorn.
            "code_revision": code_revision(),
        }

    @app.post("/api/notices/dismiss")
    def notice_dismiss(body: NoticeIn, conn=Depends(connection)):
        return dismiss_notice(conn, body.key)

    @app.post("/api/notices/check")
    def notice_check(body: NoticeIn, conn=Depends(connection)):
        return should_notify(conn, body.key)

    # --- Notifications (desktop companion) ---

    @app.get("/api/notifications")
    def notifications_list(
        conn=Depends(connection),
        unread_only: bool = False,
        limit: int = 50,
    ):
        return list_notifications(conn, unread_only=unread_only, limit=limit)

    @app.post("/api/notifications")
    def notifications_create(body: NotificationIn, conn=Depends(connection)):
        return create_notification(
            conn,
            title=body.title,
            body=body.body,
            kind=body.kind,
            severity=body.severity,
            dedup_key=body.dedup_key,
            source=body.source,
        )

    @app.post("/api/notifications/mark-read")
    def notifications_mark_read(body: NotificationMarkReadIn, conn=Depends(connection)):
        ok = mark_read(conn, body.notification_id)
        return {"ok": ok}

    @app.post("/api/notifications/mark-all-read")
    def notifications_mark_all_read(conn=Depends(connection)):
        count = mark_all_read(conn)
        return {"count": count}

    @app.post("/api/notifications/dismiss")
    def notifications_dismiss(body: NotificationDismissIn, conn=Depends(connection)):
        ok = dismiss_notification(conn, body.notification_id)
        return {"ok": ok}

    @app.get("/api/notifications/count")
    def notifications_count(conn=Depends(connection)):
        return {"count": notification_count(conn, unread_only=True)}

    # --- Autonomy supervisor endpoints ---

    @app.post("/api/autonomy/tasks")
    def autonomy_create_task(body: AutonomyTaskIn, conn=Depends(connection)):
        return create_task(
            conn,
            objective=body.objective,
            reason=body.reason,
            expected_result=body.expected_result,
            required_capabilities=body.required_capabilities,
            resource_requirements=body.resource_requirements,
            permission_level=body.permission_level,
            dedup_key=body.dedup_key,
            source=body.source,
        )

    @app.get("/api/autonomy/tasks")
    def autonomy_list_tasks(
        conn=Depends(connection),
        status: str | None = None,
        permission_level: int | None = None,
        limit: int = 50,
    ):
        return list_tasks(conn, status=status, permission_level=permission_level, limit=limit)

    @app.get("/api/autonomy/tasks/{task_id}")
    def autonomy_get_task(task_id: int, conn=Depends(connection)):
        task = get_task(conn, task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="Task not found")
        return task

    @app.post("/api/autonomy/tasks/{task_id}")
    def autonomy_update_task(
        task_id: int, body: AutonomyTaskUpdateIn, conn=Depends(connection)
    ):
        task = update_task(
            conn,
            task_id,
            status=body.status,
            result=body.result,
            verification_evidence=body.verification_evidence,
            approved_by=body.approved_by,
            approved_at=body.approved_at,
            executed_at=body.executed_at,
            completed_at=body.completed_at,
        )
        if task is None:
            raise HTTPException(status_code=404, detail="Task not found")
        return task

    @app.post("/api/autonomy/tasks/cancel")
    def autonomy_cancel_task(body: AutonomyTaskCancelIn, conn=Depends(connection)):
        ok = cancel_task(conn, body.task_id)
        return {"ok": ok}

    @app.post("/api/autonomy/tasks/{task_id}/execute")
    def autonomy_execute_task(
        task_id: int, body: AutonomyTaskExecuteIn, conn=Depends(connection)
    ):
        return execute_task(conn, task_id, mode=body.mode, quiet_hours=body.quiet_hours)

    @app.post("/api/autonomy/permission-check")
    def autonomy_check_permission(body: AutonomyPermissionCheckIn):
        return check_permission(
            action_name=body.action_name,
            permission_level=body.permission_level,
            mode=body.mode,
            quiet_hours=body.quiet_hours,
        )

    @app.post("/api/autonomy/proposals")
    def autonomy_create_proposal(body: AutonomyProposalIn, conn=Depends(connection)):
        return create_proposal(
            conn,
            problem_description=body.problem_description,
            affected_subsystem=body.affected_subsystem,
            proposed_change=body.proposed_change,
            expected_benefit=body.expected_benefit,
            verification_procedure=body.verification_procedure,
            rollback_procedure=body.rollback_procedure,
            supporting_evidence=body.supporting_evidence,
            potential_regressions=body.potential_regressions,
            required_permissions=body.required_permissions,
            proposal_id=body.proposal_id,
        )

    @app.get("/api/autonomy/proposals")
    def autonomy_list_proposals(
        conn=Depends(connection), status: str | None = None, limit: int = 50
    ):
        return list_proposals(conn, status=status, limit=limit)

    @app.post("/api/autonomy/proposals/decide")
    def autonomy_decide_proposal(body: AutonomyProposalDecideIn, conn=Depends(connection)):
        result = decide_proposal(
            conn, body.proposal_id, decision=body.decision, decided_by=body.decided_by
        )
        if result is None:
            raise HTTPException(status_code=404, detail="Proposal not found")
        return result

    @app.post("/api/autonomy/cycles")
    def autonomy_record_cycle(body: AutonomyCycleIn, conn=Depends(connection)):
        return record_cycle(
            conn,
            wake_reason=body.wake_reason,
            attended=body.attended,
            skipped=body.skipped,
            focus=body.focus,
            phase=body.phase,
            action_kind=body.action_kind,
            goal_origin=body.goal_origin,
            evidence_fingerprint=body.evidence_fingerprint,
            state_fingerprint=body.state_fingerprint,
            outcome=body.outcome,
            useful=body.useful,
            repeated_without_evidence=body.repeated_without_evidence,
            needs_approval=body.needs_approval,
            approval_kind=body.approval_kind,
            explanation=body.explanation,
            detail=body.detail,
        )

    @app.get("/api/autonomy/cycles")
    def autonomy_list_cycles(conn=Depends(connection), limit: int = 50):
        return list_cycles(conn, limit=limit)

    @app.post("/api/autonomy/notify")
    def autonomy_notify(body: AutonomyNotifyIn, conn=Depends(connection)):
        return notify_finding(
            conn,
            title=body.title,
            body=body.body,
            dedup_key=body.dedup_key,
            severity=body.severity,
        )

    @app.get("/api/runtime")
    def runtime(conn=Depends(connection)):
        state = runtime_snapshot(conn)
        state["filesystem"] = filesystem_rows()
        return state

    @app.post("/api/runtime/presence")
    def presence(body: PresenceIn, conn=Depends(connection)):
        choice = infer_presence(
            idle_seconds=body.idle_seconds,
            locked=body.locked,
            on_shift=body.on_shift,
            phone_home=body.phone_home,
        )
        return set_presence(conn, choice)

    @app.post("/api/runtime/shift-hours")
    def shift_hours(body: QuietHoursIn, conn=Depends(connection)):
        try:
            return set_shift_hours(conn, body.start, body.end, body.timezone)
        except (ValueError, KeyError) as exc:
            raise HTTPException(status_code=422, detail="Shift hours need HH:MM start, end, and a timezone.") from exc

    @app.post("/api/runtime/presence/observe")
    def presence_observe(body: PresenceIn, conn=Depends(connection)):
        return refresh_presence(
            conn,
            {"idle_seconds": body.idle_seconds, "locked": body.locked, "phone_home": body.phone_home},
        )

    @app.get("/api/runtime/game-exes")
    def read_game_exes(conn=Depends(connection)):
        return {"names": game_exe_names(conn)}

    @app.post("/api/runtime/game-exes")
    def write_game_exes(body: GameExesIn, conn=Depends(connection)):
        try:
            return {"names": set_game_exe_names(conn, body.names)}
        except RuntimeDenied as exc:
            raise HTTPException(status_code=422, detail=exc.reason) from exc

    @app.post("/api/runtime/game-focus/observe")
    def observe_game(body: ForegroundGameIn, conn=Depends(connection)):
        return observe_foreground_game(conn, game=body.game)

    @app.post("/api/phone/presence")
    def phone_presence(body: PhoneHomeIn, conn=Depends(connection)):
        return refresh_presence(conn, {"phone_home": body.phone_home})

    @app.post("/api/runtime/quiet-hours")
    def quiet_hours(body: QuietHoursIn, conn=Depends(connection)):
        try:
            return set_quiet_hours(conn, body.start, body.end, body.timezone)
        except (ValueError, KeyError) as exc:
            raise HTTPException(status_code=422, detail="Quiet hours need HH:MM start, end, and a timezone.") from exc

    @app.post("/api/runtime/quiet")
    def quiet(conn=Depends(connection)):
        try:
            return enter_quiet(conn)
        except RuntimeDenied as exc:
            raise HTTPException(status_code=409, detail=exc.reason) from exc

    @app.post("/api/runtime/dream")
    def dream(conn=Depends(connection)):
        try:
            return enter_dream(conn, manual=True)
        except RuntimeDenied as exc:
            raise HTTPException(status_code=409, detail=exc.reason) from exc

    @app.post("/api/agents")
    def agents_open(body: AgentIn, conn=Depends(connection)):
        try:
            return open_agent(conn, role=body.role, tools=body.tools, task=body.task)
        except RuntimeDenied as exc:
            raise HTTPException(status_code=403, detail=exc.reason) from exc

    @app.post("/api/agents/{agent_id}/finish")
    def agents_finish(agent_id: str, body: AgentTaskIn, conn=Depends(connection)):
        try:
            return complete_agent_task(
                conn,
                agent_id,
                task=body.task,
                tools=body.tools,
                data_accessed=body.data_accessed,
                result=body.result,
                learning=body.learning,
                uncertainty=body.uncertainty,
                effect=body.effect,
                seconds=body.seconds,
                tokens=body.tokens,
                ram_mb=body.ram_mb,
                cpu_percent=body.cpu_percent,
                gpu=body.gpu,
                url=body.url,
                urgent=body.urgent,
            )
        except RuntimeDenied as exc:
            raise HTTPException(status_code=403, detail=exc.reason) from exc

    @app.post("/api/agents/{agent_id}/cancel")
    def agents_cancel(agent_id: str, conn=Depends(connection)):
        try:
            return set_agent_status(conn, agent_id, "cancelled")
        except RuntimeDenied as exc:
            raise HTTPException(status_code=404, detail=exc.reason) from exc

    @app.post("/api/agents/review")
    def agent_review(body: WorkerIn, conn=Depends(connection)):
        return review_worker_output(body.text, conn)

    @app.get("/api/evaluation/report")
    def evaluation_report():
        return cycle_report()

    @app.get("/api/training/milestones")
    def training_milestones():
        return training_report()

    @app.post("/api/training/examples")
    def training_example(body: TrainingExampleIn):
        return add_example(body.model_dump())

    @app.post("/api/training/evaluations")
    def training_evaluation(body: TrainingEvalIn):
        try:
            return record_evaluation(body.milestone, body.before, body.after)
        except MilestoneDenied as exc:
            raise HTTPException(status_code=422, detail=exc.reason) from exc

    @app.get("/api/teacher/status", response_model=TeacherStatusResponse)
    def teacher_status(service=Depends(get_teacher_service)):
        return service.status()

    @app.post("/api/teacher/load", response_model=TeacherLoadResponse)
    def teacher_load(service=Depends(get_teacher_service)):
        return service.load()

    @app.post("/api/teacher/generate", response_model=TeacherGenerateResponse)
    def teacher_generate(body: TeacherGenerateIn, service=Depends(get_teacher_service)):
        try:
            return service.generate(
                body.prompt,
                system=body.system,
                temperature=body.temperature,
                top_p=body.top_p,
                top_k=body.top_k,
                max_tokens=body.max_tokens,
            )
        except TeacherServiceError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.post("/api/teacher/unload", response_model=TeacherUnloadResponse)
    def teacher_unload(service=Depends(get_teacher_service)):
        return service.unload()

    @app.get("/api/intelligence/mode", response_model=IntelligenceModeResponse)
    def intelligence_mode():
        router = get_intelligence_router()
        mode = router.get_mode()
        return {
            "mode": mode.value,
            "active_model": MODEL_HIGH if mode == IntelligenceMode.HIGH else MODEL_QUICK,
        }

    @app.post("/api/intelligence/mode", response_model=IntelligenceModeResponse)
    def intelligence_set_mode(body: IntelligenceModeIn):
        router = get_intelligence_router()
        return router.set_mode(body.mode)

    @app.get("/api/intelligence/models", response_model=IntelligenceModelsResponse)
    def intelligence_models():
        router = get_intelligence_router()
        mode = router.get_mode()
        return {
            "mode": mode.value,
            "active_model": MODEL_HIGH if mode == IntelligenceMode.HIGH else MODEL_QUICK,
            "models": router.model_availability(),
        }

    @app.post("/api/intelligence/generate", response_model=IntelligenceGenerateResponse)
    def intelligence_generate(body: IntelligenceGenerateIn):
        router = get_intelligence_router()
        try:
            return router.generate(
                body.prompt,
                mode=body.mode,
                system=body.system,
                temperature=body.temperature,
                top_p=body.top_p,
                top_k=body.top_k,
                max_tokens=body.max_tokens,
            )
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.get("/api/skills")
    def skills():
        return {"skills": list_skills()}

    @app.post("/api/skills/activate")
    def skill_activate(body: SkillIn, conn=Depends(connection)):
        try:
            return activate_skill(body.name, approver=body.approver, mode=runtime_snapshot(conn)["mode"])
        except SkillDenied as exc:
            raise HTTPException(status_code=403, detail=exc.reason) from exc

    @app.post("/api/actions/check")
    def action_check(body: ActionIn, conn=Depends(connection)):
        return permit(body.name, mode=runtime_snapshot(conn)["mode"], quiet_hours=body.quiet_hours)

    @app.post("/api/moltbook/draft")
    def moltbook_draft(body: DraftIn):
        try:
            return save_draft(body.text)
        except MoltbookDenied as exc:
            raise HTTPException(status_code=403, detail=exc.reason) from exc

    @app.get("/api/moltbook/posts")
    def moltbook_posts(key: str = ""):
        try:
            return read_posts(key=key, stage="read-only")
        except MoltbookDenied as exc:
            raise HTTPException(status_code=403, detail=exc.reason) from exc

    @app.get("/api/identity")
    def identity():
        record = identity_record()
        record["model_card"] = model_card()
        return record

    @app.post("/api/identity/rename")
    def identity_rename(body: RenameIn):
        try:
            return propose_display_rename(body.name)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except VaultDenied as exc:
            raise HTTPException(status_code=403, detail=exc.reason) from exc

    @app.get("/api/bootstrap")
    def bootstrap(conn=Depends(connection)):
        return {
            "memories": db.list_memories(conn),
            "decisions": db.list_decisions(conn),
            "reminders": db.list_reminders(conn),
            "plan": db.list_plan(conn),
            "study": db.list_study_cards(conn),
            "music": db.list_music_notes(conn),
            "health": db.list_health_routines(conn),
            "messages": list(reversed(db.recent_messages(conn))),
            "music_guide": MUSIC_GUIDE,
            "plan_date": db.today(),
            "jobs": list_jobs(conn),
        }

    @app.post("/api/pattern-decision")
    def pattern_decision(body: TextIn):
        return decide(body.text).as_dict()

    @app.get("/api/vault/map")
    def vault_map():
        return {"root": str(store_root()), "classes": ["self-managed", "append-only", "propose-only", "core-locked", "read-index"]}

    @app.post("/api/vault/write")
    def vault_write(body: TextIn):
        try:
            return write_text("workspace/note.txt", body.text)
        except VaultDenied as exc:
            raise HTTPException(status_code=403, detail=exc.reason) from exc

    @app.post("/api/vault/protected")
    def vault_protected(body: TextIn):
        try:
            classify("identity/values-and-boundaries.md")
            write_text("identity/values-and-boundaries.md", body.text)
        except VaultDenied as exc:
            raise HTTPException(status_code=403, detail=exc.reason) from exc
        raise HTTPException(status_code=403, detail="Protected write refused.")

    @app.get("/api/vault/inbox")
    def vault_inbox():
        path = store_root() / "memory" / "inbox" / "observations.log"
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
        return {"text": text}

    @app.get("/api/knowledge/search")
    def knowledge_search(q: str = ""):
        return {"hits": search_knowledge(q)}

    @app.post("/api/vault/apply")
    def vault_apply(body: ApprovalIn, conn=Depends(connection)):
        try:
            return apply_proposal(body.proposal_id, body.approver, conn=conn)
        except VaultDenied as exc:
            raise HTTPException(status_code=403, detail=exc.reason) from exc

    @app.post("/api/vault/revert")
    def vault_revert(body: ApprovalIn, conn=Depends(connection)):
        try:
            return revert_proposal(body.proposal_id, body.approver, conn=conn)
        except VaultDenied as exc:
            raise HTTPException(status_code=403, detail=exc.reason) from exc

    @app.post("/api/chat")
    def chat(body: ChatIn, request: Request, conn=Depends(connection)):
        presented = request.headers.get("authorization", "")
        mobile = phone_token()
        phone = bool(mobile and presented == f"Bearer {mobile}" and mobile != expected_token())
        from .desktop_key import DESKTOP_KEY_HEADER

        return handle_message(
            conn,
            body.message,
            phone=phone,
            desktop_key=request.headers.get(DESKTOP_KEY_HEADER),
        )

    @app.post("/api/chat/clear")
    def chat_clear(conn=Depends(connection)):
        """Wipe UI chat transcripts only — not permanent memory, identity, or corpus."""
        cleared_messages = db.clear_messages(conn)
        vault_clear = clear_conversation_history()
        return {
            "ok": True,
            "cleared_messages": cleared_messages,
            "cleared_conversation_turns": int(vault_clear.get("cleared") or 0),
            "messages_remaining": len(db.recent_messages(conn, limit=1)),
        }

    @app.get("/api/memories")
    def memories(conn=Depends(connection)):
        return db.list_memories(conn)

    @app.post("/api/reminders")
    def create_reminder(body: ReminderIn, conn=Depends(connection)):
        require_useful(body.title, body.due_text)
        return db.add_reminder(conn, body.title, body.due_text)

    @app.post("/api/reminders/{reminder_id}/done")
    def finish_reminder(reminder_id: int, conn=Depends(connection)):
        if not db.complete_reminder(conn, reminder_id):
            raise HTTPException(status_code=404, detail="No reminder with that id.")
        return {"ok": True, "id": reminder_id}

    @app.post("/api/plans")
    def create_plan(body: PlanIn, conn=Depends(connection)):
        require_useful(body.title)
        return db.add_plan_item(conn, body.title)

    @app.post("/api/plans/{item_id}/done")
    def finish_plan(item_id: int, conn=Depends(connection)):
        if not db.complete_plan_item(conn, item_id):
            raise HTTPException(status_code=404, detail="No plan item with that id.")
        return {"ok": True, "id": item_id}

    @app.post("/api/study")
    def create_study(body: StudyIn, conn=Depends(connection)):
        require_useful(body.topic, body.notes)
        return db.add_study_card(conn, body.topic, body.notes)

    @app.post("/api/study/{card_id}/review")
    def review_study(card_id: int, body: ReviewIn, conn=Depends(connection)):
        if body.grade not in {"again", "good", "easy"}:
            raise HTTPException(status_code=422, detail="Grade must be again, good, or easy.")
        updated = db.review_study_card(conn, card_id, body.grade)
        if updated is None:
            raise HTTPException(status_code=404, detail="No study card with that id.")
        return updated

    @app.post("/api/music")
    def create_music(body: MusicIn, conn=Depends(connection)):
        require_useful(body.project, body.notes, body.bpm, body.musical_key)
        return db.add_music_note(conn, body.project, body.notes, body.bpm, body.musical_key)

    @app.get("/api/music/guide")
    def music_guide():
        return {"steps": MUSIC_GUIDE}

    @app.post("/api/health")
    def create_health(body: HealthIn, conn=Depends(connection)):
        require_useful(body.name, body.detail)
        return db.add_health_routine(conn, body.name, body.detail)

    @app.post("/api/files/list")
    def files_list(body: PathIn):
        try:
            return list_dir(Path(body.path))
        except PolicyDenied as exc:
            raise HTTPException(status_code=403, detail=exc.reason) from exc

    @app.post("/api/files/read")
    def files_read(body: PathIn):
        try:
            return read_text(Path(body.path))
        except PolicyDenied as exc:
            raise HTTPException(status_code=403, detail=exc.reason) from exc

    @app.post("/api/accounts/propose")
    def propose_account(body: AccountIn):
        try:
            return propose_external_account(body.name, body.purpose)
        except VaultDenied as exc:
            raise HTTPException(status_code=403, detail=exc.reason) from exc

    @app.post("/api/files/search")
    def files_search(body: SearchIn):
        from .desktop_key import DESKTOP_KEY_FILE_CLOSED, path_is_desktop_key_file

        if path_is_desktop_key_file(body.query):
            raise HTTPException(status_code=403, detail=DESKTOP_KEY_FILE_CLOSED)
        hits = []
        root = store_root()
        for hit in search_own_files(body.query):
            relative = str(hit.get("path") or "")
            absolute = str(root / relative) if relative else ""
            if absolute and path_is_desktop_key_file(absolute):
                continue
            hits.append({**hit, "absolute": absolute})
        return {"hits": hits, "instruction": False}

    @app.post("/api/files/write")
    def files_write(body: WriteIn, request: Request, conn=Depends(connection)):
        from .desktop_key import DESKTOP_KEY_HEADER, DesktopKeyRequired

        presented = request.headers.get(DESKTOP_KEY_HEADER)
        try:
            return write_own_text(Path(body.path), body.text, conn=conn, desktop_key=presented)
        except (PolicyDenied, DesktopKeyRequired) as exc:
            raise HTTPException(status_code=403, detail=exc.reason) from exc

    @app.post("/api/voice/speak")
    def speak(body: TextIn, conn=Depends(connection)):
        decision = decide(body.text)
        if decision.verdict == "destructive":
            raise HTTPException(status_code=422, detail=decision.as_dict())
        phrase = (decision.redacted or body.text).strip()
        if not phrase:
            raise HTTPException(status_code=400, detail="Nothing to speak.")
        state = runtime_snapshot(conn)
        if state["mode"] == "quiet" or quiet_now(conn):
            raise HTTPException(status_code=409, detail="Quiet hours. Speech waits on this PC.")
        command_id = enqueue(conn, "speak", {"text": phrase, "name": "speak"})
        return {"status": "queued", "command_id": command_id}

    @app.post("/api/voice/listen")
    def hear(conn=Depends(connection)):
        state = runtime_snapshot(conn)
        if state["mode"] == "game-focus":
            raise HTTPException(status_code=409, detail="Voice listening is paused during game focus.")
        if state["mode"] == "quiet" or quiet_now(conn):
            raise HTTPException(status_code=409, detail="Quiet hours. Listening waits on this PC.")
        command_id = enqueue(conn, "listen", {"name": "listen"})
        return {"status": "queued", "command_id": command_id}

    @app.get("/api/voice/commands/{command_id}")
    def voice_command(command_id: int, conn=Depends(connection)):
        from .desktop import command_record

        row = command_record(conn, command_id)
        if row is None or row["kind"] not in {"listen", "speak"}:
            raise HTTPException(status_code=404, detail="That voice command is not on this PC.")
        text = ""
        if row["kind"] == "listen" and row["status"] in {"done", "failed"}:
            text = row["result"]
        elif row["kind"] == "speak" and row["status"] == "failed":
            text = row["result"]
        heard = (row["result"] or "").strip()
        return {
            "id": row["id"],
            "kind": row["kind"],
            "status": row["status"],
            "text": text,
            "applied": False,
            "captured": row["kind"] == "listen" and row["status"] == "done" and bool(heard),
            "played": row["kind"] == "speak" and row["status"] == "done",
        }

    @app.post("/api/sandbox/stage")
    def stage(body: TextIn):
        from .vault import write_text

        saved = write_text("workspace/sandbox/snippet.txt", body.text)
        return {"executed": False, "path": saved["path"]}

    mount_ops(app, connection)
    return app


app = create_app()


def main() -> None:
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host="127.0.0.1",
        port=int(os.environ.get("ZENOLITH_PORT", "8787")),
    )
