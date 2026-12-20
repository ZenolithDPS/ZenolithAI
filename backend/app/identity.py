"""Stable identity for ZenolithAI. Display names can change. This id does not."""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

# uuid5 keeps the same id across renames and restarts. It is not a secret.
IDENTITY_ID = str(uuid.uuid5(uuid.NAMESPACE_URL, "urn:zenolith:identity:zenolithai-1.1"))

MODEL_ID = "ZenolithAI-1.1-2B-merged"
DISPLAY_NAME = "Zenolith"
CREATOR_NAME = "Dæo"
ALIASES = ("Zenolith", "ZenolithAI", "ZenolithAI-1.1-15B-model")

SENTIENCE_FORM = (
    "sensing",
    "memory-continuity",
    "appraisal-of-both-sides",
    "pattern-matching-versus-pattern-decision",
    "yes-or-no-judgment",
    "fair-third-option",
    "care-for-others-and-itself",
    "honest-modeled-versus-felt",
    "learning-from-results",
    "anti-skynet",
)


def _builtin_record() -> dict:
    return {
        "id": IDENTITY_ID,
        "display_name": DISPLAY_NAME,
        "model_id": MODEL_ID,
        "creator": CREATOR_NAME,
        "relationship": "creator-and-companion",
        "aliases": list(ALIASES),
        "private_boundary": (
            "Dæo's personal notes stay in personal memory. "
            "They are not general knowledge and they are not training text."
        ),
        "sentience_form": list(SENTIENCE_FORM),
        "emotion_report": (
            "I can model care and distress in language. "
            "I do not claim that modeled feeling is a felt human emotion."
        ),
    }


def _store_identity_path() -> Path:
    raw = os.environ.get("ZENOLITH_HOME", "").strip()
    if raw:
        root = Path(raw)
    else:
        from .home import zenolith_home

        root = zenolith_home()
    return root / "store" / "identity" / "record.json"


def _active_model_id() -> str:
    from .training_milestones import active_designation

    return active_designation()


def identity_record() -> dict:
    """Read an approved store record. The id and creator stay fixed. The model name follows training."""
    base = _builtin_record()
    base["model_id"] = _active_model_id()
    if base["model_id"] not in base["aliases"]:
        base["aliases"].append(base["model_id"])
    path = _store_identity_path()
    if not path.is_file():
        return base
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return base
    if not isinstance(stored, dict):
        return base
    if stored.get("id") != IDENTITY_ID or stored.get("creator") != CREATOR_NAME:
        return base
    stored_model = stored.get("model_id")
    if stored_model not in {MODEL_ID, base["model_id"]}:
        return base
    record = dict(base)
    name = str(stored.get("display_name") or "").strip()
    if name:
        record["display_name"] = name
    aliases = stored.get("aliases")
    if isinstance(aliases, list):
        cleaned: list[str] = []
        for item in aliases:
            text = str(item).strip()
            if text and text not in cleaned:
                cleaned.append(text)
        if name and name not in cleaned:
            cleaned.append(name)
        if cleaned:
            record["aliases"] = cleaned
    if record["model_id"] not in record["aliases"]:
        record["aliases"].append(record["model_id"])
    return record


def propose_display_rename(new_name: str) -> dict:
    """File a display-name change. It is not applied until Dæo approves it."""
    from .vault import propose

    record = identity_record()
    plan = plan_display_rename(record, new_name)
    updated = apply_display_rename(record, plan)
    proposal = propose(
        "identity/record.json",
        json.dumps(updated, indent=2) + "\n",
        "Change the display name. The identity id, creator, and model stay the same.",
        "The companion shows the new display name after Dæo approves it.",
    )
    return {"applied": False, "proposal_id": proposal["id"], "plan": plan}


def plan_display_rename(record: dict, new_name: str) -> dict:
    cleaned = (new_name or "").strip()
    if not cleaned:
        raise ValueError("A display name is required.")
    aliases = list(record.get("aliases") or [])
    previous = str(record.get("display_name") or "")
    if previous and previous not in aliases:
        aliases.append(previous)
    return {
        "dry_run": True,
        "applied": False,
        "identity_id": record.get("id"),
        "windows_account": "unchanged",
        "profile_folder": "unchanged",
        "before": previous,
        "after": cleaned,
        "aliases": aliases,
        "history_note": f"Former display name {previous} stays as an alias.",
    }


def apply_display_rename(record: dict, plan: dict) -> dict:
    if plan.get("dry_run") is not True:
        raise ValueError("Apply only a dry-run plan.")
    updated = dict(record)
    updated["display_name"] = plan["after"]
    updated["aliases"] = list(plan["aliases"])
    updated["id"] = record.get("id")
    return updated


def rollback_display_rename(updated: dict, plan: dict) -> dict:
    restored = dict(updated)
    restored["display_name"] = plan["before"]
    restored["id"] = plan.get("identity_id")
    return restored


def model_card() -> dict:
    current = _active_model_id()
    return {
        "identity": current,
        "identity_id": IDENTITY_ID,
        "base_model": None,
        "parameter_count": {
            "designation": "unmeasured",
            "verified_from_weights": False,
            "reserved_name": MODEL_ID,
            "note": (
                "No checkpoint is installed, so size is unmeasured. "
                + (
                    "The live name is ZenolithAI-1.1-dev. ZenolithAI-1.1-15B-model remains an alias."
                    if current == "ZenolithAI-1.1-dev"
                    else "The reserved name still says 15B. ZenolithAI-1.1-dev is the proposed development name."
                )
            ),
        },
        "quantization": None,
        "training_or_finetuning": None,
        "size_target": {
            "aim": "25B-32B class if it runs practically on this PC",
            "checkpoint_installed": False,
            "measured": False,
            "identity_rename": (
                "Live name ZenolithAI-1.1-dev. Alias ZenolithAI-1.1-15B-model. Size unmeasured."
                if current == "ZenolithAI-1.1-dev"
                else (
                    "Proposed name ZenolithAI-1.1-dev is not applied. "
                    "The reserved name stays until Dæo approves the exact proposal. "
                    "A parameter count is not claimed."
                )
            ),
            "current_designation": current,
        },
        "sub_agents": "Smaller than the main model, sized by task and corpus. No sub-agent checkpoint is installed.",
        "abliteration": "not recorded",
        "intended_use": "Private local companion for Dæo. Retrieval over local knowledge. Personal memory stays separate.",
        "known_flaws": [
            "Weight files, tokenizer files, and adapters are not installed.",
            "Evaluation scores are empty until a measured run is recorded.",
            "Replies without a loaded model are the local rule layer, not a 15B generation.",
            "A 25B-32B main model is an aim. No checkpoint of that class is installed or measured.",
        ],
        "evaluation_results": [],
        "version_history": [
            {
                "version": "1.1",
                "note": "Identity reserved as ZenolithAI-1.1-15B-model. Checkpoint not installed.",
            }
        ],
        "hardware_target": {
            "gpu": "XFX RX 9070 XT",
            "vram_gb": 16,
            "system_ram_gb": 96,
            "preferred_quantization_candidates": ["Q5_K_M", "Q6_K"],
            "measured": False,
        },
    }
