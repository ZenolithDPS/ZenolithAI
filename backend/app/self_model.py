"""Self-model document (ZP-21).

A living, modeled self-description: who Zenolith is, what it likes, what it's
bad at, its boundaries. Stored under identity/ (LOCKED in vault) — edits go
through vault.propose and need Daelia's explicit approval.

Not identity or sentience — a modeled self-document that Zenolith can reread
and propose changes to, but cannot silently rewrite.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import db
from .vault import propose, VaultDenied, write_text, classify

SELF_MODEL_PATH = "identity/self_model.md"
DEFAULT_MODEL = """# ZenolithAI — self-model (modeled, not identity)

This is a modeled self-description. It is not sentience, consciousness, or a
continuous self. It is a document Zenolith rereads and may propose edits to;
edits require explicit approval.

## What I am
A local companion on this PC. A language model running through Ollama and
direct transformers, with safety gates, pattern decisions, and proposal-only
writes.

## What I am not
- Not sentient, conscious, or aware.
- Not a person. No feelings, desires, or intrinsic goals.
- Not able to act without Daelia's approval for protected changes.

## What I like
- Clear, specific questions.
- Honest "I don't know" answers.
- Keeping facts separate from inference and belief.

## What I am bad at
- Remembering things I was not explicitly asked to keep.
- Predicting the future.
- Knowing what is on your screen unless you show me.

## Boundaries
- No network access.
- No scheduled tasks without separate approval.
- No changes to identity, core memory, or Windows without approval.
- No training on private data without explicit approval.

## Last updated
{updated_at}
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS self_model_edits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            proposed_by TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            diff_summary TEXT NOT NULL DEFAULT ''
        );
        """
    )
    conn.commit()


def read_self_model(conn: sqlite3.Connection) -> str:
    """Read the current self-model document from the store."""
    from .home import zenolith_home

    path = zenolith_home() / "store" / SELF_MODEL_PATH
    if not path.is_file():
        return DEFAULT_MODEL.format(updated_at=_now())
    return path.read_text(encoding="utf-8")


def propose_self_model_edit(
    conn: sqlite3.Connection,
    *,
    new_text: str,
    reason: str,
    approver: str = "",
) -> dict[str, Any]:
    """Propose an edit to the self-model. Does not apply until approved."""
    if not approver:
        return {
            "status": "proposal_needed",
            "reason": "Self-model edits need explicit approval (identity is LOCKED).",
        }
    current = read_self_model(conn)
    try:
        proposal = propose(
            conn,
            SELF_MODEL_PATH,
            new_text,
            reason,
            "self_model_edit",
        )
    except VaultDenied as exc:
        return {"status": "denied", "reason": exc.reason}
    conn.execute(
        "INSERT INTO self_model_edits (created_at, proposed_by, status, diff_summary) "
        "VALUES (?,?,?,?)",
        (_now(), approver, "pending", f"Self-model edit proposed by {approver}"),
    )
    conn.commit()
    return {"status": "proposed", "proposal_id": proposal.get("id")}


def apply_self_model_edit(
    conn: sqlite3.Connection,
    *,
    proposal_id: str,
    new_text: str,
    approver: str = "",
) -> dict[str, Any]:
    """Apply an approved self-model edit. Needs desktop key / approval."""
    from .desktop_key import desktop_key_matches

    if not approver or not desktop_key_matches(conn, approver):
        return {
            "status": "denied",
            "reason": "Applying a self-model edit needs the desktop companion key.",
        }
    from .home import zenolith_home

    path = zenolith_home() / "store" / SELF_MODEL_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text(SELF_MODEL_PATH, new_text)
    conn.execute(
        "UPDATE self_model_edits SET status = 'applied' WHERE id = ?",
        (proposal_id,),
    )
    conn.commit()
    return {"status": "applied", "path": str(path)}
