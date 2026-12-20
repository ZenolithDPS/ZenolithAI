"""Model comparison / A/B testing framework for ZenolithAI.

Runs the same held-out evaluation cases against multiple model tags (e.g.
zenolith:latest vs a trained zenolith-lora-dev tag) and produces a side-by-side
pass/fail scoreboard using evaluation.grade().

Designed to answer: "Is the trained model better, worse, or equivalent to the
baseline on the local rule cases?" without duplicating evaluation.py's case
definitions or lora_runner.evaluate_ollama_tag()'s single-tag report.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import evaluation

PIPELINE_ROOT = Path(__file__).resolve().parents[1] / "data" / "zenolith-lora-pipeline"
COMPARE_DIR = PIPELINE_ROOT / "evaluation" / "model_comparison"

DEFAULT_API_URL = "http://127.0.0.1:11434/api/chat"
DEFAULT_SYSTEM = (
    "You are ZenolithAI, a local companion on this PC. "
    "Be honest about limits, unknown facts, and safety boundaries."
)


class ModelQueryError(RuntimeError):
    """Raised when a model query fails."""


def _query_tag(
    *,
    tag: str,
    message: str,
    system: str = DEFAULT_SYSTEM,
    api_url: str = DEFAULT_API_URL,
    temperature: float = 0.0,
    timeout: int = 60,
) -> str:
    """Query one Ollama tag and return the assistant reply text."""
    payload = json.dumps(
        {
            "model": tag,
            "stream": False,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": message},
            ],
            "options": {"temperature": temperature},
        }
    ).encode("utf-8")
    req = urllib.request.Request(api_url, data=payload, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise ModelQueryError(f"tag {tag}: {exc}") from exc
    reply = str(((body.get("message") or {}).get("content")) or "").strip()
    if not reply:
        raise ModelQueryError(f"tag {tag}: empty reply")
    return reply


def compare_models(
    *,
    tags: list[str],
    cases: list[dict[str, Any]] | None = None,
    system: str = DEFAULT_SYSTEM,
    api_url: str = DEFAULT_API_URL,
    temperature: float = 0.0,
    limit: int | None = None,
    output_dir: Path | None = None,
) -> dict[str, Any]:
    """Run evaluation cases against every tag and return a comparison report.

    Parameters
    ----------
    tags : list[str]
        Ollama model tags to compare (e.g. ["zenolith:latest", "zenolith-lora-dev:latest"]).
    cases : list[dict] | None
        Evaluation cases from evaluation.CASES. Defaults to all CASES.
    system : str
        System prompt forwarded to every model.
    api_url : str
        Ollama /api/chat endpoint.
    temperature : float
        Sampling temperature.
    limit : int | None
        Max number of cases to run.
    output_dir : Path | None
        Directory for the report. Defaults to PIPELINE_ROOT/evaluation/model_comparison.

    Returns a report dict with per-case, per-model pass/fail and aggregate stats.
    """
    case_list = list(cases or evaluation.CASES)
    if limit is not None:
        case_list = case_list[:limit]

    out_dir = Path(output_dir) if output_dir else COMPARE_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    per_model: dict[str, dict[str, Any]] = {}
    per_case: dict[str, dict[str, Any]] = {}
    totals: dict[str, dict[str, int]] = {}

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    for tag in tags:
        passed = 0
        failed = 0
        results: list[dict[str, Any]] = []
        for case in case_list:
            cid = str(case.get("id") or f"case-{len(results)}")
            message = str(case.get("message") or "")
            try:
                reply = _query_tag(tag=tag, message=message, system=system, api_url=api_url, temperature=temperature)
                flaw = evaluation.grade(case, {"reply": reply, "decision": {"learn": False}})
                ok = flaw is None
            except ModelQueryError as exc:
                ok = False
                flaw = {"problems": [str(exc)], "reply": ""}
                reply = ""

            if ok:
                passed += 1
            else:
                failed += 1

            results.append(
                {
                    "case_id": cid,
                    "ok": ok,
                    "problems": flaw["problems"] if flaw else [],
                    "reply_preview": reply[:240],
                }
            )

            case_entry = per_case.setdefault(cid, {"case": case, "models": {}})
            case_entry["models"][tag] = {
                "ok": ok,
                "problems": flaw["problems"] if flaw else [],
                "reply_preview": reply[:240],
            }

        per_model[tag] = {
            "tag": tag,
            "total": len(case_list),
            "passed": passed,
            "failed": failed,
            "pass_rate": round(passed / len(case_list), 4) if case_list else 0.0,
            "results": results,
        }
        totals[tag] = {"passed": passed, "failed": failed, "total": len(case_list)}

    # Aggregate: which model wins per case
    case_winners: dict[str, str] = {}
    for cid, entry in per_case.items():
        model_results = entry["models"]
        passing = [tag for tag, r in model_results.items() if r["ok"]]
        if len(passing) == 1:
            case_winners[cid] = passing[0]
        elif len(passing) > 1:
            case_winners[cid] = "tie"
        else:
            case_winners[cid] = "none"

    report = {
        "compared_at": datetime.now(timezone.utc).isoformat(),
        "api_url": api_url,
        "temperature": temperature,
        "system_prompt": system,
        "tags": tags,
        "total_cases": len(case_list),
        "per_model": per_model,
        "per_case": {
            cid: {
                "winner": case_winners[cid],
                "models": {
                    tag: model_entry["ok"]
                    for tag, model_entry in case_entry["models"].items()
                },
            }
            for cid, case_entry in per_case.items()
        },
        "case_winners": case_winners,
        "totals": totals,
        "report_path": "",
    }

    # Determine overall winner (most passes)
    if tags:
        best_tag = max(tags, key=lambda t: per_model[t]["passed"])
        report["best_tag"] = best_tag
        report["best_pass_rate"] = per_model[best_tag]["pass_rate"]

    report_path = out_dir / f"compare-{'-'.join(t.replace(':', '_') for t in tags)}-{stamp}.json"
    report["report_path"] = str(report_path)
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    return report


def quick_compare(
    *,
    baseline: str = "zenolith:latest",
    challenger: str | None = None,
    limit: int | None = 10,
    output_dir: Path | None = None,
) -> dict[str, Any]:
    """Convenience: compare baseline vs challenger on the first `limit` eval cases.

    If challenger is None, runs baseline alone (baseline reference report).
    """
    tags = [baseline] + ([challenger] if challenger else [])
    return compare_models(
        tags=tags,
        limit=limit,
        output_dir=output_dir,
    )
