"""Stage the governed-corpus pilot JSONL from hand-written curriculum + waves 2–10.

Staging only: every row review_status=staged, split=train_candidate.
Does not train, approve, import ledgers, or touch held-out source modules.
Excludes music-creativity-qol, waves 11–14, training_gap, vault, skills/local-music.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

# backend/ on sys.path when run as script
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.training_curriculum import CURRICULUM  # noqa: E402
from app.training_wave2 import WAVE2  # noqa: E402
from app.training_wave3 import WAVE3  # noqa: E402
from app.training_wave4 import WAVE4  # noqa: E402
from app.training_wave5 import WAVE5  # noqa: E402
from app.training_wave6 import WAVE6  # noqa: E402
from app.training_wave7 import WAVE7  # noqa: E402
from app.training_wave8 import WAVE8  # noqa: E402
from app.training_wave9 import WAVE9  # noqa: E402
from app.training_wave10 import WAVE10  # noqa: E402

LICENSE = "project_owned_synthetic"
SYSTEM = (
    "You are Zenolith on this PC. Separate fact, inference, and belief. "
    "Do not invent a measured parameter count."
)

# Schema-card cut (train_candidate only). Order = preference when taking a prefix.
PILOT_TARGETS: list[tuple[str, int]] = [
    ("technical-coding", 40),
    ("study-reasoning", 40),
    ("general-conversation", 25),
    ("emotional-social", 25),
    ("psychology", 38),
    ("neuroai", 34),
    ("political-neutrality", 27),
    ("theology-religious-studies", 27),
    ("occult", 27),
]

MUSIC_CATEGORY = "music-creativity-qol"

# Source bundles in curriculum-first order (hand-written train only).
SOURCES: list[tuple[str, list[tuple[str, str, str, str, str]]]] = [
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


def claim_type_for(category: str, subcategory: str) -> str:
    if category == "theology-religious-studies":
        return "fiction"
    if category == "occult":
        # Schema card: belief | fiction only (never proven fact). Subcategory keeps symbolic/historical/belief-based.
        return "belief"
    if category == "political-neutrality":
        return "neutrality_drill"
    if category in {"technical-coding", "study-reasoning", "neuroai"}:
        return "method" if category == "technical-coding" else "fact"
    # conversation / emotional / psychology drills teach reply method
    return "method"


def difficulty_for(category: str, subcategory: str) -> str:
    """Provisional labels — source tuples have no difficulty. Documented in the pilot report."""
    folded = subcategory.casefold()
    if any(token in folded for token in ("limits", "held", "disagreement", "regression")):
        return "hard"
    if any(token in folded for token in ("clarity", "cells", "signals", "listening", "naming")):
        return "easy"
    return "medium"


def flatten_handwritten_train() -> list[dict]:
    rows: list[dict] = []
    for source_label, bundle in SOURCES:
        for index, (category, subcategory, user, assistant, poor) in enumerate(bundle):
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
    return rows


def select_pilot(all_rows: list[dict]) -> list[dict]:
    by_cat: dict[str, list[dict]] = {}
    for row in all_rows:
        cat = row["category"]
        if cat == MUSIC_CATEGORY:
            continue
        by_cat.setdefault(cat, []).append(row)

    selected: list[dict] = []
    for domain, target in PILOT_TARGETS:
        pool = by_cat.get(domain, [])
        if len(pool) < target:
            raise SystemExit(f"Not enough rows for {domain}: have {len(pool)}, need {target}")
        selected.extend(pool[:target])
    return selected


def materialize(selected: list[dict]) -> list[dict]:
    out: list[dict] = []
    for seq, raw in enumerate(selected, start=1):
        category = raw["category"]
        subcategory = raw["subcategory"]
        example_id = f"zenolith-pilot-hw2to10-{seq:04d}"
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


def duplicate_report(rows: list[dict]) -> dict:
    ids = [r["id"] for r in rows]
    users = [r["user"] for r in rows]
    id_dupes = [i for i, c in Counter(ids).items() if c > 1]
    user_dupes = [u for u, c in Counter(users).items() if c > 1]
    # Near-dupes: same user text across domains should not happen
    return {
        "row_count": len(rows),
        "unique_ids": len(set(ids)),
        "unique_users": len(set(users)),
        "duplicate_ids": id_dupes,
        "duplicate_users": user_dupes,
        "music_rows": sum(1 for r in rows if r["domain"] == MUSIC_CATEGORY or r.get("music_excluded") is not True),
        "non_staged": sum(1 for r in rows if r["review_status"] != "staged"),
        "non_train_candidate": sum(1 for r in rows if r["split"] != "train_candidate"),
        "approved_or_trained": sum(
            1 for r in rows if r["review_status"] in {"approved", "trained"} or r.get("trained") is True
        ),
    }


def main() -> None:
    all_rows = flatten_handwritten_train()
    selected = select_pilot(all_rows)
    staged = materialize(selected)
    out_dir = ROOT / "data" / "corpus" / "staged"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "pilot-hw2to10-train-candidate.jsonl"
    with out_path.open("w", encoding="utf-8", newline="\n") as fh:
        for row in staged:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    by_domain = Counter(r["domain"] for r in staged)
    by_claim = Counter(r["claim_type"] for r in staged)
    by_diff = Counter(r["difficulty"] for r in staged)
    dupes = duplicate_report(staged)

    summary = {
        "path": str(out_path),
        "total": len(staged),
        "by_domain": dict(by_domain),
        "by_claim_type": dict(by_claim),
        "by_difficulty": dict(by_diff),
        "duplicate_checks": dupes,
        "held_out_included": False,
        "waves_11_14_included": False,
        "training_gap_included": False,
        "music_included": False,
    }
    summary_path = out_dir / "pilot-hw2to10-summary.json"
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
