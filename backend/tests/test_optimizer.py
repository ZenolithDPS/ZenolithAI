"""ZP-21 automated optimization: protect-list, dry-run, quarantine, no silent delete."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from app.desktop_key import register_desktop_key_hash
from app.db import connect
from app.optimizer import (
    STORAGE_CEILING_BYTES,
    classify_path,
    dry_run_report,
    permanent_delete,
    propose_from_scan,
    protect_list,
    quarantine_proposal,
    reject_optimization,
)


def _seed_tree(root: Path) -> None:
    (root / "backend" / "app").mkdir(parents=True)
    (root / "backend" / "app" / "identity.py").write_text("name = 'ZenolithAI'\n", encoding="utf-8")
    (root / "backend" / "app" / "runtime_grounding.py").write_text("# safety\n", encoding="utf-8")
    (root / "backend" / "app" / "pattern_decision.py").write_text("# patterns\n", encoding="utf-8")
    (root / "backend" / "app" / "__pycache__").mkdir()
    (root / "backend" / "app" / "__pycache__" / "identity.cpython-312.pyc").write_bytes(b"\0" * 2048)
    (root / "backups").mkdir()
    (root / "backups" / "winlogon-read.txt").write_text("AutoAdminLogon=\n", encoding="utf-8")
    (root / "skills").mkdir()
    (root / "skills" / "demo.md").write_text("skill\n", encoding="utf-8")
    (root / "src-tauri" / "src").mkdir(parents=True)
    (root / "src-tauri" / "src" / "lib.rs").write_text("// tray\n", encoding="utf-8")
    (root / "src-tauri" / "target" / "debug").mkdir(parents=True)
    (root / "src-tauri" / "target" / "debug" / "big.o").write_bytes(b"\0" * (1024 * 64))
    (root / "unsloth_compiled_cache").mkdir()
    (root / "unsloth_compiled_cache" / "chunk.bin").write_bytes(b"\0" * 4096)
    (root / ".runtime-logs").mkdir()
    (root / ".runtime-logs" / "run.log").write_text("ok\n", encoding="utf-8")
    (root / "frontend" / "node_modules" / "left-pad").mkdir(parents=True)
    (root / "frontend" / "node_modules" / "left-pad" / "index.js").write_text("module.exports=1\n", encoding="utf-8")
    (root / ".venv" / "Lib").mkdir(parents=True)
    (root / ".venv" / "Lib" / "sitecustomize.py").write_text("# venv\n", encoding="utf-8")
    (root / "AGENTS.md").write_text("# guardrails\n", encoding="utf-8")
    (root / ".pytest-sample.txt").write_text("passed\n", encoding="utf-8")
    (root / "keep-forever-notes.md").write_text("sentimental\n", encoding="utf-8")
    (root / "desktop").mkdir()
    (root / "desktop" / "main.js").write_text("// ui\n", encoding="utf-8")
    (root / "services").mkdir()
    (root / "services" / "tray.py").write_text("# tray\n", encoding="utf-8")


def test_protect_list_covers_required_classes():
    card = protect_list()
    for required in (
        "identity",
        "core_memory",
        "safety_rules",
        "approved_corpus",
        "active_projects",
        "rollback_backups",
        "keep_forever",
    ):
        assert required in card["classes"]
    assert card["permanent_delete_allowed"] is False
    assert card["silence_is_not_approval"] is True
    assert any("ZenolithAI" in path for path in card["opaque_paths_not_listed"])


def test_classify_protects_identity_safety_backups_and_keep_forever(tmp_path):
    _seed_tree(tmp_path)
    assert classify_path(tmp_path / "backend/app/identity.py", project_root=tmp_path)["protect_class"] == "identity"
    assert (
        classify_path(tmp_path / "backend/app/runtime_grounding.py", project_root=tmp_path)["protect_class"]
        == "safety_rules"
    )
    assert classify_path(tmp_path / "backups/winlogon-read.txt", project_root=tmp_path)["protect_class"] == "rollback_backups"
    assert classify_path(tmp_path / "keep-forever-notes.md", project_root=tmp_path)["protect_class"] == "keep_forever"
    assert classify_path(tmp_path / "src-tauri/src/lib.rs", project_root=tmp_path)["classification"] == "protected"
    pyc = classify_path(tmp_path / "backend/app/__pycache__", project_root=tmp_path)
    assert pyc["classification"] == "removable_candidate"
    mods = classify_path(tmp_path / "frontend/node_modules", project_root=tmp_path)
    assert mods["classification"] == "quarantine"


def test_opaque_appdata_is_never_listed_as_sized():
    decision = classify_path(r"C:\Users\ZenolithAI\AppData\Local\ZenolithAI\store\identity")
    assert decision["classification"] == "opaque"
    assert "not listed" in decision["reason"].lower()


def test_dry_run_reports_sizes_against_200gb_ceiling(tmp_path):
    _seed_tree(tmp_path)
    report = dry_run_report(tmp_path)
    assert report["applied"] is False
    assert report["deleted"] is False
    assert report["storage_ceiling_bytes"] == STORAGE_CEILING_BYTES
    assert report["storage_ceiling_gb"] == 200
    assert report["opaque_appdata_listed"] is False
    assert report["would_free_if_approved_bytes"] > 0
    assert report["headroom_vs_ceiling_gb"] > 0
    assert report["counts"]["protected"] >= 1
    assert report["counts"]["removable_candidate"] >= 1
    assert report["counts"]["quarantine"] >= 1
    opaque = report["by_classification"]["opaque"]
    assert opaque
    assert opaque[0]["bytes"] is None
    # No opaque path content invented.
    assert all(item.get("bytes") is None for item in opaque)


def test_schema_and_propose_reject_api(client, tmp_path, monkeypatch):
    _seed_tree(tmp_path)
    monkeypatch.setattr("app.optimizer.PROJECT_ROOT", tmp_path)
    schema = client.get("/api/optimizer/schema").json()
    assert schema["permanent_delete_allowed"] is False
    assert schema["silence_is_not_approval"] is True
    assert "identity" in schema["protect_classes"]
    protect = client.get("/api/optimizer/protect-list").json()
    assert "core_memory" in protect["classes"]
    proposed = client.post("/api/optimizer/propose").json()
    assert proposed["status"] == "pending"
    assert proposed["report"]["deleted"] is False
    # Silence: listing does not approve or delete.
    listed = client.get("/api/optimizer/proposals", params={"status": "pending"}).json()
    assert any(row["id"] == proposed["id"] for row in listed)
    refused = client.post(f"/api/optimizer/proposals/{proposed['id']}/delete")
    assert refused.status_code == 403
    assert refused.json()["detail"]["deleted"] is False
    rejected = client.post(f"/api/optimizer/proposals/{proposed['id']}/reject").json()
    assert rejected["status"] == "rejected"
    assert rejected["deleted"] is False
    assert (tmp_path / "backend/app/identity.py").exists()
    assert (tmp_path / "src-tauri/target/debug/big.o").exists()


def test_quarantine_moves_uncertain_only_with_desktop_key(tmp_path):
    _seed_tree(tmp_path)
    conn = connect(tmp_path / "opt.db")
    register_desktop_key_hash(conn, hashlib.sha256(b"desktop-test-key").hexdigest())
    proposal = propose_from_scan(conn, tmp_path)
    assert proposal["status"] == "pending"
    try:
        quarantine_proposal(conn, int(proposal["id"]), desktop_key=None)
        missing = False
    except Exception:
        missing = True
    assert missing
    assert (tmp_path / "frontend/node_modules").exists()
    result = quarantine_proposal(conn, int(proposal["id"]), desktop_key="desktop-test-key")
    assert result["status"] == "quarantined"
    assert result["deleted"] is False
    assert result["moved"]
    assert not (tmp_path / "frontend/node_modules").exists()
    # Protected identity untouched.
    assert (tmp_path / "backend/app/identity.py").exists()
    # Removable candidates are NOT auto-deleted by quarantine.
    assert (tmp_path / "src-tauri/target/debug/big.o").exists()
    manifest = Path(result["quarantine_path"]) / "provenance.json"
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    assert payload["permanent_delete"] is False
    assert payload["proposal_id"] == proposal["id"]
    refused = permanent_delete(conn, int(proposal["id"]))
    assert refused["ok"] is False
    assert refused["deleted"] is False
    conn.close()


def test_reject_after_propose_leaves_disk_unchanged(tmp_path):
    tree = tmp_path / "tree"
    tree.mkdir()
    _seed_tree(tree)
    before = sorted(p.relative_to(tree).as_posix() for p in tree.rglob("*") if p.is_file())
    conn = connect(tmp_path / "reject.db")
    proposal = propose_from_scan(conn, tree)
    rejected = reject_optimization(conn, int(proposal["id"]))
    assert rejected["deleted"] is False
    after = sorted(p.relative_to(tree).as_posix() for p in tree.rglob("*") if p.is_file())
    assert after == before
    conn.close()
