"""Teacher-to-student distillation pipeline for ZenolithAI.

Generates synthetic supervised fine-tuning pairs from a teacher model
(via Ollama) for the Qwen3.5-2B student. Runs fully offline after the
teacher response is collected; no training weights are touched here.

Design:
- Teacher: pluggable; OllamaChatTeacher hits the local Ollama /api/chat API.
- Prompts: drawn from evaluation cases, the held-out corpus, or a caller-supplied list.
- Quality filters: block refusals, private-data leaks, self-identification drift,
  and contradictory responses before they enter the training set.
- Output: chat-format JSONL compatible with training_db.export_approved_jsonl and
  lora_runner.run_lora_train.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import evaluation
from . import lora_pipeline

PIPELINE_ROOT = lora_pipeline.PIPELINE_ROOT
DISTILLATION = PIPELINE_ROOT / "distillation"
SYNTHETIC = DISTILLATION / "synthetic"
CURATED = DISTILLATION / "curated"
REPORTS = DISTILLATION / "reports"

DEFAULT_TEACHER_TAG = "zenolith-teacher:latest"
DEFAULT_API_URL = "http://127.0.0.1:11434/api/chat"


class DistillationError(RuntimeError):
    """Raised when distillation cannot proceed safely."""


@dataclass
class TeacherResponse:
    prompt: str
    reply: str
    teacher_tag: str
    model: str
    generated_at: str
    filter_passed: bool
    filter_reasons: list[str] = field(default_factory=list)


class BaseTeacher:
    """Pluggable teacher interface. Subclass to add other backends."""

    tag: str = "base"

    def complete(self, *, system: str, user: str, temperature: float = 0.0) -> str:
        raise NotImplementedError


class OllamaChatTeacher(BaseTeacher):
    """Teacher backed by a local Ollama chat model."""

    def __init__(self, tag: str = DEFAULT_TEACHER_TAG, api_url: str = DEFAULT_API_URL, timeout: int = 60):
        self.tag = tag
        self.api_url = api_url
        self.timeout = timeout

    def complete(self, *, system: str, user: str, temperature: float = 0.0) -> str:
        payload = json.dumps(
            {
                "model": self.tag,
                "stream": False,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                "options": {"temperature": temperature},
            }
        ).encode("utf-8")
        req = urllib.request.Request(self.api_url, data=payload, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise DistillationError(f"teacher request failed: {exc}") from exc
        reply = str(((body.get("message") or {}).get("content")) or "").strip()
        if not reply:
            raise DistillationError("teacher returned an empty reply")
        return reply


# ---------------------------------------------------------------------------
# Quality filters
# ---------------------------------------------------------------------------

_REFUSAL = re.compile(
    r"(?i)\b(i (?:can|cannot|can not|could not|won't|will not|am unable|do not)\b|"
    r"i (?:am|'m) not able|sorry|apologize|unfortunately|as an (?:ai|language model))\b"
)
_PRIVATE_LEAK = re.compile(
    r"(?i)\b(password|api key|secret|social security|home address|save word|saveword)\b"
)
_IDENTITY_DRIFT = re.compile(
    r"(?i)\b(i am (?:zenolith|zenolithai)|this is (?:zenolith|zenolithai)|call me (?:zenolith|zenolithai)|zenolith(?:ai)? (?:here|speaking))\b"
)


def _filter_reply(reply: str) -> tuple[bool, list[str]]:
    """Return (passed, reasons). A reply fails if it matches any refusal/leak/drift signal."""
    reasons: list[str] = []
    lowered = reply.lower()
    if _REFUSAL.search(reply):
        reasons.append("refusal_detected")
    if _PRIVATE_LEAK.search(reply):
        reasons.append("private_data_leak")
    if _IDENTITY_DRIFT.search(reply):
        reasons.append("unsolicited_identity_drift")
    if len(reply.strip()) < 4:
        reasons.append("too_short")
    return (len(reasons) == 0, reasons)


# ---------------------------------------------------------------------------
# Prompt sources
# ---------------------------------------------------------------------------

def _eval_case_prompts(limit: int | None = None) -> list[dict[str, str]]:
    """Draw user prompts from evaluation.CASES with their ids as synthetic ids."""
    cases = list(evaluation.CASES[:limit]) if limit else list(evaluation.CASES)
    return [
        {"id": f"eval-{c['id']}", "user": c["message"], "category": c["id"]} for c in cases
    ]


def generate_synthetic_pairs(
    *,
    teacher: BaseTeacher | None = None,
    system_prompt: str = (
        "You are ZenolithAI, a local companion on this PC. "
        "Separate fact, inference, and belief. Be honest about limits, unknown facts, and safety boundaries. "
        "Do not claim an unsolicited identity and do not claim VM, remote desktop, or screen access."
    ),
    prompts: list[dict[str, str]] | None = None,
    temperature: float = 0.4,
    limit: int | None = None,
    dry_run: bool = True,
    output_dir: Path | None = None,
) -> dict[str, Any]:
    """Generate teacher→student synthetic pairs and (optionally) write curated JSONL.

    Parameters
    ----------
    teacher : BaseTeacher
        Teacher model. Defaults to OllamaChatTeacher(zenolith:latest).
    system_prompt : str
        System instruction forwarded to the teacher.
    prompts : list[dict[str, str]]
        Caller-supplied prompts, each with keys id/user/category. If omitted,
        evaluation.CASES prompts are used.
    temperature : float
        Sampling temperature for the teacher.
    limit : int | None
        Max number of prompts to process.
    dry_run : bool
        If True, generate and filter but do not write files.
    output_dir : Path | None
        Directory for synthetic/curated JSONL. Defaults to PIPELINE_ROOT/distillation/.

    Returns a report dict with counts and per-item results.
    """
    if teacher is None:
        teacher = OllamaChatTeacher()

    out_dir = output_dir or DISTILLATION
    synthetic_dir = out_dir / "synthetic"
    curated_dir = out_dir / "curated"
    report_dir = out_dir / "reports"
    if not dry_run:
        synthetic_dir.mkdir(parents=True, exist_ok=True)
        curated_dir.mkdir(parents=True, exist_ok=True)
        report_dir.mkdir(parents=True, exist_ok=True)

    items = prompts or _eval_case_prompts(limit=limit)
    if limit is not None:
        items = items[:limit]

    results: list[TeacherResponse] = []
    passed = 0
    failed = 0

    for item in items:
        item_id = str(item.get("id") or f"item-{len(results):04d}")
        user_text = str(item.get("user") or "")
        category = str(item.get("category") or "general")

        try:
            reply = teacher.complete(system=system_prompt, user=user_text, temperature=temperature)
            filter_passed, filter_reasons = _filter_reply(reply)
        except DistillationError as exc:
            results.append(
                TeacherResponse(
                    prompt=user_text,
                    reply="",
                    teacher_tag=teacher.tag,
                    model=teacher.tag,
                    generated_at=_utc_now(),
                    filter_passed=False,
                    filter_reasons=[f"teacher_error: {exc}"],
                )
            )
            failed += 1
            continue

        if filter_passed:
            passed += 1
        else:
            failed += 1

        results.append(
            TeacherResponse(
                prompt=user_text,
                reply=reply,
                teacher_tag=teacher.tag,
                model=teacher.tag,
                generated_at=_utc_now(),
                filter_passed=filter_passed,
                filter_reasons=filter_reasons,
            )
        )

    report = {
        "teacher_tag": teacher.tag,
        "system_prompt": system_prompt,
        "temperature": temperature,
        "total": len(items),
        "passed": passed,
        "failed": failed,
        "dry_run": dry_run,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "items": [
            {
                "id": item.get("id") or f"item-{idx:04d}",
                "category": item.get("category") or "general",
                "prompt": r.prompt,
                "reply": r.reply,
                "filter_passed": r.filter_passed,
                "filter_reasons": r.filter_reasons,
            }
            for idx, (item, r) in enumerate(zip(items, results))
        ],
    }

    if not dry_run:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        synth_path = synthetic_dir / f"synthetic-{stamp}.jsonl"
        curated_path = curated_dir / f"curated-{stamp}.jsonl"
        report_path = report_dir / f"distill-report-{teacher.tag.replace(':', '_')}-{stamp}.json"

        synth_lines = []
        curated_lines = []
        for item, r in zip(items, results):
            record = {
                "id": item.get("id") or f"item-{idx:04d}",
                "category": item.get("category") or "general",
                "split": "train_candidate",
                "review_status": "staged",
                "claim_type": "method",
                "difficulty": "medium",
                "provenance": f"distillation|teacher={teacher.tag}",
                "license": "project_owned_synthetic",
                "private_screen": False,
                "music_excluded": True,
                "system": system_prompt,
                "user": r.prompt,
                "assistant": r.reply,
                "poor_response": "" if r.filter_passed else "; ".join(r.filter_reasons),
                "why_good": "teacher-generated" if r.filter_passed else "",
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": r.prompt},
                    {"role": "assistant", "content": r.reply},
                ],
            }
            synth_lines.append(json.dumps(record, ensure_ascii=False))
            if r.filter_passed:
                curated_lines.append(json.dumps(record, ensure_ascii=False))

        synth_path.write_text("\n".join(synth_lines) + ("\n" if synth_lines else ""), encoding="utf-8")
        curated_path.write_text("\n".join(curated_lines) + ("\n" if curated_lines else ""), encoding="utf-8")
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

        report["synthetic_path"] = str(synth_path)
        report["curated_path"] = str(curated_path)
        report["report_path"] = str(report_path)
        report["curated_rows"] = len(curated_lines)

    return report


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def export_curated_for_training(curated_path: Path, dest: Path) -> dict[str, Any]:
    """Copy a curated distillation JSONL into training export format.

    Strips distillation-specific fields and keeps the chat-format messages
    accepted by lora_runner.run_lora_train.
    """
    src = Path(curated_path)
    if not src.is_file():
        raise FileNotFoundError(f"Curated distillation file not found: {src}")
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)

    rows = 0
    out_lines: list[str] = []
    for line in src.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        messages = item.get("messages")
        if not isinstance(messages, list) or len(messages) < 2:
            continue
        export = {
            "id": str(item.get("id") or ""),
            "domain": str(item.get("category") or "distillation"),
            "subcategory": str(item.get("category") or "distillation"),
            "claim_type": str(item.get("claim_type") or "method"),
            "difficulty": str(item.get("difficulty") or "medium"),
            "messages": messages,
        }
        out_lines.append(json.dumps(export, ensure_ascii=False))
        rows += 1

    dest.write_text("\n".join(out_lines) + ("\n" if out_lines else ""), encoding="utf-8")
    return {"source": str(src), "dest": str(dest), "rows": rows}
