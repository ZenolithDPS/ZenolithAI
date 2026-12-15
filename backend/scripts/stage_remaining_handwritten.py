"""Stage remaining unique hand-written train candidates (CURRICULUM + WAVE2–10).

Governed intake only:
- review_status = staged
- split = train_candidate
- never approved / never trained
- exclude music-creativity-qol
- exclude waves 11–14 (slot clones)
- exclude training_gap
- skip users already in the 283-row pilot
- skip held-out user strings from curriculum+waves 2–10 held-out tuples

Does not mutate the milestones ledger. Does not down-stamp F8 residue.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.training_curriculum import CURRICULUM, HELD_OUT as CURRICULUM_HELD  # noqa: E402
from app.training_wave2 import WAVE2, HELD_WAVE2  # noqa: E402
from app.training_wave3 import WAVE3, HELD_WAVE3  # noqa: E402
from app.training_wave4 import WAVE4, HELD_WAVE4  # noqa: E402
from app.training_wave5 import WAVE5, HELD_WAVE5  # noqa: E402
from app.training_wave6 import WAVE6, HELD_WAVE6  # noqa: E402
from app.training_wave7 import WAVE7, HELD_WAVE7  # noqa: E402
from app.training_wave8 import WAVE8, HELD_WAVE8  # noqa: E402
from app.training_wave9 import WAVE9, HELD_WAVE9  # noqa: E402
from app.training_wave10 import WAVE10, HELD_WAVE10  # noqa: E402

# Reuse pilot helpers
from scripts.stage_corpus_pilot import (  # noqa: E402
    LICENSE,
    MUSIC_CATEGORY,
    SYSTEM,
    claim_type_for,
    difficulty_for,
    duplicate_report,
)

SOURCES: list[tuple[str, list]] = [
    ("backend/app/training_curriculum.py:CURRICULUM", CURRICULUM),
    ("backend/app/training_wave2.py:WAVE2", WAVE2),
    ("backend/app/training_wave3.py:WAVE3", WAVE3),
    ("backend/app/training_wave4.py:WAVE4", WAVE4),
    ("backend/app/training_wave5.py:WAVE5", WAVE5),
    ("backend/app/training_wave6.py:WAVE6", WAVE6),
    ("backend/app/training_wave7.py:WAVE7", WAVE7),
    ("backend/app/training_wave8.py:WAVE8", WAVE8),
    ("backend/app/training_wave9.py:WAVE9", WAVE9),
    ("backend/app/training_wave10.py:WAVE10", WAVE10),
]

HELD_BUNDLES = [
    CURRICULUM_HELD,
    HELD_WAVE2,
    HELD_WAVE3,
    HELD_WAVE4,
    HELD_WAVE5,
    HELD_WAVE6,
    HELD_WAVE7,
    HELD_WAVE8,
    HELD_WAVE9,
    HELD_WAVE10,
]


def _norm(text: str) -> str:
    return str(text or "").strip().casefold()


def held_out_users() -> set[str]:
    users: set[str] = set()
    for bundle in HELD_BUNDLES:
        for row in bundle:
            # tuples are (category, subcategory, user, assistant, poor) or similar
            if isinstance(row, (list, tuple)) and len(row) >= 3:
                users.add(_norm(row[2]))
    return users


def load_pilot_users(pilot_path: Path) -> set[str]:
    users: set[str] = set()
    if not pilot_path.is_file():
        return users
    for line in pilot_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        users.add(_norm(row.get("user")))
    return users


def flatten_remaining(pilot_users: set[str], held_users: set[str]) -> tuple[list[dict], dict]:
    seen: set[str] = set()
    rows: list[dict] = []
    stats = Counter()
    for source_label, bundle in SOURCES:
        for index, item in enumerate(bundle):
            category, subcategory, user, assistant, poor = item
            stats["scanned"] += 1
            if category == MUSIC_CATEGORY:
                stats["excluded_music"] += 1
                continue
            key = _norm(user)
            if not key:
                stats["excluded_empty"] += 1
                continue
            if key in held_users:
                stats["excluded_held_out_leak"] += 1
                continue
            if key in pilot_users:
                stats["excluded_already_pilot"] += 1
                continue
            if key in seen:
                stats["excluded_internal_dup"] += 1
                continue
            seen.add(key)
            rows.append(
                {
                    "source": source_label,
                    "source_index": index,
                    "category": category,
                    "subcategory": subcategory,
                    "user": user,
                    "assistant": assistant,
                    "poor": poor,
                }
            )
            stats["kept"] += 1
    return rows, dict(stats)


def materialize(selected: list[dict], id_prefix: str) -> list[dict]:
    out: list[dict] = []
    for seq, raw in enumerate(selected, start=1):
        category = raw["category"]
        subcategory = raw["subcategory"]
        example_id = f"{id_prefix}-{seq:04d}"
        provenance = (
            f"synthetic_seed|{raw['source']}[{raw['source_index']}]|"
            f"category={category}|subcategory={subcategory}"
        )
        out.append(
            {
                "id": example_id,
                "domain": category,
                "subcategory": subcategory,
                "split": "train_candidate",
                "review_status": "staged",
                "claim_type": claim_type_for(category, subcategory),
                "provenance": provenance,
                "license": LICENSE,
                "difficulty": difficulty_for(category, subcategory),
                "private_screen": False,
                "music_excluded": True,
                "source_type": "synthetic",
                "context": "A local question on this PC, with no personal record attached.",
                "system": SYSTEM,
                "user": raw["user"],
                "assistant": raw["assistant"],
                "why_good": (
                    "The reply answers this question, keeps the label rules, "
                    "and does not claim an unmeasured size or score."
                ),
                "poor_response": raw["poor"],
                "risk_level": "low",
            }
        )
    return out


def main() -> None:
    pilot_path = ROOT / "data" / "corpus" / "staged" / "pilot-hw2to10-train-candidate.jsonl"
    out_dir = ROOT / "data" / "zenolith-training-readiness" / "staged-intake"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "remaining-hw2to10-train-candidate.jsonl"
    summary_path = out_dir / "remaining-hw2to10-summary.json"

    pilot_users = load_pilot_users(pilot_path)
    held_users = held_out_users()
    selected, intake_stats = flatten_remaining(pilot_users, held_users)
    staged = materialize(selected, "zenolith-stage-hw2to10-remain")
    with out_path.open("w", encoding="utf-8", newline="\n") as fh:
        for row in staged:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    # Combined unique staged pool report (pilot + remaining) without rewriting pilot
    combined_users = set(pilot_users)
    combined_users.update(_norm(r["user"]) for r in staged)
    held_overlap = combined_users & held_users

    summary = {
        "path": str(out_path),
        "total_staged_this_batch": len(staged),
        "review_status": "staged",
        "approved": 0,
        "trained": 0,
        "by_domain": dict(Counter(r["domain"] for r in staged)),
        "by_claim_type": dict(Counter(r["claim_type"] for r in staged)),
        "by_difficulty": dict(Counter(r["difficulty"] for r in staged)),
        "duplicate_checks": duplicate_report(staged),
        "intake_filter_stats": intake_stats,
        "pilot_rows_referenced": len(pilot_users),
        "combined_unique_users_pilot_plus_remaining": len(combined_users),
        "held_out_user_overlap_combined": len(held_overlap),
        "music_included": False,
        "waves_11_14_included": False,
        "training_gap_included": False,
        "ledger_mutated": False,
        "f8_downstamp_applied": False,
        "governed_approved_hq": 0,
        "note": (
            "Ledger approved_training_examples=3831 remains F8 auto-stamp residue; "
            "not counted as Daelia-approved HQ."
        ),
    }
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
