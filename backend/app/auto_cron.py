"""Propose-only auto-cron (ZP-20). Silence ≠ approval. Never Register-ScheduledTask here."""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import db
from .audit import log_action
from .cronjob import (
    ScheduleError,
    create_job,
    delete_job,
    get_job,
    set_enabled,
    update_job,
    validate_cron,
    validate_timezone,
)

OPERATIONS = ("create", "edit", "pause", "remove")
STATUSES = ("pending", "approved", "rejected")
DEFAULT_TASK_PATH = "\\ZenolithAI\\"
DEFAULT_LOGS_ROOT = "C:\\ProgramData\\ZenolithAI\\logs\\auto-cron"
PROJECT_ROOT = Path(__file__).resolve().parents[2]
RUN_SCHEDULER = PROJECT_ROOT / "services" / "account" / "run-scheduler.cmd"

# Hard refuse: this module never invokes Windows task registration.
_REGISTER_CALLABLES = ("Register-ScheduledTask", "schtasks /Create", "Unregister-ScheduledTask")


class AutoCronError(ValueError):
    pass


def _clean_text(value: str, *, field: str, minimum: int = 1, maximum: int = 500) -> str:
    text = " ".join(str(value or "").split())
    if len(text) < minimum:
        raise AutoCronError(f"{field} is required.")
    if len(text) > maximum:
        raise AutoCronError(f"{field} is too long.")
    return text


def _task_name(name: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-")
    if not slug:
        slug = "job"
    return f"AutoCron-{slug[:48]}"


def _row(row) -> dict:
    item = dict(row)
    item["disable_on_reject"] = bool(item["disable_on_reject"])
    item["windows_registered"] = bool(item["windows_registered"])
    item["silence_is_not_approval"] = True
    item["windows_apply_allowed"] = False
    return item


def get_proposal(conn, proposal_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM cron_proposals WHERE id = ?", (proposal_id,)).fetchone()
    return _row(row) if row else None


def list_proposals(conn, *, status: str | None = None) -> list[dict]:
    if status:
        if status not in STATUSES:
            raise AutoCronError("Status must be pending, approved, or rejected.")
        rows = conn.execute(
            "SELECT * FROM cron_proposals WHERE status = ? ORDER BY id DESC",
            (status,),
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM cron_proposals ORDER BY id DESC").fetchall()
    return [_row(row) for row in rows]


def _validate_proposal_fields(fields: dict, *, operation: str) -> dict:
    if operation not in OPERATIONS:
        raise AutoCronError("Operation must be create, edit, pause, or remove.")
    owner = _clean_text(fields.get("owner", "daelia"), field="owner", minimum=2, maximum=80)
    purpose = _clean_text(fields.get("purpose", ""), field="purpose", minimum=3, maximum=400)
    name = _clean_text(fields.get("name", ""), field="name", minimum=3, maximum=120)
    cron = validate_cron(str(fields.get("cron", "0 9 * * *")))
    timezone = validate_timezone(str(fields.get("timezone", "America/New_York")))
    stop_condition = _clean_text(
        fields.get("stop_condition", "manual disable or proposal reject"),
        field="stop_condition",
        minimum=3,
        maximum=400,
    )
    logs_path = _clean_text(
        fields.get("logs_path", f"{DEFAULT_LOGS_ROOT}\\{_task_name(name)}.log"),
        field="logs_path",
        minimum=3,
        maximum=260,
    )
    rollback_plan = _clean_text(
        fields.get(
            "rollback_plan",
            "Reject or disable the proposal; Unregister-ScheduledTask only after separate Windows apply approve.",
        ),
        field="rollback_plan",
        minimum=3,
        maximum=500,
    )
    disable_on_reject = 1 if fields.get("disable_on_reject", True) else 0
    job_id = fields.get("job_id")
    if operation in {"edit", "pause", "remove"}:
        if job_id is None:
            raise AutoCronError(f"{operation} proposals need job_id.")
        try:
            job_id = int(job_id)
        except (TypeError, ValueError) as exc:
            raise AutoCronError("job_id must be an integer.") from exc
    else:
        job_id = int(job_id) if job_id is not None else None
    target_type = str(fields.get("target_type", "internal"))
    target = str(fields.get("target", "disk_snapshot")).strip()
    windows_task_name = _clean_text(
        fields.get("windows_task_name", _task_name(name)),
        field="windows_task_name",
        minimum=3,
        maximum=64,
    )
    return {
        "operation": operation,
        "owner": owner,
        "purpose": purpose,
        "name": name,
        "cron": cron,
        "timezone": timezone,
        "stop_condition": stop_condition,
        "logs_path": logs_path,
        "rollback_plan": rollback_plan,
        "disable_on_reject": disable_on_reject,
        "job_id": job_id,
        "target_type": target_type,
        "target": target,
        "windows_task_name": windows_task_name,
    }


def propose(conn, fields: dict) -> dict:
    """Create a pending proposal. Does not mutate jobs and does not touch Windows tasks."""
    operation = str(fields.get("operation", "create")).strip().lower()
    clean = _validate_proposal_fields(fields, operation=operation)
    if operation in {"edit", "pause", "remove"}:
        if get_job(conn, int(clean["job_id"])) is None:
            raise AutoCronError("No job with that id.")
    stamp = db.now()
    detail = json.dumps(
        {
            "silence_is_not_approval": True,
            "windows_apply_allowed": False,
            "note": "Pending until explicit approve or reject.",
        }
    )
    cur = conn.execute(
        "INSERT INTO cron_proposals ("
        "created_at, updated_at, status, operation, owner, purpose, name, cron, timezone, "
        "stop_condition, logs_path, rollback_plan, disable_on_reject, job_id, target_type, target, "
        "windows_task_name, windows_registered, applied_job_id, detail, resolved_at"
        ") VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,NULL,?,NULL)",
        (
            stamp,
            stamp,
            "pending",
            clean["operation"],
            clean["owner"],
            clean["purpose"],
            clean["name"],
            clean["cron"],
            clean["timezone"],
            clean["stop_condition"],
            clean["logs_path"],
            clean["rollback_plan"],
            clean["disable_on_reject"],
            clean["job_id"],
            clean["target_type"],
            clean["target"],
            clean["windows_task_name"],
            detail,
        ),
    )
    conn.commit()
    proposal_id = int(cur.lastrowid)
    log_action(conn, "auto_cron.propose", str(proposal_id), "pending", detail=clean["operation"])
    proposal = get_proposal(conn, proposal_id)
    assert proposal is not None
    proposal["dry_run"] = dry_run_register(proposal)
    return proposal


def dry_run_register(proposal: dict) -> dict:
    """Print the Register-ScheduledTask that *would* run. Never executes it."""
    task_name = proposal["windows_task_name"] or _task_name(proposal["name"])
    execute = str(RUN_SCHEDULER)
    # Cron → daily/weekly trigger text for human review (not applied).
    cron_fields = proposal["cron"].split()
    minute, hour = cron_fields[0], cron_fields[1]
    trigger = (
        f'New-ScheduledTaskTrigger -Daily -At "{int(hour):02d}:{int(minute):02d}"'
        if minute.isdigit() and hour.isdigit()
        else f"# Review cron {proposal['cron']} in {proposal['timezone']} and choose an equivalent trigger"
    )
    # Password stays in an interactive prompt placeholder — never embedded.
    proposal_ref = proposal.get("id", "PENDING")
    command = (
        '$cred = Get-Credential -UserName "DESKTOP-M19GFLI\\ZenolithAI" '
        '-Message "DRY-RUN ONLY. Do not paste the password into chat."\n'
        f'Register-ScheduledTask -TaskPath "{DEFAULT_TASK_PATH}" -TaskName "{task_name}" '
        f'-Action (New-ScheduledTaskAction -Execute "{execute}" '
        f'-Argument "--job-proposal {proposal_ref}") '
        f"-Trigger ({trigger}) "
        "-User $cred.UserName -Password $cred.GetNetworkCredential().Password "
        "-RunLevel Limited"
    )
    disable_cmd = (
        f'Disable-ScheduledTask -TaskPath "{DEFAULT_TASK_PATH}" -TaskName "{task_name}"'
    )
    rollback_cmd = (
        f'Unregister-ScheduledTask -TaskPath "{DEFAULT_TASK_PATH}" -TaskName "{task_name}" -Confirm:$false'
    )
    return {
        "applied": False,
        "windows_apply_allowed": False,
        "reason": "Dry-run only. Real Register-ScheduledTask needs a separate Windows apply approve.",
        "task_path": DEFAULT_TASK_PATH,
        "task_name": task_name,
        "logs_path": proposal["logs_path"],
        "stop_condition": proposal["stop_condition"],
        "rollback_plan": proposal["rollback_plan"],
        "register_command": command,
        "disable_command": disable_cmd,
        "rollback_command": rollback_cmd,
        "verify_command": (
            'Get-ScheduledTask | Where-Object { $_.TaskPath -like "\\ZenolithAI\\*" }'
        ),
    }


def propose_dry_run(conn, proposal_id: int) -> dict:
    proposal = get_proposal(conn, proposal_id)
    if proposal is None:
        raise AutoCronError("No proposal with that id.")
    payload = dry_run_register(proposal)
    log_action(conn, "auto_cron.dry_run", str(proposal_id), "printed", detail=payload["task_name"])
    return {"proposal_id": proposal_id, "status": proposal["status"], **payload}


def _require_pending(proposal: dict) -> None:
    if proposal["status"] != "pending":
        raise AutoCronError(f"Proposal is already {proposal['status']}.")


def approve_proposal(conn, proposal_id: int, *, desktop_key: str | None = None) -> dict:
    """Explicit approve → durable in-app job change only. Never registers a Windows task."""
    from .desktop_key import DesktopKeyRequired, desktop_key_matches

    proposal = get_proposal(conn, proposal_id)
    if proposal is None:
        raise AutoCronError("No proposal with that id.")
    _require_pending(proposal)
    if not desktop_key_matches(conn, desktop_key):
        log_action(
            conn,
            "auto_cron.approve",
            str(proposal_id),
            "refused",
            detail="desktop key required",
            confirmed=False,
        )
        raise DesktopKeyRequired("Approving an auto-cron proposal needs the desktop companion key.")

    applied_job_id = proposal.get("job_id")
    operation = proposal["operation"]
    try:
        if operation == "create":
            job = create_job(
                conn,
                {
                    "name": proposal["name"],
                    "cron": proposal["cron"],
                    "timezone": proposal["timezone"],
                    "target_type": proposal["target_type"],
                    "target": proposal["target"],
                    "enabled": True,
                    "retry_limit": 0,
                    "retry_delay_seconds": 60,
                    "misfire_policy": "skip",
                },
            )
            applied_job_id = int(job["id"])
        elif operation == "edit":
            update_job(
                conn,
                int(proposal["job_id"]),
                {
                    "name": proposal["name"],
                    "cron": proposal["cron"],
                    "timezone": proposal["timezone"],
                    "target_type": proposal["target_type"],
                    "target": proposal["target"],
                },
            )
            applied_job_id = int(proposal["job_id"])
        elif operation == "pause":
            set_enabled(conn, int(proposal["job_id"]), False)
            applied_job_id = int(proposal["job_id"])
        elif operation == "remove":
            delete_job(conn, int(proposal["job_id"]))
            applied_job_id = int(proposal["job_id"])
    except ScheduleError as exc:
        raise AutoCronError(str(exc)) from exc

    stamp = db.now()
    conn.execute(
        "UPDATE cron_proposals SET status=?, updated_at=?, resolved_at=?, applied_job_id=?, "
        "windows_registered=0 WHERE id=?",
        ("approved", stamp, stamp, applied_job_id, proposal_id),
    )
    conn.commit()
    log_action(
        conn,
        "auto_cron.approve",
        str(proposal_id),
        "approved",
        detail=f"in-app only; windows_registered=0; job={applied_job_id}",
        confirmed=True,
    )
    updated = get_proposal(conn, proposal_id)
    assert updated is not None
    return {
        "ok": True,
        "status": "approved",
        "proposal": updated,
        "applied_job_id": applied_job_id,
        "windows_registered": False,
        "windows_apply_allowed": False,
        "detail": "In-app job change stored. Windows Register-ScheduledTask was not run.",
        "dry_run": dry_run_register(updated),
    }


def reject_proposal(conn, proposal_id: int) -> dict:
    """Explicit reject. No job mutation. No Windows task."""
    proposal = get_proposal(conn, proposal_id)
    if proposal is None:
        raise AutoCronError("No proposal with that id.")
    _require_pending(proposal)
    stamp = db.now()
    conn.execute(
        "UPDATE cron_proposals SET status=?, updated_at=?, resolved_at=?, windows_registered=0 WHERE id=?",
        ("rejected", stamp, stamp, proposal_id),
    )
    conn.commit()
    log_action(conn, "auto_cron.reject", str(proposal_id), "rejected", confirmed=False)
    updated = get_proposal(conn, proposal_id)
    assert updated is not None
    return {
        "ok": True,
        "status": "rejected",
        "proposal": updated,
        "windows_registered": False,
        "windows_apply_allowed": False,
        "detail": "Proposal rejected. No Windows task was created or changed.",
        "dry_run": dry_run_register(updated),
    }


def apply_windows(conn, proposal_id: int) -> dict:
    """Hard refuse in this slice — separate Windows apply approve is required later."""
    proposal = get_proposal(conn, proposal_id)
    if proposal is None:
        raise AutoCronError("No proposal with that id.")
    log_action(
        conn,
        "auto_cron.windows_apply",
        str(proposal_id),
        "refused",
        detail="no separate Windows apply approve",
        confirmed=False,
    )
    return {
        "ok": False,
        "status": "refused",
        "proposal_id": proposal_id,
        "proposal_status": proposal["status"],
        "windows_registered": False,
        "windows_apply_allowed": False,
        "detail": (
            "Refused. Real Register-ScheduledTask needs a separate Windows apply approve. "
            "Use dry-run to review the command. Silence is not approval."
        ),
        "dry_run": dry_run_register(proposal),
        "refused_callables": list(_REGISTER_CALLABLES),
    }


def schema_card() -> dict:
    return {
        "fields": [
            "owner",
            "purpose",
            "schedule (cron + timezone)",
            "stop_condition",
            "logs_path",
            "disable_on_reject / rollback_plan",
        ],
        "operations": list(OPERATIONS),
        "statuses": list(STATUSES),
        "silence_is_not_approval": True,
        "windows_apply_allowed": False,
        "default_task_path": DEFAULT_TASK_PATH,
        "default_logs_root": DEFAULT_LOGS_ROOT,
    }
