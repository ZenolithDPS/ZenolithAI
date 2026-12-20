"""SQLite storage. Memory rows exist only after pattern decision allows learning."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
DEFAULT_DB = DATA_DIR / "zenolith.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    verdict TEXT NOT NULL,
    action TEXT NOT NULL,
    learn INTEGER NOT NULL,
    reasons TEXT NOT NULL,
    patterns TEXT NOT NULL,
    excerpt TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    category TEXT NOT NULL,
    content TEXT NOT NULL,
    source TEXT NOT NULL,
    decision_id INTEGER,
    content_hash TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    decision_id INTEGER
);
CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    title TEXT NOT NULL,
    due_text TEXT,
    done INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS plan_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    plan_date TEXT NOT NULL,
    title TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS study_cards (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    topic TEXT NOT NULL,
    notes TEXT NOT NULL,
    interval_days INTEGER NOT NULL DEFAULT 1,
    next_review TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS music_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    project TEXT NOT NULL,
    bpm TEXT,
    musical_key TEXT,
    notes TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS health_routines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    name TEXT NOT NULL,
    detail TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    cron TEXT NOT NULL,
    timezone TEXT NOT NULL,
    target_type TEXT NOT NULL,
    target TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    retry_limit INTEGER NOT NULL DEFAULT 0,
    retry_delay_seconds INTEGER NOT NULL DEFAULT 60,
    retry_attempt INTEGER NOT NULL DEFAULT 0,
    next_retry_at TEXT,
    misfire_policy TEXT NOT NULL DEFAULT 'skip',
    preapproved INTEGER NOT NULL DEFAULT 0,
    next_run_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS job_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,
    attempt INTEGER NOT NULL,
    missed INTEGER NOT NULL DEFAULT 0,
    log TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS action_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    action TEXT NOT NULL,
    target TEXT NOT NULL,
    confirmed INTEGER NOT NULL DEFAULT 0,
    result TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS confirmations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    action TEXT NOT NULL,
    target TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    resolved_at TEXT
);
CREATE TABLE IF NOT EXISTS launch_allowlist (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    spec TEXT NOT NULL,
    sensitive INTEGER NOT NULL DEFAULT 1,
    elevated INTEGER NOT NULL DEFAULT 0,
    enabled INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS desktop_commands (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    kind TEXT NOT NULL,
    payload TEXT NOT NULL,
    status TEXT NOT NULL,
    result TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS service_status (
    name TEXT PRIMARY KEY,
    pid INTEGER,
    state TEXT NOT NULL,
    restarts INTEGER NOT NULL DEFAULT 0,
    last_seen TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS service_commands (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    command TEXT NOT NULL,
    target TEXT NOT NULL,
    status TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cron_proposals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    status TEXT NOT NULL,
    operation TEXT NOT NULL,
    owner TEXT NOT NULL,
    purpose TEXT NOT NULL,
    name TEXT NOT NULL,
    cron TEXT NOT NULL,
    timezone TEXT NOT NULL,
    stop_condition TEXT NOT NULL,
    logs_path TEXT NOT NULL,
    rollback_plan TEXT NOT NULL,
    disable_on_reject INTEGER NOT NULL DEFAULT 1,
    job_id INTEGER,
    target_type TEXT NOT NULL DEFAULT 'internal',
    target TEXT NOT NULL DEFAULT 'disk_snapshot',
    windows_task_name TEXT NOT NULL DEFAULT '',
    windows_registered INTEGER NOT NULL DEFAULT 0,
    applied_job_id INTEGER,
    detail TEXT NOT NULL DEFAULT '',
    resolved_at TEXT
);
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
CREATE TABLE IF NOT EXISTS optimization_proposals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    status TEXT NOT NULL,
    owner TEXT NOT NULL,
    purpose TEXT NOT NULL,
    project_root TEXT NOT NULL,
    would_free_bytes INTEGER NOT NULL DEFAULT 0,
    quarantine_bytes INTEGER NOT NULL DEFAULT 0,
    report_json TEXT NOT NULL,
    quarantine_path TEXT NOT NULL DEFAULT '',
    resolved_at TEXT
);
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'info',
    severity TEXT NOT NULL DEFAULT 'low',
    read INTEGER NOT NULL DEFAULT 0,
    dismissed INTEGER NOT NULL DEFAULT 0,
    dedup_key TEXT,
    source TEXT NOT NULL DEFAULT 'system',
    data_json TEXT NOT NULL DEFAULT '{}'
);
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

SCHEMA_VERSION = 1


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def today() -> str:
    return date.today().isoformat()


def json_dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


def json_loads(text: str) -> object:
    return json.loads(text)


def default_db_path() -> Path:
    raw = os.environ.get("ZENOLITH_DB", "").strip()
    if raw:
        return Path(raw)
    from .home import zenolith_home

    return zenolith_home() / "data" / "zenolith.db"


def connect(path: Path | None = None) -> sqlite3.Connection:
    db = path or default_db_path()
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db))
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute("PRAGMA integrity_check").fetchone()
    except sqlite3.DatabaseError as exc:
        conn.close()
        raise sqlite3.DatabaseError("Zenolith database failed its integrity check.") from exc
    if row is None or str(row[0]) != "ok":
        conn.close()
        raise sqlite3.DatabaseError("Zenolith database failed its integrity check.")
    conn.executescript(SCHEMA)
    conn.execute(
        "INSERT INTO launch_allowlist (name, kind, spec, sensitive, enabled) "
        "SELECT 'Open Zenolith', 'internal', 'open_ui', 0, 1 "
        "WHERE NOT EXISTS (SELECT 1 FROM launch_allowlist WHERE kind = 'internal' AND spec = 'open_ui')"
    )
    conn.commit()
    migrate(conn)
    return conn


def applied_version(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT MAX(version) AS version FROM schema_migrations").fetchone()
    if row is None or row["version"] is None:
        return 0
    return int(row["version"])


def migrate(conn: sqlite3.Connection) -> int:
    if applied_version(conn) < SCHEMA_VERSION:
        conn.execute(
            "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
            (SCHEMA_VERSION, now()),
        )
        conn.commit()
    return applied_version(conn)


def _rows(conn: sqlite3.Connection, sql: str, args: tuple = ()) -> list[dict]:
    return [dict(row) for row in conn.execute(sql, args).fetchall()]


def log_decision(conn: sqlite3.Connection, decision) -> int:
    import json

    cur = conn.execute(
        "INSERT INTO decisions (created_at, verdict, action, learn, reasons, patterns, excerpt) "
        "VALUES (?,?,?,?,?,?,?)",
        (
            now(),
            decision.verdict,
            decision.action,
            1 if decision.learn else 0,
            json.dumps(list(decision.reasons)),
            json.dumps(list(decision.patterns)),
            decision.redacted,
        ),
    )
    conn.commit()
    return int(cur.lastrowid)


def add_message(conn: sqlite3.Connection, role: str, content: str, decision_id: int | None) -> None:
    conn.execute(
        "INSERT INTO messages (created_at, role, content, decision_id) VALUES (?,?,?,?)",
        (now(), role, content, decision_id),
    )
    conn.commit()
    try:
        from .vault import VaultDenied, append_conversation

        append_conversation(role, content)
    except (OSError, sqlite3.DatabaseError, VaultDenied):
        return


def recent_messages(conn: sqlite3.Connection, limit: int = 40) -> list[dict]:
    return _rows(
        conn,
        "SELECT id, created_at, role, content, decision_id FROM messages ORDER BY id DESC LIMIT ?",
        (limit,),
    )


def search_messages(conn: sqlite3.Connection, query: str, limit: int = 4) -> list[dict]:
    """Read-only keyword search over stored chat turns. Never writes."""
    term = (query or "").strip()
    if not term:
        return []
    return _rows(
        conn,
        "SELECT id, created_at, role, content, decision_id FROM messages "
        "WHERE content LIKE ? ORDER BY id DESC LIMIT ?",
        (f"%{term}%", max(1, min(int(limit), 8))),
    )


def clear_messages(conn: sqlite3.Connection) -> int:
    """Delete chat transcript rows only. Leaves memories, identity, and other tables alone."""
    before = int(conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0])
    conn.execute("DELETE FROM messages")
    try:
        conn.execute("DELETE FROM sqlite_sequence WHERE name = ?", ("messages",))
    except sqlite3.Error:
        pass
    conn.commit()
    return before


def store_memory(
    conn: sqlite3.Connection,
    content: str,
    *,
    category: str,
    source: str,
    decision_id: int | None,
) -> dict:
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
    existing = conn.execute("SELECT id FROM memories WHERE content_hash = ?", (digest,)).fetchone()
    if existing:
        return {"stored": False, "id": int(existing["id"]), "duplicate": True}
    cur = conn.execute(
        "INSERT INTO memories (created_at, category, content, source, decision_id, content_hash) "
        "VALUES (?,?,?,?,?,?)",
        (now(), category, content, source, decision_id, digest),
    )
    conn.commit()
    return {"stored": True, "id": int(cur.lastrowid), "duplicate": False}


def search_memories(conn: sqlite3.Connection, query: str, limit: int = 8) -> list[dict]:
    like = f"%{query.strip()}%"
    if not query.strip():
        return _rows(
            conn,
            "SELECT id, created_at, category, content, source FROM memories ORDER BY id DESC LIMIT ?",
            (limit,),
        )
    return _rows(
        conn,
        "SELECT id, created_at, category, content, source FROM memories "
        "WHERE content LIKE ? OR category LIKE ? ORDER BY id DESC LIMIT ?",
        (like, like, limit),
    )


def list_memories(conn: sqlite3.Connection, limit: int = 40) -> list[dict]:
    return search_memories(conn, "", limit)


def list_decisions(conn: sqlite3.Connection, limit: int = 20) -> list[dict]:
    import json

    rows = _rows(
        conn,
        "SELECT id, created_at, verdict, action, learn, reasons, patterns, excerpt "
        "FROM decisions ORDER BY id DESC LIMIT ?",
        (limit,),
    )
    for row in rows:
        row["learn"] = bool(row["learn"])
        row["reasons"] = json.loads(row["reasons"])
        row["patterns"] = json.loads(row["patterns"])
    return rows


def add_reminder(conn: sqlite3.Connection, title: str, due_text: str = "") -> dict:
    cur = conn.execute(
        "INSERT INTO reminders (created_at, title, due_text, done) VALUES (?,?,?,0)",
        (now(), title.strip(), due_text.strip()),
    )
    conn.commit()
    return {"id": int(cur.lastrowid), "title": title.strip(), "due_text": due_text.strip(), "done": False}


def list_reminders(conn: sqlite3.Connection, include_done: bool = False) -> list[dict]:
    if include_done:
        rows = _rows(conn, "SELECT id, created_at, title, due_text, done FROM reminders ORDER BY id DESC")
    else:
        rows = _rows(
            conn,
            "SELECT id, created_at, title, due_text, done FROM reminders WHERE done = 0 ORDER BY id DESC",
        )
    for row in rows:
        row["done"] = bool(row["done"])
    return rows


def complete_reminder(conn: sqlite3.Connection, reminder_id: int) -> bool:
    cur = conn.execute("UPDATE reminders SET done = 1 WHERE id = ?", (reminder_id,))
    conn.commit()
    return cur.rowcount > 0


def add_plan_item(conn: sqlite3.Connection, title: str, plan_date: str | None = None) -> dict:
    day = plan_date or today()
    cur = conn.execute(
        "INSERT INTO plan_items (created_at, plan_date, title, done) VALUES (?,?,?,0)",
        (now(), day, title.strip()),
    )
    conn.commit()
    return {"id": int(cur.lastrowid), "plan_date": day, "title": title.strip(), "done": False}


def list_plan(conn: sqlite3.Connection, plan_date: str | None = None) -> list[dict]:
    day = plan_date or today()
    rows = _rows(
        conn,
        "SELECT id, created_at, plan_date, title, done FROM plan_items WHERE plan_date = ? ORDER BY id",
        (day,),
    )
    for row in rows:
        row["done"] = bool(row["done"])
    return rows


def complete_plan_item(conn: sqlite3.Connection, item_id: int) -> bool:
    cur = conn.execute("UPDATE plan_items SET done = 1 WHERE id = ?", (item_id,))
    conn.commit()
    return cur.rowcount > 0


def add_study_card(conn: sqlite3.Connection, topic: str, notes: str) -> dict:
    review = today()
    cur = conn.execute(
        "INSERT INTO study_cards (created_at, topic, notes, interval_days, next_review) VALUES (?,?,?,?,?)",
        (now(), topic.strip(), notes.strip(), 1, review),
    )
    conn.commit()
    return {
        "id": int(cur.lastrowid),
        "topic": topic.strip(),
        "notes": notes.strip(),
        "interval_days": 1,
        "next_review": review,
    }


def list_study_cards(conn: sqlite3.Connection) -> list[dict]:
    return _rows(
        conn,
        "SELECT id, created_at, topic, notes, interval_days, next_review FROM study_cards ORDER BY next_review, id",
    )


def review_study_card(conn: sqlite3.Connection, card_id: int, grade: str) -> dict | None:
    row = conn.execute("SELECT interval_days FROM study_cards WHERE id = ?", (card_id,)).fetchone()
    if row is None:
        return None
    interval = int(row["interval_days"])
    if grade == "again":
        interval = 1
    elif grade == "easy":
        interval = max(1, interval * 3)
    else:
        interval = max(1, interval * 2)
    nxt = (date.today() + timedelta(days=interval)).isoformat()
    conn.execute(
        "UPDATE study_cards SET interval_days = ?, next_review = ? WHERE id = ?",
        (interval, nxt, card_id),
    )
    conn.commit()
    updated = conn.execute(
        "SELECT id, topic, notes, interval_days, next_review FROM study_cards WHERE id = ?",
        (card_id,),
    ).fetchone()
    return dict(updated) if updated else None


def add_music_note(
    conn: sqlite3.Connection,
    project: str,
    notes: str,
    bpm: str = "",
    musical_key: str = "",
) -> dict:
    cur = conn.execute(
        "INSERT INTO music_notes (created_at, project, bpm, musical_key, notes) VALUES (?,?,?,?,?)",
        (now(), project.strip(), bpm.strip(), musical_key.strip(), notes.strip()),
    )
    conn.commit()
    return {
        "id": int(cur.lastrowid),
        "project": project.strip(),
        "bpm": bpm.strip(),
        "musical_key": musical_key.strip(),
        "notes": notes.strip(),
    }


def list_music_notes(conn: sqlite3.Connection) -> list[dict]:
    return _rows(
        conn,
        "SELECT id, created_at, project, bpm, musical_key, notes FROM music_notes ORDER BY id DESC",
    )


def add_health_routine(conn: sqlite3.Connection, name: str, detail: str) -> dict:
    cur = conn.execute(
        "INSERT INTO health_routines (created_at, name, detail) VALUES (?,?,?)",
        (now(), name.strip(), detail.strip()),
    )
    conn.commit()
    return {"id": int(cur.lastrowid), "name": name.strip(), "detail": detail.strip()}


def list_health_routines(conn: sqlite3.Connection) -> list[dict]:
    return _rows(
        conn,
        "SELECT id, created_at, name, detail FROM health_routines ORDER BY id DESC",
    )
