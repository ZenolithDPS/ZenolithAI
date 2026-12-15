"""Cron jobs stored in SQLite. Nothing here is hard-coded into the clock."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from croniter import croniter

from . import db
from .audit import log_action
from .pattern_decision import decide

GRACE_SECONDS = 90
INTERNAL_TARGETS = ("disk_snapshot", "open_ui", "reminder_digest")
MISFIRE_POLICIES = ("skip", "run_once")


class ScheduleError(ValueError):
    pass


@dataclass(frozen=True)
class Outcome:
    ok: bool
    status: str
    log: str


def parse_iso(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def as_iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def validate_cron(expression: str) -> str:
    compact = " ".join((expression or "").split())
    if not compact or not croniter.is_valid(compact):
        raise ScheduleError("Cron expression must have 5 fields: minute hour day month weekday.")
    return compact


def validate_timezone(name: str) -> str:
    try:
        ZoneInfo(name)
    except ZoneInfoNotFoundError as exc:
        raise ScheduleError(f"Unknown timezone: {name}") from exc
    return name


def next_fire(expression: str, tz_name: str, after: datetime) -> datetime:
    zone = ZoneInfo(validate_timezone(tz_name))
    local_after = after.astimezone(zone)
    upcoming = croniter(validate_cron(expression), local_after).get_next(datetime)
    if upcoming.tzinfo is None:
        upcoming = upcoming.replace(tzinfo=zone)
    return upcoming.astimezone(timezone.utc)


def _job(row) -> dict:
    item = dict(row)
    item["enabled"] = bool(item["enabled"])
    item["preapproved"] = bool(item["preapproved"])
    return item


def get_job(conn, job_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return _job(row) if row else None


def list_jobs(conn) -> list[dict]:
    return [_job(row) for row in conn.execute("SELECT * FROM jobs ORDER BY id").fetchall()]


def list_runs(conn, job_id: int, limit: int = 30) -> list[dict]:
    rows = [
        dict(row)
        for row in conn.execute(
            "SELECT id, job_id, started_at, finished_at, status, attempt, missed, log, error "
            "FROM job_runs WHERE job_id = ? ORDER BY id DESC LIMIT ?",
            (job_id, limit),
        ).fetchall()
    ]
    for row in rows:
        row["missed"] = bool(row["missed"])
    return rows


def _check_target(conn, target_type: str, target: str) -> None:
    if target_type == "internal":
        if target not in INTERNAL_TARGETS:
            raise ScheduleError("Internal jobs can only snapshot disk, open the UI, or digest reminders.")
        return
    if target_type != "allowlist":
        raise ScheduleError("Target type must be internal or allowlist.")
    if not str(target).isdigit():
        raise ScheduleError("Allowlist target must be an id.")
    row = conn.execute(
        "SELECT id, enabled FROM launch_allowlist WHERE id = ?",
        (int(target),),
    ).fetchone()
    if row is None or not row["enabled"]:
        raise ScheduleError("That allowlist entry is not available.")


def _validate_fields(conn, fields: dict) -> dict:
    name = " ".join(str(fields["name"]).split())
    if len(name) < 3:
        raise ScheduleError("Give the job a name.")
    decision = decide(name)
    if decision.verdict == "destructive":
        raise ScheduleError("Pattern decision refused this job name.")
    cron = validate_cron(str(fields["cron"]))
    tz_name = validate_timezone(str(fields["timezone"]))
    target_type = str(fields["target_type"])
    target = str(fields["target"]).strip()
    _check_target(conn, target_type, target)
    retry_limit = int(fields["retry_limit"])
    retry_delay = int(fields["retry_delay_seconds"])
    if retry_limit < 0 or retry_limit > 10:
        raise ScheduleError("Retry limit must be from 0 to 10.")
    if retry_delay < 1 or retry_delay > 86400:
        raise ScheduleError("Retry delay must be between 1 second and 1 day.")
    misfire = str(fields["misfire_policy"])
    if misfire not in MISFIRE_POLICIES:
        raise ScheduleError("Misfire policy must be skip or run_once.")
    return {
        "name": name,
        "cron": cron,
        "timezone": tz_name,
        "target_type": target_type,
        "target": target,
        "enabled": 1 if fields.get("enabled", True) else 0,
        "retry_limit": retry_limit,
        "retry_delay_seconds": retry_delay,
        "misfire_policy": misfire,
        "preapproved": 1 if fields.get("preapproved") else 0,
    }


def _note_schedule_change(note: str) -> None:
    try:
        from .vault import VaultDenied, note_schedule

        note_schedule(note)
    except (OSError, VaultDenied):
        return


def create_job(conn, fields: dict, *, now: datetime | None = None) -> dict:
    moment = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    clean = _validate_fields(conn, fields)
    clean["preapproved"] = 0
    stamp = db.now()
    upcoming = as_iso(next_fire(clean["cron"], clean["timezone"], moment))
    cur = conn.execute(
        "INSERT INTO jobs (name, cron, timezone, target_type, target, enabled, retry_limit, "
        "retry_delay_seconds, retry_attempt, next_retry_at, misfire_policy, preapproved, "
        "next_run_at, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,0,NULL,?,?,?,?,?)",
        (
            clean["name"],
            clean["cron"],
            clean["timezone"],
            clean["target_type"],
            clean["target"],
            clean["enabled"],
            clean["retry_limit"],
            clean["retry_delay_seconds"],
            clean["misfire_policy"],
            clean["preapproved"],
            upcoming,
            stamp,
            stamp,
        ),
    )
    conn.commit()
    job_id = int(cur.lastrowid)
    log_action(conn, "job.create", str(job_id), "stored", detail=clean["name"])
    _note_schedule_change(f"created {job_id} {clean['name']} {clean['cron']} {clean['timezone']}")
    if clean["target_type"] == "allowlist":
        queue_schedule_approval(conn, job_id)
    return get_job(conn, job_id)


def update_job(conn, job_id: int, fields: dict, *, now: datetime | None = None) -> dict:
    current = get_job(conn, job_id)
    if current is None:
        raise ScheduleError("No job with that id.")
    merged = {
        "name": fields.get("name", current["name"]),
        "cron": fields.get("cron", current["cron"]),
        "timezone": fields.get("timezone", current["timezone"]),
        "target_type": fields.get("target_type", current["target_type"]),
        "target": fields.get("target", current["target"]),
        "enabled": fields.get("enabled", current["enabled"]),
        "retry_limit": fields.get("retry_limit", current["retry_limit"]),
        "retry_delay_seconds": fields.get("retry_delay_seconds", current["retry_delay_seconds"]),
        "misfire_policy": fields.get("misfire_policy", current["misfire_policy"]),
        "preapproved": False if not current["preapproved"] else bool(fields.get("preapproved", True)),
    }
    moment = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    clean = _validate_fields(conn, merged)
    target_changed = (
        clean["target_type"] != current["target_type"]
        or clean["target"] != str(current["target"]).strip()
    )
    if target_changed:
        clean["preapproved"] = 0
    schedule_changed = clean["cron"] != current["cron"] or clean["timezone"] != current["timezone"]
    upcoming = (
        as_iso(next_fire(clean["cron"], clean["timezone"], moment))
        if schedule_changed
        else current["next_run_at"]
    )
    conn.execute(
        "UPDATE jobs SET name=?, cron=?, timezone=?, target_type=?, target=?, enabled=?, "
        "retry_limit=?, retry_delay_seconds=?, misfire_policy=?, preapproved=?, next_run_at=?, "
        "updated_at=? WHERE id=?",
        (
            clean["name"],
            clean["cron"],
            clean["timezone"],
            clean["target_type"],
            clean["target"],
            clean["enabled"],
            clean["retry_limit"],
            clean["retry_delay_seconds"],
            clean["misfire_policy"],
            clean["preapproved"],
            upcoming,
            db.now(),
            job_id,
        ),
    )
    conn.commit()
    log_action(conn, "job.update", str(job_id), "stored", detail=clean["name"])
    _note_schedule_change(f"updated {job_id} {clean['name']} {clean['cron']} {clean['timezone']}")
    if target_changed and clean["target_type"] == "allowlist":
        queue_schedule_approval(conn, job_id)
    return get_job(conn, job_id)


def _allowlist_row(conn, job: dict) -> dict | None:
    if str(job.get("target_type")) != "allowlist":
        return None
    target = str(job.get("target", "")).strip()
    if not target.isdigit():
        return None
    row = conn.execute(
        "SELECT id, name, kind, spec FROM launch_allowlist WHERE id = ?",
        (int(target),),
    ).fetchone()
    return dict(row) if row else None


def _schedule_detail(conn, job: dict) -> str:
    payload = {
        "job_id": int(job["id"]),
        "name": job["name"],
        "target": job["target"],
        "target_type": job["target_type"],
    }
    row = _allowlist_row(conn, job)
    if row is not None:
        payload["allowlist_name"] = row["name"]
        payload["allowlist_kind"] = row["kind"]
        payload["allowlist_spec"] = row["spec"]
    return json.dumps(payload)


def _detail_matches_job(conn, detail: str, job: dict) -> bool:
    try:
        payload = json.loads(detail or "{}")
    except json.JSONDecodeError:
        return False
    if not isinstance(payload, dict):
        return False
    if str(payload.get("target", "")) != str(job["target"]):
        return False
    recorded_type = payload.get("target_type")
    if recorded_type is not None and str(recorded_type) != str(job["target_type"]):
        return False
    if str(job.get("target_type")) != "allowlist":
        return True
    row = _allowlist_row(conn, job)
    if row is None:
        return False
    return (
        payload.get("allowlist_name") == row["name"]
        and payload.get("allowlist_kind") == row["kind"]
        and payload.get("allowlist_spec") == row["spec"]
    )


def _approved_schedule(conn, job_id: int) -> bool:
    job = get_job(conn, job_id)
    if job is None:
        return False
    rows = conn.execute(
        "SELECT detail FROM confirmations WHERE status = 'approved' AND action = 'schedule.preapprove' AND target = ?",
        (str(job_id),),
    ).fetchall()
    return any(_detail_matches_job(conn, row["detail"], job) for row in rows)


def _schedule_may_launch(conn, job: dict) -> bool:
    return bool(job.get("preapproved")) and _approved_schedule(conn, int(job["id"]))


def queue_schedule_approval(conn, job_id: int) -> dict:
    """Ask the tray to allow launches for this schedule. The job stays unapproved until then."""
    job = get_job(conn, job_id)
    if job is None:
        raise ScheduleError("No job with that id.")
    if job["preapproved"]:
        return {"id": job_id, "status": "already-approved"}
    detail = _schedule_detail(conn, job)
    existing = conn.execute(
        "SELECT id, detail FROM confirmations WHERE status = 'pending' AND action = 'schedule.preapprove' AND target = ?",
        (str(job_id),),
    ).fetchone()
    if existing is not None:
        if existing["detail"] != detail:
            conn.execute(
                "UPDATE confirmations SET detail = ? WHERE id = ?",
                (detail, int(existing["id"])),
            )
            conn.commit()
        return {
            "id": job_id,
            "status": "needs_confirmation",
            "confirmation_id": int(existing["id"]),
            "detail": "Waiting for confirmation in the tray companion.",
        }
    cur = conn.execute(
        "INSERT INTO confirmations (created_at, action, target, detail, status) VALUES (?,?,?,?,?)",
        (db.now(), "schedule.preapprove", str(job_id), detail, "pending"),
    )
    conn.commit()
    confirmation_id = int(cur.lastrowid)
    log_action(conn, "schedule.preapprove", str(job_id), "needs_confirmation", detail=job["name"])
    return {
        "id": job_id,
        "status": "needs_confirmation",
        "confirmation_id": confirmation_id,
        "detail": "Waiting for confirmation in the tray companion.",
    }


def drop_allowlist_schedule_approvals(conn, allowlist_id: int) -> list[int]:
    """Clear launch approval for schedules that point at this allowlist entry and ask again."""
    target = str(int(allowlist_id))
    rows = conn.execute(
        "SELECT id, preapproved FROM jobs WHERE target_type = 'allowlist' AND target = ?",
        (target,),
    ).fetchall()
    cleared: list[int] = []
    for row in rows:
        if row["preapproved"]:
            job_id = int(row["id"])
            conn.execute(
                "UPDATE jobs SET preapproved = 0, updated_at = ? WHERE id = ?",
                (db.now(), job_id),
            )
            cleared.append(job_id)
    if cleared:
        conn.commit()
        for job_id in cleared:
            _note_schedule_change(f"allowlist {target} changed job {job_id}")
    for row in rows:
        queue_schedule_approval(conn, int(row["id"]))
    return cleared


def grant_schedule_approval(conn, job_id: int) -> dict:
    job = get_job(conn, job_id)
    if job is None:
        raise ScheduleError("No job with that id.")
    if not _approved_schedule(conn, job_id):
        raise ScheduleError("This schedule needs an approved confirmation.")
    conn.execute("UPDATE jobs SET preapproved=1, updated_at=? WHERE id=?", (db.now(), job_id))
    conn.commit()
    _note_schedule_change(f"preapproved {job_id} {job['name']}")
    return get_job(conn, job_id)


def set_enabled(conn, job_id: int, enabled: bool) -> dict:
    if get_job(conn, job_id) is None:
        raise ScheduleError("No job with that id.")
    conn.execute("UPDATE jobs SET enabled=?, updated_at=? WHERE id=?", (1 if enabled else 0, db.now(), job_id))
    conn.commit()
    log_action(conn, "job.enable" if enabled else "job.disable", str(job_id), "stored")
    return get_job(conn, job_id)


def delete_job(conn, job_id: int) -> None:
    if get_job(conn, job_id) is None:
        raise ScheduleError("No job with that id.")
    conn.execute("DELETE FROM job_runs WHERE job_id = ?", (job_id,))
    conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
    conn.commit()
    log_action(conn, "job.delete", str(job_id), "deleted")


def _set_schedule(conn, job_id: int, next_run: datetime, *, clear_retry: bool) -> None:
    if clear_retry:
        conn.execute(
            "UPDATE jobs SET next_run_at=?, retry_attempt=0, next_retry_at=NULL, updated_at=? WHERE id=?",
            (as_iso(next_run), db.now(), job_id),
        )
    else:
        conn.execute(
            "UPDATE jobs SET next_run_at=?, updated_at=? WHERE id=?",
            (as_iso(next_run), db.now(), job_id),
        )
    conn.commit()


def _record(conn, job: dict, moment: datetime, *, status: str, attempt: int, missed: bool, log: str, error: str) -> dict:
    cur = conn.execute(
        "INSERT INTO job_runs (job_id, started_at, finished_at, status, attempt, missed, log, error) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (job["id"], as_iso(moment), as_iso(moment), status, attempt, 1 if missed else 0, log[:4000], error[:1000]),
    )
    conn.commit()
    log_action(conn, "job.run", str(job["id"]), status, detail=log[:500])
    return {"job_id": job["id"], "run_id": int(cur.lastrowid), "status": status, "missed": missed}


def _fail_retry(conn, job: dict, moment: datetime) -> None:
    failures = int(job["retry_attempt"]) + 1
    if failures <= int(job["retry_limit"]):
        retry_at = moment + timedelta(seconds=int(job["retry_delay_seconds"]))
        conn.execute(
            "UPDATE jobs SET retry_attempt=?, next_retry_at=?, updated_at=? WHERE id=?",
            (failures, as_iso(retry_at), db.now(), job["id"]),
        )
    else:
        conn.execute(
            "UPDATE jobs SET retry_attempt=0, next_retry_at=NULL, updated_at=? WHERE id=?",
            (db.now(), job["id"]),
        )
    conn.commit()


def tick(conn, now: datetime | None = None, execute=None) -> list[dict]:
    from .runtime import snapshot

    if snapshot(conn)["mode"] == "game-focus":
        return []
    moment = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    runner = execute or default_execute
    events = []
    for job in list_jobs(conn):
        if not job["enabled"]:
            continue
        if job["next_retry_at"] and parse_iso(job["next_retry_at"]) <= moment:
            events.append(_run(conn, job, moment, runner, attempt=int(job["retry_attempt"]) + 1, missed=False, advance=False))
            continue
        if not job["next_run_at"]:
            _set_schedule(conn, job["id"], next_fire(job["cron"], job["timezone"], moment), clear_retry=False)
            continue
        scheduled = parse_iso(job["next_run_at"])
        if scheduled > moment:
            continue
        late = (moment - scheduled).total_seconds()
        if late > GRACE_SECONDS:
            if job["misfire_policy"] == "run_once":
                events.append(_run(conn, job, moment, runner, attempt=1, missed=True, advance=True))
            else:
                events.append(
                    _record(
                        conn,
                        job,
                        moment,
                        status="missed",
                        attempt=0,
                        missed=True,
                        log="Missed while Zenolith was not running. Skipped.",
                        error="",
                    )
                )
                _set_schedule(conn, job["id"], next_fire(job["cron"], job["timezone"], moment), clear_retry=True)
            continue
        events.append(_run(conn, job, moment, runner, attempt=1, missed=False, advance=True))
    return events


def _run(conn, job: dict, moment: datetime, runner, *, attempt: int, missed: bool, advance: bool) -> dict:
    try:
        outcome = runner(conn, job)
    except Exception as exc:
        outcome = Outcome(False, "failed", str(exc))
    recorded = _record(
        conn,
        job,
        moment,
        status=outcome.status,
        attempt=attempt,
        missed=missed,
        log=outcome.log,
        error="" if outcome.ok or outcome.status == "needs_confirmation" else outcome.log,
    )
    if outcome.status == "failed":
        _fail_retry(conn, job, moment)
    else:
        conn.execute(
            "UPDATE jobs SET retry_attempt=0, next_retry_at=NULL, updated_at=? WHERE id=?",
            (db.now(), job["id"]),
        )
        conn.commit()
    if advance:
        _set_schedule(conn, job["id"], next_fire(job["cron"], job["timezone"], moment), clear_retry=False)
    return recorded


def hold_enabled_jobs(conn) -> list[int]:
    rows = conn.execute("SELECT id FROM jobs WHERE enabled = 1").fetchall()
    ids = [int(row["id"]) for row in rows]
    if not ids:
        return []
    marks = ",".join("?" for _ in ids)
    conn.execute(f"UPDATE jobs SET enabled = 0, updated_at = ? WHERE id IN ({marks})", (db.now(), *ids))
    conn.commit()
    log_action(conn, "jobs.hold", str(len(ids)), "paused")
    return ids


def restore_jobs(conn, ids: list[int]) -> int:
    restored = 0
    for job_id in ids:
        job = get_job(conn, job_id)
        if job is None:
            continue
        conn.execute("UPDATE jobs SET enabled = 1, updated_at = ? WHERE id = ?", (db.now(), job_id))
        restored += 1
    conn.commit()
    if restored:
        log_action(conn, "jobs.restore", str(restored), "resumed")
    return restored


def run_job(conn, job_id: int, *, now: datetime | None = None, execute=None) -> dict:
    job = get_job(conn, job_id)
    if job is None:
        raise ScheduleError("No job with that id.")
    moment = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    return _run(conn, job, moment, execute or default_execute, attempt=1, missed=False, advance=False)


def _quiet_desktop(conn) -> str:
    from .runtime import desktop_hold

    return desktop_hold(conn)


def default_execute(conn, job: dict) -> Outcome:
    from .launcher import launch_target

    if job["target_type"] == "internal":
        if job["target"] == "disk_snapshot":
            drive = __import__("os").environ.get("SystemDrive", "C:") + "\\"
            usage = shutil.disk_usage(drive)
            return Outcome(True, "success", f"{drive} free {usage.free} of {usage.total}")
        if job["target"] == "reminder_digest":
            titles = [row["title"] for row in db.list_reminders(conn)]
            body = ", ".join(titles) if titles else "none"
            return Outcome(True, "success", f"Open reminders: {body}")
        if job["target"] == "open_ui":
            held = _quiet_desktop(conn)
            if held:
                return Outcome(True, "skipped", held)
            if not job.get("preapproved"):
                return Outcome(True, "skipped", "This schedule is waiting for Dæo's approval.")
            launch_target(conn, "open_ui", source="scheduler", confirmed=True)
            return Outcome(True, "success", "Opened the Zenolith UI.")
        return Outcome(False, "failed", "Unknown internal target.")
    if job["target_type"] == "allowlist":
        held = _quiet_desktop(conn)
        if held:
            return Outcome(True, "skipped", held)
        if not _schedule_may_launch(conn, job):
            if job.get("preapproved"):
                conn.execute(
                    "UPDATE jobs SET preapproved=0, updated_at=? WHERE id=?",
                    (db.now(), int(job["id"])),
                )
                conn.commit()
            queue_schedule_approval(conn, int(job["id"]))
            return Outcome(False, "needs_confirmation", "Waiting for confirmation before launch.")
        result = launch_target(conn, int(job["target"]), source="scheduler", confirmed=False)
        if result["status"] == "needs_confirmation":
            return Outcome(False, "needs_confirmation", "Waiting for confirmation before launch.")
        if result["status"] in {"ran", "queued"}:
            return Outcome(True, "success", result.get("detail", "Launched."))
        return Outcome(False, "failed", result.get("detail", "Launch failed."))
    return Outcome(False, "failed", "Unknown target type.")
