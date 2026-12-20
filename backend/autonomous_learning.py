"""Autonomous learning: collect conversation data for future training improvements.

This does NOT train or modify weights. It:
1. Logs all chat exchanges to a learning buffer (staged, not approved)
2. Proposes new training examples when patterns are observed
3. Keeps held-out data protected
4. Respects all approval gates

The trained weights are only updated when Daelia approves a new training run.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

# Ensure backend is importable
sys.path.insert(0, r"D:\x141\ZenolithProjects\ZenolithAI\backend")

LEARNING_DIR = Path(r"D:\x141\ZenolithProjects\ZenolithAI\backend\data\learning")
BUFFER_PATH = LEARNING_DIR / "conversation-buffer.jsonl"
PROPOSALS_PATH = LEARNING_DIR / "training-proposals.jsonl"

TOKEN = "17ec267abd8f3a4cbfadfd16745706b183adbd0daba203ba"
BACKEND_URL = "http://127.0.0.1:8787"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_dirs() -> None:
    LEARNING_DIR.mkdir(parents=True, exist_ok=True)


def log_exchange(user_text: str, reply: str, decision: dict) -> dict:
    """Log a conversation exchange to the learning buffer (staged, not approved)."""
    ensure_dirs()
    entry = {
        "logged_at": _utc_now(),
        "user": user_text[:2000],
        "reply": reply[:4000],
        "verdict": decision.get("verdict"),
        "action": decision.get("action"),
        "patterns": decision.get("patterns", []),
        "learn": decision.get("learn", False),
        "status": "staged",
        "approved": False,
        "trained": False,
        "note": "Staged for potential future training. Not approved. Not trained.",
    }
    with BUFFER_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def propose_training_examples(min_count: int = 50) -> list[dict]:
    """Propose new training examples from the buffer when enough staged data exists.

    Does NOT train. Does NOT modify weights. Creates proposals for human review.
    """
    ensure_dirs()
    if not BUFFER_PATH.is_file():
        return []

    staged = []
    with BUFFER_PATH.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
                if entry.get("status") == "staged" and not entry.get("approved"):
                    staged.append(entry)
            except json.JSONDecodeError:
                continue

    if len(staged) < min_count:
        return []

    # Create proposals grouped by pattern
    proposals = []
    seen_patterns = set()
    for entry in staged[-100:]:  # last 100 staged exchanges
        patterns = entry.get("patterns", [])
        pattern_key = ",".join(patterns) if patterns else "general"
        if pattern_key in seen_patterns:
            continue
        seen_patterns.add(pattern_key)
        if len(proposals) >= 20:
            break
        proposal = {
            "proposed_at": _utc_now(),
            "source_entry": entry.get("logged_at"),
            "user_text": entry.get("user", "")[:500],
            "assistant_reply": entry.get("reply", "")[:1000],
            "patterns": patterns,
            "verdict": entry.get("verdict"),
            "status": "proposed",
            "approved": False,
            "trained": False,
            "note": "Proposed from conversation buffer. Requires Daelia review before training.",
        }
        proposals.append(proposal)

    with PROPOSALS_PATH.open("a", encoding="utf-8") as f:
        for p in proposals:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")

    return proposals


def learning_status() -> dict:
    """Return current learning status."""
    ensure_dirs()
    staged_count = 0
    if BUFFER_PATH.is_file():
        with BUFFER_PATH.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                    if entry.get("status") == "staged":
                        staged_count += 1
                except json.JSONDecodeError:
                    continue

    proposals_count = 0
    if PROPOSALS_PATH.is_file():
        with PROPOSALS_PATH.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        json.loads(line)
                        proposals_count += 1
                    except json.JSONDecodeError:
                        pass

    return {
        "staged_exchanges": staged_count,
        "proposals_generated": proposals_count,
        "buffer_path": str(BUFFER_PATH),
        "proposals_path": str(PROPOSALS_PATH),
        "weights_modified": False,
        "approved": False,
        "note": "Autonomous learning collects data. Weights only change with Daelia approval.",
    }


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "status":
        print(json.dumps(learning_status(), indent=2))
    elif len(sys.argv) > 1 and sys.argv[1] == "propose":
        proposals = propose_training_examples()
        print(f"Generated {len(proposals)} proposals")
        for p in proposals[:5]:
            print(f"  - {p['patterns']}: {p['user_text'][:80]}...")
    else:
        print("Usage: python autonomous_learning.py [status|propose]")
