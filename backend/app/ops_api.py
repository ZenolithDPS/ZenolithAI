"""Scheduler, services, launches, and account info for the local API."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field

from . import db
from .audit import list_actions, list_services
from .auto_cron import (
    AutoCronError,
    apply_windows,
    approve_proposal,
    list_proposals,
    propose,
    propose_dry_run,
    reject_proposal,
    schema_card,
)
from .brain_activity import (
    BrainActivityError,
    list_cycles as list_brain_cycles,
    run_cycle as run_brain_cycle,
    schema_card as brain_activity_schema,
    set_paused as set_brain_paused,
    simulate_acceptance as simulate_brain_acceptance,
    status as brain_activity_status,
)
from .cognition import assess_turn
from .optimizer import (
    OptimizerError,
    dry_run_report,
    list_optimization_proposals,
    permanent_delete,
    propose_from_scan,
    protect_list,
    quarantine_proposal,
    reject_optimization,
    schema_card as optimizer_schema,
)
from .cronjob import (
    ScheduleError,
    create_job,
    delete_job,
    get_job,
    list_jobs,
    list_runs,
    queue_schedule_approval,
    run_job,
    set_enabled,
    tick,
    update_job,
)
from .desktop import enqueue, pending_commands
from .home import install_plan
from .launcher import LaunchError, approve_confirmation, deny_confirmation, launch_target, list_allowlist, list_confirmations, request_allowlist
from .power import POWER_LIMIT, get_setting, probe_wake, queue_wake, store_wake_address


class JobIn(BaseModel):
    name: str
    cron: str
    timezone: str = "America/New_York"
    target_type: str = "internal"
    target: str = "disk_snapshot"
    enabled: bool = True
    retry_limit: int = 0
    retry_delay_seconds: int = 60
    misfire_policy: str = "skip"
    preapproved: bool = False


class JobPatch(BaseModel):
    name: str | None = None
    cron: str | None = None
    timezone: str | None = None
    target_type: str | None = None
    target: str | None = None
    enabled: bool | None = None
    retry_limit: int | None = None
    retry_delay_seconds: int | None = None
    misfire_policy: str | None = None
    preapproved: bool | None = None


class AutoCronProposeIn(BaseModel):
    operation: str = "create"
    owner: str = "daelia"
    purpose: str
    name: str
    cron: str = "0 9 * * *"
    timezone: str = "America/New_York"
    stop_condition: str = "manual disable or proposal reject"
    logs_path: str | None = None
    rollback_plan: str = (
        "Reject or disable the proposal; Unregister-ScheduledTask only after separate Windows apply approve."
    )
    disable_on_reject: bool = True
    job_id: int | None = None
    target_type: str = "internal"
    target: str = "disk_snapshot"
    windows_task_name: str | None = None


class AllowIn(BaseModel):
    name: str
    argv: list[str]


class LaunchIn(BaseModel):
    id: int


class MacIn(BaseModel):
    mac: str = Field(min_length=11, max_length=32)
    confirm: bool = False


class FinishIn(BaseModel):
    status: str
    result: str = ""


class NoteIn(BaseModel):
    title: str = "Zenolith"
    body: str = ""


class BrainCycleIn(BaseModel):
    wake_reason: str = "manual"
    overlay: dict | None = None
    ignore_pause: bool = False


class BrainPauseIn(BaseModel):
    paused: bool = True


def mount_ops(app, connection) -> None:
    def _schedule_error(exc: ScheduleError) -> HTTPException:
        return HTTPException(status_code=422, detail=str(exc))

    def _auto_cron_error(exc: AutoCronError) -> HTTPException:
        return HTTPException(status_code=422, detail=str(exc))

    @app.get("/api/auto-cron/schema")
    def auto_cron_schema():
        return schema_card()

    @app.get("/api/auto-cron/proposals")
    def auto_cron_proposals(status: str | None = None, conn=Depends(connection)):
        try:
            return list_proposals(conn, status=status)
        except AutoCronError as exc:
            raise _auto_cron_error(exc) from exc

    @app.post("/api/auto-cron/propose")
    def auto_cron_propose(body: AutoCronProposeIn, conn=Depends(connection)):
        payload = body.model_dump()
        if payload.get("logs_path") is None:
            payload.pop("logs_path", None)
        if payload.get("windows_task_name") is None:
            payload.pop("windows_task_name", None)
        try:
            return propose(conn, payload)
        except (AutoCronError, ScheduleError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/auto-cron/proposals/{proposal_id}/dry-run")
    def auto_cron_dry_run(proposal_id: int, conn=Depends(connection)):
        try:
            return propose_dry_run(conn, proposal_id)
        except AutoCronError as exc:
            raise _auto_cron_error(exc) from exc

    @app.post("/api/auto-cron/proposals/{proposal_id}/approve")
    def auto_cron_approve(proposal_id: int, request: Request, conn=Depends(connection)):
        from .desktop_key import DESKTOP_KEY_HEADER, DesktopKeyRequired

        presented = request.headers.get(DESKTOP_KEY_HEADER)
        try:
            return approve_proposal(conn, proposal_id, desktop_key=presented)
        except DesktopKeyRequired as exc:
            raise HTTPException(status_code=403, detail=exc.reason) from exc
        except (AutoCronError, ScheduleError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/auto-cron/proposals/{proposal_id}/reject")
    def auto_cron_reject(proposal_id: int, conn=Depends(connection)):
        try:
            return reject_proposal(conn, proposal_id)
        except AutoCronError as exc:
            raise _auto_cron_error(exc) from exc

    @app.post("/api/auto-cron/proposals/{proposal_id}/apply-windows")
    def auto_cron_apply_windows(proposal_id: int, conn=Depends(connection)):
        try:
            result = apply_windows(conn, proposal_id)
        except AutoCronError as exc:
            raise _auto_cron_error(exc) from exc
        raise HTTPException(status_code=403, detail=result)

    @app.get("/api/cognition")
    def cognition_state():
        """Read-only simulated self-model/metacognition interface. No turn
        evidence is supplied here, so uncertainty stays 'unknown'; per-turn
        snapshots ride in chat effects. Performs no writes or tool calls."""
        return assess_turn()

    @app.get("/api/brain-activity/schema")
    def brain_schema():
        return brain_activity_schema()

    @app.get("/api/brain-activity/status")
    def brain_status(conn=Depends(connection)):
        return brain_activity_status(conn)

    @app.get("/api/brain-activity/cycles")
    def brain_cycles(limit: int = 30, conn=Depends(connection)):
        return list_brain_cycles(conn, limit=limit)

    @app.post("/api/brain-activity/run")
    def brain_run(body: BrainCycleIn, conn=Depends(connection)):
        try:
            return run_brain_cycle(
                conn,
                wake_reason=body.wake_reason or "manual",
                overlay=body.overlay,
                ignore_pause=body.ignore_pause,
            )
        except BrainActivityError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/brain-activity/pause")
    def brain_pause(body: BrainPauseIn, conn=Depends(connection)):
        return set_brain_paused(conn, body.paused)

    @app.post("/api/brain-activity/simulate-acceptance")
    def brain_simulate(conn=Depends(connection)):
        return simulate_brain_acceptance(conn)

    @app.get("/api/optimizer/schema")
    def optimizer_schema_route():
        return optimizer_schema()

    @app.get("/api/optimizer/protect-list")
    def optimizer_protect_list():
        return protect_list()

    @app.post("/api/optimizer/scan")
    def optimizer_scan():
        return dry_run_report()

    @app.get("/api/optimizer/proposals")
    def optimizer_proposals(status: str | None = None, conn=Depends(connection)):
        return list_optimization_proposals(conn, status=status)

    @app.post("/api/optimizer/propose")
    def optimizer_propose(conn=Depends(connection)):
        return propose_from_scan(conn)

    @app.post("/api/optimizer/proposals/{proposal_id}/reject")
    def optimizer_reject(proposal_id: int, conn=Depends(connection)):
        try:
            return reject_optimization(conn, proposal_id)
        except OptimizerError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/optimizer/proposals/{proposal_id}/quarantine")
    def optimizer_quarantine(proposal_id: int, request: Request, conn=Depends(connection)):
        from .desktop_key import DESKTOP_KEY_HEADER, DesktopKeyRequired

        presented = request.headers.get(DESKTOP_KEY_HEADER)
        try:
            return quarantine_proposal(conn, proposal_id, desktop_key=presented)
        except DesktopKeyRequired as exc:
            raise HTTPException(status_code=403, detail=exc.reason) from exc
        except OptimizerError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/optimizer/proposals/{proposal_id}/delete")
    def optimizer_delete(proposal_id: int, conn=Depends(connection)):
        try:
            result = permanent_delete(conn, proposal_id)
        except OptimizerError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        raise HTTPException(status_code=403, detail=result)

    @app.get("/api/jobs")
    def jobs(conn=Depends(connection)):
        return list_jobs(conn)

    @app.post("/api/jobs")
    def add_job(body: JobIn, conn=Depends(connection)):
        try:
            return create_job(conn, body.model_dump())
        except ScheduleError as exc:
            raise _schedule_error(exc) from exc

    @app.post("/api/jobs/{job_id}/approve-schedule")
    def approve_schedule(job_id: int, conn=Depends(connection)):
        try:
            return queue_schedule_approval(conn, job_id)
        except ScheduleError as exc:
            raise _schedule_error(exc) from exc

    @app.patch("/api/jobs/{job_id}")
    def edit_job(job_id: int, body: JobPatch, conn=Depends(connection)):
        fields = {key: value for key, value in body.model_dump().items() if value is not None}
        try:
            return update_job(conn, job_id, fields)
        except ScheduleError as exc:
            raise _schedule_error(exc) from exc

    @app.delete("/api/jobs/{job_id}")
    def remove_job(job_id: int, conn=Depends(connection)):
        try:
            delete_job(conn, job_id)
        except ScheduleError as exc:
            raise _schedule_error(exc) from exc
        return {"ok": True, "id": job_id}

    @app.post("/api/jobs/{job_id}/enable")
    def enable_job(job_id: int, conn=Depends(connection)):
        try:
            return set_enabled(conn, job_id, True)
        except ScheduleError as exc:
            raise _schedule_error(exc) from exc

    @app.post("/api/jobs/{job_id}/disable")
    def disable_job(job_id: int, conn=Depends(connection)):
        try:
            return set_enabled(conn, job_id, False)
        except ScheduleError as exc:
            raise _schedule_error(exc) from exc

    @app.get("/api/jobs/{job_id}/runs")
    def runs(job_id: int, conn=Depends(connection)):
        if get_job(conn, job_id) is None:
            raise HTTPException(status_code=404, detail="No job with that id.")
        return list_runs(conn, job_id)

    @app.post("/api/jobs/{job_id}/run")
    def run_now(job_id: int, conn=Depends(connection)):
        try:
            return run_job(conn, job_id, now=datetime.now(timezone.utc))
        except ScheduleError as exc:
            raise _schedule_error(exc) from exc

    @app.post("/api/scheduler/tick")
    def scheduler_tick(conn=Depends(connection)):
        return tick(conn, datetime.now(timezone.utc))

    @app.get("/api/allowlist")
    def allowlist(conn=Depends(connection)):
        return list_allowlist(conn)

    @app.post("/api/allowlist")
    def add_allow(body: AllowIn, conn=Depends(connection)):
        try:
            return request_allowlist(conn, body.name, body.argv)
        except LaunchError as exc:
            raise HTTPException(status_code=422, detail=exc.reason) from exc

    @app.post("/api/launch")
    def launch(body: LaunchIn, conn=Depends(connection)):
        try:
            return launch_target(conn, body.id, source="api", confirmed=False)
        except LaunchError as exc:
            raise HTTPException(status_code=403, detail=exc.reason) from exc

    @app.post("/api/launch/ui")
    def launch_ui(conn=Depends(connection)):
        try:
            return launch_target(conn, "open_ui", source="api", confirmed=False)
        except LaunchError as exc:
            raise HTTPException(status_code=403, detail=exc.reason) from exc

    @app.get("/api/confirmations")
    def confirmations(conn=Depends(connection)):
        return list_confirmations(conn, "pending")

    @app.post("/api/confirmations/{confirmation_id}/approve")
    def approve(confirmation_id: int, request: Request, conn=Depends(connection)):
        from .desktop_key import DESKTOP_KEY_HEADER, DesktopKeyRequired

        presented = request.headers.get(DESKTOP_KEY_HEADER)
        try:
            return approve_confirmation(conn, confirmation_id, desktop_key=presented)
        except DesktopKeyRequired as exc:
            raise HTTPException(status_code=403, detail=exc.reason) from exc
        except (LaunchError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/confirmations/{confirmation_id}/deny")
    def deny(confirmation_id: int, conn=Depends(connection)):
        try:
            return deny_confirmation(conn, confirmation_id)
        except LaunchError as exc:
            raise HTTPException(status_code=422, detail=exc.reason) from exc

    @app.post("/api/tray/desktop-key")
    async def register_tray_desktop_key(request: Request):
        from .desktop_key import DESKTOP_KEY_HEADER, DesktopKeyRequired, register_desktop_key_hash

        try:
            payload = await request.json()
        except Exception:
            raise HTTPException(status_code=422, detail="The desktop key registration is a SHA-256 hash.")
        digest = payload.get("sha256") if isinstance(payload, dict) else None
        presented = request.headers.get(DESKTOP_KEY_HEADER)
        conn = db.connect(request.app.state.db_path)
        try:
            return register_desktop_key_hash(
                conn,
                "" if digest is None else str(digest),
                desktop_key=presented,
            )
        except DesktopKeyRequired as exc:
            raise HTTPException(status_code=403, detail=exc.reason) from exc
        except ValueError:
            raise HTTPException(status_code=422, detail="The desktop key registration is a SHA-256 hash.")
        finally:
            conn.close()

    @app.get("/api/tray/pending")
    def tray_pending(conn=Depends(connection)):
        from .runtime import desktop_hold

        commands = pending_commands(conn)
        confirmations = list_confirmations(conn, "pending")
        if desktop_hold(conn):
            commands = [
                command
                for command in commands
                if isinstance(command.get("payload"), dict) and command["payload"].get("urgent")
            ]
            confirmations = []
        return {"confirmations": confirmations, "commands": commands}

    @app.post("/api/tray/commands/{command_id}/finish")
    def finish(command_id: int, body: FinishIn, conn=Depends(connection)):
        from .desktop import finish_command

        status = body.status
        if status not in {"done", "failed", "denied"}:
            raise HTTPException(status_code=422, detail="Status must be done, failed, or denied.")
        finish_command(conn, command_id, status, body.result)
        return {"ok": True}

    @app.post("/api/tray/notify")
    def tray_notify(body: NoteIn, conn=Depends(connection)):
        title = (body.title or "Zenolith")[:80]
        text = (body.body or "")[:300]
        command_id = enqueue(conn, "notify", {"title": title, "body": text, "name": "notify"})
        return {"status": "queued", "command_id": command_id}

    @app.get("/api/services")
    def services(conn=Depends(connection)):
        return list_services(conn)

    @app.post("/api/services/{name}/restart")
    def restart_service(name: str, conn=Depends(connection)):
        if name not in {"backend", "frontend", "scheduler"}:
            raise HTTPException(status_code=404, detail="Unknown service.")
        existing = conn.execute(
            "SELECT id FROM confirmations WHERE status = 'pending' AND action = 'service.restart' AND target = ?",
            (name,),
        ).fetchone()
        if existing is not None:
            return {
                "ok": True,
                "status": "needs_confirmation",
                "confirmation_id": int(existing["id"]),
                "target": name,
                "detail": "Waiting for confirmation in the tray companion.",
            }
        cur = conn.execute(
            "INSERT INTO confirmations (created_at, action, target, detail, status) VALUES (?,?,?,?,?)",
            (db.now(), "service.restart", name, "", "pending"),
        )
        conn.commit()
        from .audit import log_action

        log_action(conn, "service.restart", name, "needs_confirmation")
        return {
            "ok": True,
            "status": "needs_confirmation",
            "confirmation_id": int(cur.lastrowid),
            "target": name,
            "detail": "Waiting for confirmation in the tray companion.",
        }

    @app.get("/api/action-log")
    def action_log(conn=Depends(connection)):
        return list_actions(conn)

    @app.get("/api/account")
    def account():
        import os

        user = os.environ.get("USERNAME", "")
        try:
            plan = install_plan(user or "interactive-user")
        except RuntimeError:
            plan = install_plan("interactive-user")
        return {
            "service_account": "ZenolithAI",
            "administrator": False,
            "desktop_session": "tray companion under your own account",
            "current_user": user,
            "plan": plan,
            "power": POWER_LIMIT,
        }

    @app.get("/api/power")
    def power(conn=Depends(connection)):
        info = probe_wake()
        info["wol_mac_set"] = bool(get_setting(conn, "wol_mac"))
        return info

    @app.post("/api/power/mac")
    def save_mac(body: MacIn, request: Request, conn=Depends(connection)):
        from .desktop_key import DESKTOP_KEY_HEADER, DesktopKeyRequired

        presented = request.headers.get(DESKTOP_KEY_HEADER)
        try:
            return store_wake_address(conn, body.mac, confirm=body.confirm, desktop_key=presented)
        except DesktopKeyRequired as exc:
            raise HTTPException(status_code=403, detail=exc.reason) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/power/wake")
    def wake(conn=Depends(connection)):
        try:
            return queue_wake(conn)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/api/training/dataset")
    def training_dataset():
        from . import lora_pipeline, lora_runner, training_db

        db_stats = (
            training_db.stats()
            if training_db.default_db_path().is_file()
            else training_db.sync_from_corpus()
        )
        return {
            "dataset_db": db_stats,
            "gates": lora_pipeline.gate_check(),
            "capacity": lora_runner.estimate_capacity(),
        }
