"""SQLite training dataset DB for governed ZenolithAI LoRA staging, approval, and export.

Rules enforced:
- Governed staged/approved rows only (never ledger F8 residue).
- Held-out IDs and normalized user prompts are isolated and cannot enter training exports.
- Music-production / music-creativity-qol rows are excluded from training sets.
- Poor responses (`poor_response`) never enter training exports.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PIPELINE_ROOT = Path(__file__).resolve().parents[1] / "data" / "zenolith-lora-pipeline"
DEFAULT_DB_PATH = PIPELINE_ROOT / "corpus" / "training_dataset.db"
TRAINING_FLOOR = 10_000
MUSIC_BLOCK = frozenset({"music-production", "music_production", "music-creativity-qol"})

STAGED_SOURCES = (
    Path(__file__).resolve().parents[1] / "data" / "corpus" / "staged" / "pilot-hw2to10-train-candidate.jsonl",
    Path(__file__).resolve().parents[1]
    / "data"
    / "zenolith-training-readiness"
    / "staged-intake"
    / "remaining-hw2to10-train-candidate.jsonl",
    Path(__file__).resolve().parents[1]
    / "data"
    / "zenolith-training-readiness"
    / "staged-intake"
    / "authored-thin-domains-20261215.jsonl",
)
RESERVED_HELD_IDS_PATH = (
    Path(__file__).resolve().parents[1] / "data" / "corpus" / "held-out" / "reserved-ids-c2to10.json"
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS examples (
    id TEXT PRIMARY KEY,
    row_hash TEXT NOT NULL UNIQUE,
    user_norm_hash TEXT NOT NULL UNIQUE,
    domain TEXT NOT NULL,
    subcategory TEXT NOT NULL DEFAULT '',
    split TEXT NOT NULL,
    review_status TEXT NOT NULL,
    claim_type TEXT NOT NULL,
    difficulty TEXT NOT NULL DEFAULT 'medium',
    provenance TEXT NOT NULL,
    license TEXT NOT NULL,
    private_screen INTEGER NOT NULL DEFAULT 0,
    music_excluded INTEGER NOT NULL DEFAULT 1,
    system_prompt TEXT NOT NULL DEFAULT '',
    user_prompt TEXT NOT NULL,
    assistant_reply TEXT NOT NULL,
    poor_response TEXT NOT NULL DEFAULT '',
    why_good TEXT NOT NULL DEFAULT '',
    source_file TEXT NOT NULL DEFAULT '',
    imported_at TEXT NOT NULL,
    approved_at TEXT,
    approved_by TEXT,
    trained_run_id TEXT
);
CREATE INDEX IF NOT EXISTS idx_examples_status ON examples(review_status, split);
CREATE INDEX IF NOT EXISTS idx_examples_domain ON examples(domain);

CREATE TABLE IF NOT EXISTS held_out_reservations (
    id TEXT PRIMARY KEY,
    user_norm_hash TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    reserved_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_held_user_hash ON held_out_reservations(user_norm_hash);

CREATE TABLE IF NOT EXISTS training_runs (
    run_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    kind TEXT NOT NULL,
    base_model TEXT NOT NULL,
    target_size TEXT NOT NULL DEFAULT '',
    method TEXT NOT NULL DEFAULT 'LoRA',
    row_count INTEGER NOT NULL DEFAULT 0,
    adapter_dir TEXT,
    merged_dir TEXT,
    ollama_tag TEXT,
    eval_score REAL,
    status TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT ''
);
"""


def default_db_path() -> Path:
    override = os.environ.get("ZENOLITH_TRAINING_DB", "").strip()
    return Path(override) if override else DEFAULT_DB_PATH


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize_user_hash(user_text: str) -> str:
    return _sha256(" ".join((user_text or "").strip().casefold().split()))


def row_digest(row: dict[str, Any]) -> str:
    user = str(row.get("user") or "").strip().casefold()
    assistant = str(row.get("assistant") or row.get("text") or "").strip().casefold()
    return _sha256(f"{row.get('id')}|{user}|{assistant}")


def connect(path: Path | None = None) -> sqlite3.Connection:
    db_path = path or default_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def _iter_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        if isinstance(item, dict):
            rows.append(item)
    return rows


def _is_music(row: dict[str, Any]) -> bool:
    domain = str(row.get("domain") or row.get("category") or "").strip()
    return domain in MUSIC_BLOCK or row.get("music_production") is True


def _load_held_out_from_waves() -> list[tuple[str, str]]:
    """Collect held-out user prompts from curriculum + waves 2-10 without touching training_gap."""
    entries: list[tuple[str, str]] = []
    try:
        from . import training_curriculum, training_wave2, training_wave3, training_wave4, training_wave5
        from . import training_wave6, training_wave7, training_wave8, training_wave9, training_wave10

        bundles = (
            ("curriculum", training_curriculum.HELD_OUT),
            ("wave2", training_wave2.HELD_WAVE2),
            ("wave3", training_wave3.HELD_WAVE3),
            ("wave4", training_wave4.HELD_WAVE4),
            ("wave5", training_wave5.HELD_WAVE5),
            ("wave6", training_wave6.HELD_WAVE6),
            ("wave7", training_wave7.HELD_WAVE7),
            ("wave8", training_wave8.HELD_WAVE8),
            ("wave9", training_wave9.HELD_WAVE9),
            ("wave10", training_wave10.HELD_WAVE10),
        )
        for source_name, items in bundles:
            for idx, item in enumerate(items):
                if isinstance(item, tuple) and len(item) >= 3:
                    cat = str(item[0])
                    if cat in MUSIC_BLOCK:
                        continue
                    entries.append((f"wave-ho-{source_name}-{idx:04d}", str(item[2])))
    except Exception:
        pass
    return entries


def _sync_held_out(conn: sqlite3.Connection) -> int:
    now = _utc_now()
    count = 0
    if RESERVED_HELD_IDS_PATH.is_file():
        try:
            payload = json.loads(RESERVED_HELD_IDS_PATH.read_text(encoding="utf-8"))
            ids = payload if isinstance(payload, list) else payload.get("ids") or []
            for rid in ids:
                conn.execute(
                    """
                    INSERT INTO held_out_reservations(id, user_norm_hash, source, reserved_at)
                    VALUES (?, '', ?, ?)
                    ON CONFLICT(id) DO NOTHING
                    """,
                    (str(rid), str(RESERVED_HELD_IDS_PATH.name), now),
                )
                count += 1
        except (OSError, json.JSONDecodeError):
            pass

    held_dir = PIPELINE_ROOT / "corpus" / "held_out"
    if held_dir.is_dir():
        for path in sorted(held_dir.glob("*.jsonl")):
            for row in _iter_jsonl(path):
                rid = str(row.get("id") or "")
                user = str(row.get("user") or "")
                if not rid and not user:
                    continue
                uid = rid or f"ho-{normalize_user_hash(user)[:16]}"
                conn.execute(
                    """
                    INSERT INTO held_out_reservations(id, user_norm_hash, source, reserved_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        user_norm_hash = COALESCE(NULLIF(excluded.user_norm_hash, ''), held_out_reservations.user_norm_hash)
                    """,
                    (uid, normalize_user_hash(user), path.name, now),
                )
                count += 1

    for rid, user in _load_held_out_from_waves():
        conn.execute(
            """
            INSERT INTO held_out_reservations(id, user_norm_hash, source, reserved_at)
            VALUES (?, ?, 'waves-c2to10', ?)
            ON CONFLICT(id) DO UPDATE SET user_norm_hash = excluded.user_norm_hash
            """,
            (rid, normalize_user_hash(user), now),
        )
        count += 1
    return count


def _upsert_candidate(
    conn: sqlite3.Connection,
    row: dict[str, Any],
    *,
    source_file: str,
    allow_approved: bool,
) -> str:
    rid = str(row.get("id") or "").strip()
    user = str(row.get("user") or "").strip()
    assistant = str(row.get("assistant") or row.get("text") or "").strip()
    if not rid or not user or not assistant:
        return "skipped_incomplete"
    if _is_music(row):
        return "skipped_music"
    if str(row.get("split") or "") in {"held-out", "held_out"}:
        return "skipped_held_out"

    u_hash = normalize_user_hash(user)
    leak = conn.execute(
        "SELECT 1 FROM held_out_reservations WHERE id = ? OR (user_norm_hash != '' AND user_norm_hash = ?)",
        (rid, u_hash),
    ).fetchone()
    if leak:
        return "skipped_held_out_leak"

    raw_status = str(row.get("review_status") or "staged").strip()
    status = "approved" if (allow_approved and raw_status == "approved") else "staged"
    now = _utc_now()
    existing = conn.execute(
        "SELECT id, review_status FROM examples WHERE id = ? OR user_norm_hash = ?",
        (rid, u_hash),
    ).fetchone()
    if existing:
        if status == "approved" and existing["review_status"] == "staged":
            conn.execute(
                "UPDATE examples SET review_status = 'approved', split = 'training', approved_at = ?, approved_by = 'corpus_approved' WHERE id = ?",
                (now, existing["id"]),
            )
            return "promoted_from_approved_file"
        return "deduplicated"

    conn.execute(
        """
        INSERT INTO examples (
            id, row_hash, user_norm_hash, domain, subcategory, split, review_status,
            claim_type, difficulty, provenance, license, private_screen, music_excluded,
            system_prompt, user_prompt, assistant_reply, poor_response, why_good,
            source_file, imported_at, approved_at, approved_by
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            rid,
            row_digest(row),
            u_hash,
            str(row.get("domain") or row.get("category") or "").strip(),
            str(row.get("subcategory") or "").strip(),
            "training" if status == "approved" else str(row.get("split") or "train_candidate"),
            status,
            str(row.get("claim_type") or row.get("claim_label") or "method").strip(),
            str(row.get("difficulty") or "medium").strip(),
            str(row.get("provenance") or "").strip(),
            str(row.get("license") or row.get("license_status") or "project_owned_synthetic").strip(),
            1 if row.get("private_screen") else 0,
            1,
            str(row.get("system") or "").strip(),
            user,
            assistant,
            str(row.get("poor_response") or "").strip(),
            str(row.get("why_good") or "").strip(),
            source_file,
            now,
            now if status == "approved" else None,
            "corpus_approved" if status == "approved" else None,
        ),
    )
    return "inserted_approved" if status == "approved" else "inserted_staged"


def sync_from_corpus(
    *,
    db_path: Path | None = None,
    extra_staged_dirs: tuple[Path, ...] = (),
    approved_dir: Path | None = None,
) -> dict[str, Any]:
    """Ingest governed staged/approved JSONL files and held-out reservations into SQLite."""
    conn = connect(db_path)
    counts = {
        "inserted_staged": 0,
        "inserted_approved": 0,
        "promoted_from_approved_file": 0,
        "deduplicated": 0,
        "skipped_music": 0,
        "skipped_held_out": 0,
        "skipped_held_out_leak": 0,
        "skipped_incomplete": 0,
    }
    try:
        with conn:
            held_synced = _sync_held_out(conn)
            staged_paths = list(STAGED_SOURCES)
            pipeline_staged = PIPELINE_ROOT / "corpus" / "staged"
            if pipeline_staged.is_dir():
                staged_paths.extend(sorted(pipeline_staged.glob("*.jsonl")))
            for extra_dir in extra_staged_dirs:
                if extra_dir.is_dir():
                    staged_paths.extend(sorted(extra_dir.glob("*.jsonl")))

            seen_paths: set[Path] = set()
            for path in staged_paths:
                resolved = path.resolve()
                if resolved in seen_paths or not path.is_file():
                    continue
                seen_paths.add(resolved)
                for row in _iter_jsonl(path):
                    outcome = _upsert_candidate(conn, row, source_file=path.name, allow_approved=False)
                    counts[outcome] = counts.get(outcome, 0) + 1

            app_dir = approved_dir or (PIPELINE_ROOT / "corpus" / "approved")
            if app_dir.is_dir():
                for path in sorted(app_dir.glob("*.jsonl")):
                    for row in _iter_jsonl(path):
                        outcome = _upsert_candidate(conn, row, source_file=path.name, allow_approved=True)
                        counts[outcome] = counts.get(outcome, 0) + 1
    finally:
        conn.close()

    summary = stats(db_path=db_path)
    summary["sync_counts"] = counts
    summary["held_out_reservations_synced"] = held_synced
    return summary


def approve_staged_examples(
    *,
    ids: list[str] | None = None,
    approve_all_staged: bool = False,
    approver: str = "",
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Explicit approval helper — refuses unless caller provides explicit approver name."""
    who = (approver or "").strip()
    if not who:
        raise ValueError("Explicit approver name is required to approve staged training rows.")
    if not approve_all_staged and not ids:
        raise ValueError("Specify ids or approve_all_staged=True.")

    now = _utc_now()
    conn = connect(db_path)
    try:
        with conn:
            if approve_all_staged:
                cur = conn.execute(
                    """
                    UPDATE examples
                    SET review_status = 'approved', split = 'training', approved_at = ?, approved_by = ?
                    WHERE review_status = 'staged'
                      AND music_excluded = 1
                      AND private_screen = 0
                      AND id NOT IN (SELECT id FROM held_out_reservations)
                      AND user_norm_hash NOT IN (SELECT user_norm_hash FROM held_out_reservations WHERE user_norm_hash != '')
                    """,
                    (now, who),
                )
            else:
                placeholders = ",".join("?" for _ in ids or [])
                cur = conn.execute(
                    f"""
                    UPDATE examples
                    SET review_status = 'approved', split = 'training', approved_at = ?, approved_by = ?
                    WHERE id IN ({placeholders})
                      AND review_status = 'staged'
                      AND music_excluded = 1
                      AND private_screen = 0
                      AND id NOT IN (SELECT id FROM held_out_reservations)
                      AND user_norm_hash NOT IN (SELECT user_norm_hash FROM held_out_reservations WHERE user_norm_hash != '')
                    """,
                    (now, who, *(ids or [])),
                )
            updated = cur.rowcount
    finally:
        conn.close()
    out = stats(db_path=db_path)
    out["approved_now"] = updated
    out["approved_by"] = who
    return out


def export_approved_jsonl(dest: Path, *, db_path: Path | None = None) -> dict[str, Any]:
    """Export only approved, non-music, non-held-out rows into chat messages JSONL."""
    conn = connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT id, domain, subcategory, claim_type, difficulty, system_prompt, user_prompt, assistant_reply
            FROM examples
            WHERE review_status = 'approved'
              AND music_excluded = 1
              AND private_screen = 0
              AND id NOT IN (SELECT id FROM held_out_reservations)
              AND user_norm_hash NOT IN (SELECT user_norm_hash FROM held_out_reservations WHERE user_norm_hash != '')
            ORDER BY id ASC
            """
        ).fetchall()
    finally:
        conn.close()

    dest.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    for r in rows:
        record = {
            "id": r["id"],
            "domain": r["domain"],
            "subcategory": r["subcategory"],
            "claim_type": r["claim_type"],
            "difficulty": r["difficulty"],
            "messages": [
                {"role": "system", "content": r["system_prompt"]},
                {"role": "user", "content": r["user_prompt"]},
                {"role": "assistant", "content": r["assistant_reply"]},
            ],
        }
        lines.append(json.dumps(record, ensure_ascii=False))
    dest.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return {"path": str(dest), "rows": len(lines)}


def record_run(
    *,
    run_id: str,
    kind: str,
    base_model: str,
    target_size: str = "",
    method: str = "LoRA",
    row_count: int = 0,
    adapter_dir: str | None = None,
    merged_dir: str | None = None,
    ollama_tag: str | None = None,
    eval_score: float | None = None,
    status: str = "planned",
    notes: str = "",
    db_path: Path | None = None,
) -> dict[str, Any]:
    now = _utc_now()
    conn = connect(db_path)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO training_runs (
                    run_id, created_at, kind, base_model, target_size, method, row_count,
                    adapter_dir, merged_dir, ollama_tag, eval_score, status, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    status = excluded.status,
                    adapter_dir = COALESCE(excluded.adapter_dir, training_runs.adapter_dir),
                    merged_dir = COALESCE(excluded.merged_dir, training_runs.merged_dir),
                    ollama_tag = COALESCE(excluded.ollama_tag, training_runs.ollama_tag),
                    eval_score = COALESCE(excluded.eval_score, training_runs.eval_score),
                    notes = excluded.notes
                """,
                (
                    run_id,
                    now,
                    kind,
                    base_model,
                    target_size,
                    method,
                    row_count,
                    adapter_dir,
                    merged_dir,
                    ollama_tag,
                    eval_score,
                    status,
                    notes,
                ),
            )
    finally:
        conn.close()
    return {"run_id": run_id, "status": status}


def stats(*, db_path: Path | None = None) -> dict[str, Any]:
    target = db_path or default_db_path()
    conn = connect(target)
    try:
        by_status = {
            r["review_status"]: int(r["cnt"])
            for r in conn.execute(
                "SELECT review_status, COUNT(*) AS cnt FROM examples GROUP BY review_status"
            ).fetchall()
        }
        by_domain = {
            r["domain"]: int(r["cnt"])
            for r in conn.execute(
                "SELECT domain, COUNT(*) AS cnt FROM examples GROUP BY domain ORDER BY cnt DESC"
            ).fetchall()
        }
        by_claim = {
            r["claim_type"]: int(r["cnt"])
            for r in conn.execute(
                "SELECT claim_type, COUNT(*) AS cnt FROM examples GROUP BY claim_type ORDER BY cnt DESC"
            ).fetchall()
        }
        held_reserved = int(
            conn.execute("SELECT COUNT(*) AS cnt FROM held_out_reservations").fetchone()["cnt"]
        )
        runs = [
            dict(r)
            for r in conn.execute(
                "SELECT run_id, created_at, kind, base_model, target_size, method, row_count, status, eval_score FROM training_runs ORDER BY created_at DESC LIMIT 10"
            ).fetchall()
        ]
    finally:
        conn.close()

    approved = by_status.get("approved", 0)
    staged = by_status.get("staged", 0)
    return {
        "db_path": str(target),
        "total_examples": sum(by_status.values()),
        "governed_approved_hq": approved,
        "staged": staged,
        "gap_to_10000": max(0, TRAINING_FLOOR - approved),
        "held_out_reserved": held_reserved,
        "by_status": by_status,
        "by_domain": by_domain,
        "by_claim_type": by_claim,
        "recent_runs": runs,
    }
