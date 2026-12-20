"""Model provenance and promotion/rollback registry for ZenolithAI.

Tracks every model artifact (base, adapter, merged, GGUF, Ollama tag) with its
training data source, evaluation scores, and promotion status. Provides the
single source of truth for "which model is currently active" and supports
rollback to a previously promoted model.

No training weights are touched here — this is a metadata registry only.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import lora_pipeline

PIPELINE_ROOT = lora_pipeline.PIPELINE_ROOT
MODEL_CARDS = PIPELINE_ROOT / "model_cards"
REGISTRY_PATH = MODEL_CARDS / "registry.json"

DEFAULT_BASE_MODEL = "unsloth/Qwen3.5-2B"
DEFAULT_OLLAMA_BASE_TAG = "zenolith:latest"


class RegistryError(RuntimeError):
    """Raised when the registry cannot be read or written safely."""


@dataclass
class ModelEntry:
    model_id: str                      # e.g. "zenolith-lora-2b-dev"
    kind: str                          # "base" | "adapter" | "merged" | "gguf" | "ollama_tag"
    tag: str | None = None             # Ollama tag if kind == "ollama_tag"
    base_model: str = DEFAULT_BASE_MODEL
    adapter_dir: str | None = None
    merged_dir: str | None = None
    gguf_path: str | None = None
    ollama_tag: str | None = None
    quantization: str | None = None
    parameter_size: str | None = None
    training_run_id: str | None = None
    training_rows: int = 0
    training_data_hash: str | None = None
    training_config: dict[str, Any] | None = None
    eval_score: float | None = None
    eval_report_path: str | None = None
    comparison_report_path: str | None = None
    status: str = "candidate"          # "candidate" | "promoted" | "rolled_back" | "rejected"
    promoted_at: str | None = None
    promoted_by: str | None = None
    rollback_target: str | None = None  # model_id to roll back to
    notes: str = ""
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_registry() -> dict[str, Any]:
    MODEL_CARDS.mkdir(parents=True, exist_ok=True)
    if not REGISTRY_PATH.is_file():
        return {"models": [], "active_model_id": None, "updated_at": _utc_now()}
    try:
        data = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RegistryError(f"registry unreadable: {exc}") from exc
    if not isinstance(data, dict):
        raise RegistryError("registry root is not an object")
    data.setdefault("models", [])
    data.setdefault("active_model_id", None)
    data.setdefault("updated_at", _utc_now())
    return data


def _save_registry(data: dict[str, Any]) -> None:
    MODEL_CARDS.mkdir(parents=True, exist_ok=True)
    data["updated_at"] = _utc_now()
    REGISTRY_PATH.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _find(data: dict[str, Any], model_id: str) -> dict[str, Any] | None:
    for m in data["models"]:
        if m.get("model_id") == model_id:
            return m
    return None


def register_model(entry: ModelEntry, *, replace: bool = False) -> dict[str, Any]:
    """Register a model artifact in the registry. Returns the stored entry."""
    data = _load_registry()
    existing = _find(data, entry.model_id)
    if existing and not replace:
        raise RegistryError(f"model_id {entry.model_id!r} already registered (use replace=True)")
    payload = asdict(entry)
    if existing:
        idx = data["models"].index(existing)
        data["models"][idx] = payload
    else:
        data["models"].append(payload)
    _save_registry(data)
    return payload


def record_eval(
    *,
    model_id: str,
    eval_score: float,
    eval_report_path: str | None = None,
    comparison_report_path: str | None = None,
    notes: str = "",
) -> dict[str, Any]:
    """Attach evaluation results to a registered model."""
    data = _load_registry()
    entry = _find(data, model_id)
    if entry is None:
        raise RegistryError(f"model_id {model_id!r} not registered")
    entry["eval_score"] = eval_score
    entry["eval_report_path"] = eval_report_path
    entry["comparison_report_path"] = comparison_report_path
    if notes:
        entry["notes"] = notes
    _save_registry(data)
    return entry


def promote_model(
    *,
    model_id: str,
    approver: str = "",
    rollback_target: str | None = None,
) -> dict[str, Any]:
    """Promote a model to active. Demotes any previously promoted model."""
    if not approver:
        raise RegistryError("Explicit approver name is required to promote a model.")
    data = _load_registry()
    entry = _find(data, model_id)
    if entry is None:
        raise RegistryError(f"model_id {model_id!r} not registered")
    # Demote current active
    for m in data["models"]:
        if m.get("status") == "promoted":
            m["status"] = "rolled_back"
            m["rollback_target"] = rollback_target or m.get("model_id")
    entry["status"] = "promoted"
    entry["promoted_at"] = _utc_now()
    entry["promoted_by"] = approver
    entry["rollback_target"] = rollback_target
    data["active_model_id"] = model_id
    _save_registry(data)
    return entry


def reject_model(*, model_id: str, reason: str = "") -> dict[str, Any]:
    """Mark a model as rejected (will not be promoted)."""
    data = _load_registry()
    entry = _find(data, model_id)
    if entry is None:
        raise RegistryError(f"model_id {model_id!r} not registered")
    entry["status"] = "rejected"
    if reason:
        entry["notes"] = (entry.get("notes") or "") + (" | " if entry.get("notes") else "") + reason
    _save_registry(data)
    return entry


def get_active_model() -> dict[str, Any] | None:
    """Return the currently promoted model entry, or None."""
    data = _load_registry()
    active_id = data.get("active_model_id")
    if not active_id:
        return None
    return _find(data, active_id)


def list_models() -> list[dict[str, Any]]:
    """Return all registered model entries."""
    data = _load_registry()
    return list(data["models"])


def registry_summary() -> dict[str, Any]:
    """Human-readable summary of registry state."""
    data = _load_registry()
    models = data["models"]
    by_status: dict[str, int] = {}
    for m in models:
        st = str(m.get("status") or "unknown")
        by_status[st] = by_status.get(st, 0) + 1
    active = get_active_model()
    return {
        "active_model_id": data.get("active_model_id"),
        "active_entry": active,
        "total_models": len(models),
        "by_status": by_status,
        "registry_path": str(REGISTRY_PATH),
        "updated_at": data.get("updated_at"),
    }
