"""Proposal-only automated optimization (ZP-21).

Scan → classified report → quarantine. Silence ≠ approval.
Never lists opaque ZenolithAI AppData. Never permanent mass-delete without explicit approve.
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from . import db
from .audit import log_action

STORAGE_CEILING_BYTES = 200 * 1024**3  # 200 GB ZenolithAI budget
PROJECT_ROOT = Path(__file__).resolve().parents[2]
OPAQUE_ZENOLITH_APPDATA = Path(r"C:\Users\ZenolithAI\AppData\Local\ZenolithAI")
QUARANTINE_DIRNAME = ".optimizer-quarantine"

PROTECT_CLASSES = (
    "identity",
    "core_memory",
    "safety_rules",
    "approved_corpus",
    "active_projects",
    "rollback_backups",
    "keep_forever",
)

# Hard-coded protect markers (normalized posix-ish relative paths / path fragments).
PROTECT_MARKERS: dict[str, tuple[str, ...]] = {
    "identity": (
        "backend/app/identity.py",
        "store/identity",
        "/identity/",
        "\\identity\\",
    ),
    "core_memory": (
        "store/memory/personal",
        "store/memory/relationship",
        "memory/personal",
        "memory/relationship",
        "personal-memory.db",
    ),
    "safety_rules": (
        "backend/app/runtime_grounding.py",
        "backend/app/pattern_decision.py",
        "backend/app/policy.py",
        "backend/app/guard.py",
        "agents.md",
    ),
    "approved_corpus": (
        "training-data/approved",
        "store/training-data",
        "corpus/approved",
        "approved-corpus",
    ),
    "active_projects": (
        "backend/app/",
        "src-tauri/src/",
        "desktop/",
        "frontend/src/",
        "services/",
        "skills/",
    ),
    "rollback_backups": (
        "backups/",
        ".bak",
    ),
    "keep_forever": (
        ".keep-forever",
        "keep-forever",
        "keep_forever",
    ),
}

# Rebuildable / log / cache classes scanned under the project tree only.
CANDIDATE_CLASSES = (
    "pytest_logs",
    "pycache",
    "pytest_cache",
    "tauri_build_target",
    "unsloth_compiled_cache",
    "runtime_logs",
    "frontend_node_modules",
    "venv",
    "opaque_appdata",
)

CLASSIFICATIONS = ("protected", "removable_candidate", "quarantine", "opaque")


class OptimizerError(ValueError):
    pass


def _norm(path: str | Path) -> str:
    return str(path).replace("\\", "/").lower()


def protect_list() -> dict:
    return {
        "classes": list(PROTECT_CLASSES),
        "markers": {key: list(values) for key, values in PROTECT_MARKERS.items()},
        "silence_is_not_approval": True,
        "permanent_delete_allowed": False,
        "opaque_paths_not_listed": [str(OPAQUE_ZENOLITH_APPDATA)],
        "storage_ceiling_bytes": STORAGE_CEILING_BYTES,
        "storage_ceiling_gb": 200,
    }


def classify_path(rel_or_abs: str | Path, *, project_root: Path | None = None) -> dict:
    """Return protect class or candidate classification for a path."""
    root = (project_root or PROJECT_ROOT).resolve()
    raw = Path(rel_or_abs)
    try:
        if raw.is_absolute():
            try:
                rel = raw.resolve().relative_to(root)
                text = _norm(rel)
            except ValueError:
                text = _norm(raw)
        else:
            text = _norm(raw)
    except OSError:
        text = _norm(rel_or_abs)

    if _norm(OPAQUE_ZENOLITH_APPDATA) in text or text.endswith("appdata/local/zenolithai"):
        return {
            "classification": "opaque",
            "protect_class": None,
            "reason": "ZenolithAI AppData is opaque; contents are not listed or scanned.",
        }

    # Cache / build artifacts under source trees are not "active project" source.
    cache_hints = (
        "/__pycache__/",
        "/.pytest_cache/",
        "/node_modules/",
        "/target/",
        "/.venv/",
        "/venv/",
        "unsloth_compiled_cache",
    )
    is_cache_like = any(hint in f"/{text}/" or text.startswith(hint.strip("/")) or hint in text for hint in cache_hints)
    # Also match path segments.
    parts = text.split("/")
    if "__pycache__" in parts or ".pytest_cache" in parts or "node_modules" in parts:
        is_cache_like = True
    if parts and parts[0] in {".venv", "venv", "unsloth_compiled_cache"}:
        is_cache_like = True
    if "src-tauri/target" in text or text.startswith("src-tauri/target"):
        is_cache_like = True

    for protect_class, markers in PROTECT_MARKERS.items():
        for marker in markers:
            needle = _norm(marker)
            if needle in text or text.startswith(needle.rstrip("/")):
                if protect_class == "active_projects" and is_cache_like:
                    break
                if protect_class == "rollback_backups" and needle == ".bak" and not text.endswith(".bak"):
                    continue
                return {
                    "classification": "protected",
                    "protect_class": protect_class,
                    "reason": f"Hard protect-list: {protect_class}",
                }

    if is_cache_like or text.startswith(".pytest") or "/.runtime-logs" in f"/{text}" or text.startswith(".runtime-logs"):
        if "node_modules" in parts or text.startswith(".venv") or text.startswith("venv/") or "/.venv/" in f"/{text}/":
            return {
                "classification": "quarantine",
                "protect_class": None,
                "reason": "Uncertain regenerable runtime/tooling — quarantine, do not mass-delete.",
            }
        return {
            "classification": "removable_candidate",
            "protect_class": None,
            "reason": "Rebuildable cache/log/build artifact candidate.",
        }

    return {
        "classification": "quarantine",
        "protect_class": None,
        "reason": "Uncertain item — quarantine only until explicit review.",
    }


def _dir_size(path: Path) -> int:
    total = 0
    if not path.exists():
        return 0
    if path.is_file():
        try:
            return int(path.stat().st_size)
        except OSError:
            return 0
    for child in path.rglob("*"):
        if child.is_file():
            try:
                total += int(child.stat().st_size)
            except OSError:
                continue
    return total


def _item(path: Path, *, project_root: Path, candidate_class: str, reason: str) -> dict:
    rel = str(path.relative_to(project_root)) if path.is_absolute() else str(path)
    decision = classify_path(path, project_root=project_root)
    size = 0 if decision["classification"] == "opaque" else _dir_size(path)
    return {
        "path": rel.replace("\\", "/"),
        "abs_path": str(path) if decision["classification"] != "opaque" else str(OPAQUE_ZENOLITH_APPDATA),
        "candidate_class": candidate_class,
        "classification": decision["classification"],
        "protect_class": decision["protect_class"],
        "reason": reason or decision["reason"],
        "bytes": size,
        "mb": round(size / (1024 * 1024), 3),
        "exists": path.exists() if decision["classification"] != "opaque" else None,
    }


def scan_project(project_root: Path | None = None) -> dict:
    """Inventory reachable candidate classes. Never lists opaque AppData contents."""
    root = (project_root or PROJECT_ROOT).resolve()
    items: list[dict] = []

    # pytest log dumps at repo root
    if root.is_dir():
        for child in sorted(root.iterdir()):
            if child.is_file() and child.name.startswith(".pytest"):
                items.append(
                    _item(
                        child,
                        project_root=root,
                        candidate_class="pytest_logs",
                        reason="Root pytest transcript/log artifact.",
                    )
                )

    for rel, candidate_class, reason in (
        ("backend/app/__pycache__", "pycache", "Python bytecode cache."),
        ("backend/tests/__pycache__", "pycache", "Python bytecode cache."),
        ("backend/.pytest_cache", "pytest_cache", "Pytest cache directory."),
        ("src-tauri/target", "tauri_build_target", "Tauri/Cargo build artifacts (rebuildable)."),
        ("unsloth_compiled_cache", "unsloth_compiled_cache", "Compiled Unsloth cache (not weights)."),
        (".runtime-logs", "runtime_logs", "Local runtime log folder."),
        ("frontend/node_modules", "frontend_node_modules", "Frontend dependencies — regenerable but uncertain."),
        (".venv", "venv", "Project virtualenv — regenerable but active tooling."),
    ):
        path = root / Path(rel)
        items.append(_item(path, project_root=root, candidate_class=candidate_class, reason=reason))

    # Opaque AppData — Test-Path equivalent only.
    opaque_exists = OPAQUE_ZENOLITH_APPDATA.exists()
    items.append(
        {
            "path": str(OPAQUE_ZENOLITH_APPDATA),
            "abs_path": str(OPAQUE_ZENOLITH_APPDATA),
            "candidate_class": "opaque_appdata",
            "classification": "opaque",
            "protect_class": None,
            "reason": "Opaque ZenolithAI AppData. Test-Path only; contents not listed or sized.",
            "bytes": None,
            "mb": None,
            "exists": opaque_exists,
        }
    )

    # Protect-list spot checks on critical project files (report as protected, not removable).
    for rel in (
        "backend/app/identity.py",
        "backend/app/runtime_grounding.py",
        "backend/app/pattern_decision.py",
        "AGENTS.md",
        "backups",
        "skills",
        "src-tauri/src",
        "desktop",
        "services",
    ):
        path = root / rel
        if path.exists():
            items.append(
                _item(
                    path,
                    project_root=root,
                    candidate_class="protect_spotcheck",
                    reason="Protect-list spot check.",
                )
            )

    by_class: dict[str, list[dict]] = {name: [] for name in CLASSIFICATIONS}
    for item in items:
        by_class.setdefault(item["classification"], []).append(item)

    removable = [i for i in items if i["classification"] == "removable_candidate"]
    quarantine = [i for i in items if i["classification"] == "quarantine"]
    protected = [i for i in items if i["classification"] == "protected"]
    opaque = [i for i in items if i["classification"] == "opaque"]

    def _sum(rows: list[dict]) -> int:
        total = 0
        for row in rows:
            if isinstance(row.get("bytes"), int):
                total += row["bytes"]
        return total

    freeable = _sum(removable)
    quarantine_bytes = _sum(quarantine)
    measured_tree = _sum([i for i in items if i["candidate_class"] != "protect_spotcheck" and i["classification"] != "opaque"])

    report = {
        "scanned_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "project_root": str(root),
        "silence_is_not_approval": True,
        "permanent_delete_allowed": False,
        "windows_apply_allowed": False,
        "opaque_appdata_listed": False,
        "storage_ceiling_bytes": STORAGE_CEILING_BYTES,
        "storage_ceiling_gb": 200,
        "measured_candidate_bytes": measured_tree,
        "measured_candidate_gb": round(measured_tree / (1024**3), 3),
        "would_free_if_approved_bytes": freeable,
        "would_free_if_approved_mb": round(freeable / (1024**2), 2),
        "would_free_if_approved_gb": round(freeable / (1024**3), 3),
        "quarantine_candidate_bytes": quarantine_bytes,
        "quarantine_candidate_mb": round(quarantine_bytes / (1024**2), 2),
        "headroom_vs_ceiling_gb": round((STORAGE_CEILING_BYTES - measured_tree) / (1024**3), 2),
        "counts": {
            "protected": len(protected),
            "removable_candidate": len(removable),
            "quarantine": len(quarantine),
            "opaque": len(opaque),
            "total_items": len(items),
        },
        "items": items,
        "by_classification": {
            "protected": protected,
            "removable_candidate": removable,
            "quarantine": quarantine,
            "opaque": opaque,
        },
        "protect_list": protect_list(),
        "applied": False,
        "deleted": False,
    }
    return report


def dry_run_report(project_root: Path | None = None) -> dict:
    report = scan_project(project_root)
    report["mode"] = "dry-run"
    report["detail"] = (
        "Dry-run only. Sizes reported before any delete. "
        "Permanent mass delete stays refused without explicit approve. "
        "Uncertain items require quarantine, not skip-to-delete."
    )
    return report


def _row(row) -> dict:
    item = dict(row)
    item["silence_is_not_approval"] = True
    item["permanent_delete_allowed"] = False
    report = json.loads(item.pop("report_json"))
    item["report"] = report
    return item


def get_proposal(conn, proposal_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM optimization_proposals WHERE id = ?", (proposal_id,)).fetchone()
    return _row(row) if row else None


def list_optimization_proposals(conn, *, status: str | None = None) -> list[dict]:
    if status:
        rows = conn.execute(
            "SELECT * FROM optimization_proposals WHERE status = ? ORDER BY id DESC",
            (status,),
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM optimization_proposals ORDER BY id DESC").fetchall()
    return [_row(row) for row in rows]


def propose_from_scan(conn, project_root: Path | None = None) -> dict:
    """Store a pending optimization proposal from a dry-run scan. No deletes."""
    report = dry_run_report(project_root)
    stamp = db.now()
    cur = conn.execute(
        "INSERT INTO optimization_proposals ("
        "created_at, updated_at, status, owner, purpose, project_root, "
        "would_free_bytes, quarantine_bytes, report_json, quarantine_path, resolved_at"
        ") VALUES (?,?,?,?,?,?,?,?,?,?,NULL)",
        (
            stamp,
            stamp,
            "pending",
            "daelia",
            "ZP-21 automated optimization dry-run proposal",
            report["project_root"],
            int(report["would_free_if_approved_bytes"]),
            int(report["quarantine_candidate_bytes"]),
            json.dumps(report),
            "",
        ),
    )
    conn.commit()
    proposal_id = int(cur.lastrowid)
    log_action(conn, "optimizer.propose", str(proposal_id), "pending", detail="dry-run scan stored")
    proposal = get_proposal(conn, proposal_id)
    assert proposal is not None
    return proposal


def reject_optimization(conn, proposal_id: int) -> dict:
    proposal = get_proposal(conn, proposal_id)
    if proposal is None:
        raise OptimizerError("No proposal with that id.")
    if proposal["status"] != "pending":
        raise OptimizerError(f"Proposal is already {proposal['status']}.")
    stamp = db.now()
    conn.execute(
        "UPDATE optimization_proposals SET status=?, updated_at=?, resolved_at=? WHERE id=?",
        ("rejected", stamp, stamp, proposal_id),
    )
    conn.commit()
    log_action(conn, "optimizer.reject", str(proposal_id), "rejected", confirmed=False)
    updated = get_proposal(conn, proposal_id)
    assert updated is not None
    return {
        "ok": True,
        "status": "rejected",
        "proposal": updated,
        "deleted": False,
        "detail": "Proposal rejected. No files were quarantined or deleted.",
    }


def quarantine_proposal(conn, proposal_id: int, *, desktop_key: str | None = None) -> dict:
    """Move quarantine-classified items into a named quarantine folder. Never permanent delete."""
    from .desktop_key import DesktopKeyRequired, desktop_key_matches

    proposal = get_proposal(conn, proposal_id)
    if proposal is None:
        raise OptimizerError("No proposal with that id.")
    if proposal["status"] != "pending":
        raise OptimizerError(f"Proposal is already {proposal['status']}.")
    if not desktop_key_matches(conn, desktop_key):
        log_action(
            conn,
            "optimizer.quarantine",
            str(proposal_id),
            "refused",
            detail="desktop key required",
            confirmed=False,
        )
        raise DesktopKeyRequired("Quarantining optimizer items needs the desktop companion key.")

    root = Path(proposal["project_root"])
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest_root = root / QUARANTINE_DIRNAME / f"proposal-{proposal_id}-{stamp}"
    dest_root.mkdir(parents=True, exist_ok=True)
    moved: list[dict] = []
    skipped: list[dict] = []

    for item in proposal["report"].get("by_classification", {}).get("quarantine", []):
        src = root / item["path"]
        decision = classify_path(src, project_root=root)
        if decision["classification"] == "protected":
            skipped.append({**item, "skip_reason": "protected"})
            continue
        if decision["classification"] == "opaque":
            skipped.append({**item, "skip_reason": "opaque"})
            continue
        if not src.exists():
            skipped.append({**item, "skip_reason": "missing"})
            continue
        target = dest_root / Path(item["path"]).name
        if target.exists():
            target = dest_root / f"{Path(item['path']).name}-{len(moved)}"
        shutil.move(str(src), str(target))
        record = {
            **item,
            "quarantine_dest": str(target.relative_to(root)).replace("\\", "/"),
            "provenance": {
                "proposal_id": proposal_id,
                "reason": item.get("reason"),
                "moved_at": db.now(),
            },
        }
        moved.append(record)

    manifest = {
        "proposal_id": proposal_id,
        "created_at": db.now(),
        "moved": moved,
        "skipped": skipped,
        "permanent_delete": False,
        "note": "Quarantine only. Permanent delete still requires a separate explicit approve.",
    }
    (dest_root / "provenance.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    now = db.now()
    conn.execute(
        "UPDATE optimization_proposals SET status=?, updated_at=?, resolved_at=?, quarantine_path=? WHERE id=?",
        ("quarantined", now, now, str(dest_root), proposal_id),
    )
    conn.commit()
    log_action(
        conn,
        "optimizer.quarantine",
        str(proposal_id),
        "quarantined",
        detail=f"moved={len(moved)} skipped={len(skipped)}",
        confirmed=True,
    )
    updated = get_proposal(conn, proposal_id)
    assert updated is not None
    return {
        "ok": True,
        "status": "quarantined",
        "proposal": updated,
        "quarantine_path": str(dest_root),
        "moved": moved,
        "skipped": skipped,
        "deleted": False,
        "detail": "Uncertain items moved to quarantine with provenance. No permanent deletes.",
    }


def permanent_delete(conn, proposal_id: int) -> dict:
    """Hard refuse in this slice — mass delete needs a separate explicit approve later."""
    proposal = get_proposal(conn, proposal_id)
    if proposal is None:
        raise OptimizerError("No proposal with that id.")
    log_action(
        conn,
        "optimizer.delete",
        str(proposal_id),
        "refused",
        detail="no explicit mass-delete approve",
        confirmed=False,
    )
    return {
        "ok": False,
        "status": "refused",
        "proposal_id": proposal_id,
        "proposal_status": proposal["status"],
        "deleted": False,
        "permanent_delete_allowed": False,
        "detail": (
            "Refused. Permanent mass delete requires a separate explicit Daelia approve. "
            "Silence is not approval. Use quarantine for uncertain items."
        ),
    }


def schema_card() -> dict:
    return {
        "phase": "ZP-21",
        "mode": "proposal-only",
        "candidate_classes": list(CANDIDATE_CLASSES),
        "classifications": list(CLASSIFICATIONS),
        "protect_classes": list(PROTECT_CLASSES),
        "silence_is_not_approval": True,
        "permanent_delete_allowed": False,
        "windows_apply_allowed": False,
        "storage_ceiling_gb": 200,
        "opaque_paths_not_listed": [str(OPAQUE_ZENOLITH_APPDATA)],
        "flow": ["scan", "classified report", "quarantine uncertain", "never silent mass delete"],
    }
