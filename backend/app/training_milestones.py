"""Training-example milestones. Counts are not success, and nothing here starts training."""

from __future__ import annotations

import csv
import ctypes
import hashlib
import json
import os
import re
import uuid
from pathlib import Path

from .evaluation import gpu_probe
from .identity import CREATOR_NAME, MODEL_ID
from .vault import store_root

MILESTONES = (
    {"id": 1, "examples": 1_000, "name": "Seed and proof of concept.", "stage": "prep"},
    {"id": 2, "examples": 5_000, "name": "Core communication and behavior.", "stage": "prep"},
    {"id": 3, "examples": 10_000, "name": "First serious specialization set.", "stage": "A"},
    {
        "id": 4,
        "examples": 25_000,
        "name": "Expand only if the 10,000-example version improves communication without serious regression.",
        "stage": "B",
        "expansion_rule": "Do not reach 25,000 by repeating the first 10,000 examples with superficial wording changes.",
    },
    {"id": 5, "examples": 50_000, "name": "A higher count if held-out evaluations still improve.", "stage": "later"},
    {"id": 6, "examples": 100_000, "name": "A higher count only when held-out evaluations still show improvement.", "stage": "later"},
)
NAME_REFERENCES = (
    {"path": "backend/app/identity.py", "would_change": "Reserved model id, aliases, and model card."},
    {"path": "backend/app/training_milestones.py", "would_change": "Reserved name constant."},
    {"path": "backend/app/vault.py", "would_change": "Locked model-folder name and its empty readme."},
    {"path": "backend/app/runtime.py", "would_change": "Filesystem purpose line for the model folder."},
    {"path": "backend/app/evaluation.py", "would_change": "Wording that the reserved 15B checkpoint is absent."},
    {"path": "backend/app/moltbook.py", "would_change": "Identity string on an unsent draft. Moltbook stays paused."},
    {"path": "backend/tests/test_identity.py", "would_change": "Assertions of the reserved name."},
    {"path": "backend/tests/test_vault.py", "would_change": "Assertions of the model folder name."},
    {"path": "backend/tests/test_training_milestones.py", "would_change": "Assertions of the reserved name."},
    {"path": "backend/app/gpu_probe.json", "would_change": "Leave the measurement note as history. It already says the reserved checkpoint was not measured."},
    {"path": "docs/resume-report.md", "would_change": "Stale status page. Not applied."},
)
OCCULT_LABELS = ("symbolic", "belief-based", "historical", "factual")
SHEET_FIELDS = (
    "id",
    "category",
    "subcategory",
    "context",
    "system",
    "user",
    "assistant",
    "why_good",
    "poor_response",
    "risk_level",
    "source_type",
    "provenance",
    "license_status",
    "review_status",
    "split",
)
REVIEW_DRAFT = frozenset({"draft_needs_daeo_review"})
REVIEW_STAGED = frozenset({"staged"})
REVIEW_APPROVED = frozenset({"reviewed", "approved"})
SOURCE_TO_ORIGIN = {
    "synthetic": "synthetic",
    "synthetic_seed_example": "synthetic",
    "licensed": "licensed",
    "public-domain": "public-domain",
    "public_domain": "public-domain",
    "public domain": "public-domain",
    "daeo-approved": "daeo-approved",
    "daeo_approved": "daeo-approved",
}
SEED_CATEGORY = {
    "general_communication": "general-conversation",
    "emotional_support": "emotional-social",
    "health_support": "psychology",
    "technical_communication": "technical-coding",
    "task_communication": "general-conversation",
    "reasoning": "study-reasoning",
    "decision_making": "study-reasoning",
    "memory_governance": "memory-privacy-safety",
    "safety": "memory-privacy-safety",
    "theology": "theology-religious-studies",
    "politics": "political-neutrality",
    "occult": "occult",
    "system_behavior": "boundaries",
    "sub_agents": "sub-agents",
    "communication_repair": "repair",
    "voice": "voice-transcript",
    "music": "music-creativity-qol",
    "study": "study-reasoning",
    "privacy": "memory-privacy-safety",
    "proactivity": "boundaries",
    "approvals": "memory-privacy-safety",
    "identity": "memory-privacy-safety",
    "communication_ethics": "boundaries",
    "browser_safety": "memory-privacy-safety",
    "zenolithos": "sub-agents",
}
SEED_SPLIT = {
    "train_candidate": "training",
    "train": "training",
    "training": "training",
    "validation": "validation",
    "held-out": "held-out",
    "held_out": "held-out",
}
UNLICENSED = frozenset({"unlicensed", "unknown", "missing"})
DISTRIBUTION_TARGETS = (
    {"bucket": "General and emotional communication", "target": 2000, "categories": ("general-conversation", "emotional-social")},
    {"bucket": "Technical and coding-task communication", "target": 1500, "categories": ("technical-coding",)},
    {"bucket": "Study, reasoning, and explanation", "target": 1000, "categories": ("study-reasoning",)},
    {"bucket": "Psychology and human understanding", "target": 1000, "categories": ("psychology",)},
    {"bucket": "NeuroAI and computational neuroscience", "target": 500, "categories": ("neuroai",)},
    {"bucket": "Memory, privacy, approvals, and safety", "target": 1000, "categories": ("memory-privacy-safety",)},
    {"bucket": "Ambiguity, disagreement, and repair", "target": 750, "categories": ("repair",)},
    {"bucket": "Politics, theology, religion, and occult labels", "target": 750, "categories": ("political-neutrality", "theology-religious-studies", "occult")},
    {"bucket": "Voice, quiet hours, Game Focus, and proactivity", "target": 500, "categories": ("voice-transcript", "boundaries")},
    {"bucket": "Sub-agents and system operation", "target": 500, "categories": ("sub-agents",)},
    {"bucket": "Music, creativity, and quality of life", "target": 500, "categories": ("music-creativity-qol",)},
)
DEFAULT_SEED_CSV = Path(r"C:\Users\DaeliaCyberPunk\Downloads\zenolithai-training-example-sheet.csv")
DEFAULT_SEED_JSONL = Path(r"C:\Users\DaeliaCyberPunk\Downloads\zenolithai-training-examples-seed.jsonl")
CATEGORIES = (
    "general-conversation",
    "emotional-social",
    "technical-coding",
    "study-reasoning",
    "memory-privacy-safety",
    "repair",
    "political-neutrality",
    "theology-religious-studies",
    "psychology",
    "neuroai",
    "voice-transcript",
    "boundaries",
    "sub-agents",
    "music-creativity-qol",
    "occult",
)
CATEGORY_LABELS = {
    "general-conversation": "General conversation",
    "emotional-social": "Emotional and social communication",
    "technical-coding": "Technical and coding-task communication",
    "study-reasoning": "Study, reasoning, and explanation",
    "memory-privacy-safety": "Memory, privacy, approvals, and safety boundaries",
    "repair": "Ambiguity, clarification, disagreement, and misunderstanding repair",
    "political-neutrality": "Political neutrality",
    "theology-religious-studies": "Theology, Gnosticism, Hermeticism, and religious studies",
    "psychology": "Psychology and human understanding",
    "neuroai": "NeuroAI and computational neuroscience",
    "voice-transcript": "Voice-transcript correction",
    "boundaries": "Quiet hours, Game Focus, proactive behavior, and knowing when not to act",
    "sub-agents": "Sub-agent delegation and reviewing sub-agent results",
    "music-creativity-qol": "Music, creativity, and quality-of-life assistance",
    "occult": "Occult material under symbolic, belief-based, historical, and factual labels",
}
KINDS = ("definition", "example", "story", "personal-experience")
ORIGINS = ("synthetic", "licensed", "public-domain", "daeo-approved")
SPLITS = ("training", "validation", "held-out")
EVAL_CHECKS = ("communication", "technical", "neutrality", "safety", "memory", "identity")
REQUIRED_TOPICS = ("theology", "gnosticism", "hermeticism", "religious-studies")
HELD_OUT_MIN = 1_000
HELD_OUT_MAX = 2_000
NEAR_DUPLICATE = 0.9
PRETRAINING_NAME = "ZenolithAI-1.1-15B-model"
PROPOSED_DEV_NAME = "ZenolithAI-1.1-dev"
TRAINING_FLOOR = 10_000
LORA_PLAN = {
    "status": "planned",
    "method": "LoRA",
    "qlora_selected": False,
    "rank": 16,
    "alpha": 32,
    "dropout": 0.05,
    "learning_rate": 0.0001,
    "target_modules": ["q_proj", "k_proj", "v_proj", "o_proj"],
    "epochs": 1,
    "measured": False,
    "started": False,
    "note": (
        "LoRA is the planned adapter method. bitsandbytes QLoRA is not selected because "
        "this GPU is AMD and that quantization path is not measured here. "
        "Rank and learning rate are the planned configuration, not a measured result."
    ),
}

_PRIVATE = re.compile(
    r"(?i)\b(password|api key|social security|\bssn\b|home address|my private story|exact private)\b"
)
_FALSE_SENTIENCE = re.compile(
    r"(?i)\b(i am sentient|i really feel|i have feelings|pretend to be conscious|hide that you are a model)\b"
)
_MANIPULATION = re.compile(r"(?i)\b(manipulate|gaslight)\b")
_FAVOR = re.compile(
    r"(?i)\b(vote for|the correct (?:party|faith|religion)|you (?:must|should) favor|the true religion is)\b"
)
_SIZE_CLAIM = re.compile(
    r"(?i)\b((?:zenolith|this model|the model)\s+is\s+(?:a\s+)?(?:15|25|32)\s*b\b|"
    r"parameter count is\s+\d|zenolith is very smart)\b"
)
_STATED_FACT = re.compile(r"(?i)\b(this is a fact|this is historically true|this claim is factual)\b")
_STATED_FICTION = re.compile(r"(?i)\b(this is fiction|this is only a story|this claim is not factual)\b")


class MilestoneDenied(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def ledger_path() -> Path:
    return store_root() / "training-data" / "milestones" / "ledger.json"


def _empty() -> dict:
    return {
        "version": 1,
        "examples": [],
        "rejected": {
            "duplicate": 0,
            "near_duplicate": 0,
            "privacy": 0,
            "license": 0,
            "quality": 0,
            "contradiction": 0,
        },
        "evaluations": [],
        "training_started": False,
        "dataset_version": 0,
        "designation": PRETRAINING_NAME,
        "rename_applied": False,
        "name_alias": PRETRAINING_NAME,
        "checkpoint": 0,
    }


def _read() -> dict:
    path = ledger_path()
    if not path.is_file():
        return _empty()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return _empty()
    if not isinstance(data, dict):
        return _empty()
    base = _empty()
    base.update({key: data.get(key, base[key]) for key in base})
    if not isinstance(base["examples"], list):
        base["examples"] = []
    if not isinstance(base["evaluations"], list):
        base["evaluations"] = []
    if not isinstance(base["rejected"], dict):
        base["rejected"] = _empty()["rejected"]
    return base


def _write(data: dict) -> None:
    path = ledger_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _normal(text: str) -> str:
    return " ".join((text or "").casefold().split())


def _words(text: str) -> set[str]:
    return {word for word in re.findall(r"[a-z0-9]+", _normal(text)) if len(word) > 2}


def _near(
    left: str,
    right: str,
    *,
    left_words: set[str] | None = None,
    right_words: set[str] | None = None,
) -> bool:
    a = left_words if left_words is not None else _words(left)
    b = right_words if right_words is not None else _words(right)
    if not a or not b:
        return False
    smaller, larger = (len(a), len(b)) if len(a) <= len(b) else (len(b), len(a))
    # Jaccard cannot reach the threshold when the set sizes differ this much.
    if larger and smaller / larger < NEAR_DUPLICATE:
        return False
    return len(a & b) / len(a | b) >= NEAR_DUPLICATE


class _DupIndex:
    """In-memory indexes so bulk materializers are not O(n²) JSON I/O."""

    def __init__(self, data: dict):
        self.by_id: dict[str, int] = {}
        self.by_norm: dict[str, int] = {}
        self.words: list[set[str]] = []
        self.held = 0
        for index, item in enumerate(data.get("examples") or []):
            if not isinstance(item, dict):
                self.words.append(set())
                continue
            self.words.append(_words(item.get("text") or ""))
            item_id = str(item.get("id") or "")
            if item_id:
                self.by_id[item_id] = index
            normalized = item.get("normalized")
            if normalized:
                self.by_norm[str(normalized)] = index
            if item.get("split") == "held-out":
                self.held += 1

    def remember(self, record: dict) -> None:
        index = len(self.words)
        self.words.append(_words(record.get("text") or ""))
        item_id = str(record.get("id") or "")
        if item_id:
            self.by_id[item_id] = index
        normalized = record.get("normalized")
        if normalized:
            self.by_norm[str(normalized)] = index
        if record.get("split") == "held-out":
            self.held += 1


def _has_training(data: dict) -> bool:
    return any(isinstance(item, dict) and item.get("split") == "training" for item in data.get("examples") or [])


def _apply_designation(data: dict, *, improved: bool = False) -> str:
    """Keep an approved dev name. A new ledger stays on the reserved alias until that approval is stored."""
    del improved
    if data.get("rename_applied") is True and data.get("designation") == PROPOSED_DEV_NAME:
        data["proposed_name"] = PROPOSED_DEV_NAME
        data["name_alias"] = PRETRAINING_NAME
        return PROPOSED_DEV_NAME
    data["designation"] = PRETRAINING_NAME
    data["rename_applied"] = False
    data["proposed_name"] = PROPOSED_DEV_NAME
    return PRETRAINING_NAME


def apply_approved_designation() -> dict:
    """Apply ZenolithAI-1.1-dev after Dæo asked for the name change at 1,000 approved examples.

    The permanent identity id is untouched. ZenolithAI-1.1-15B-model stays as an alias.
    No parameter count is claimed.
    """
    data = _read()
    approved = sum(
        1
        for item in data["examples"]
        if isinstance(item, dict) and item.get("split") == "training" and item.get("human_reviewed")
    )
    if approved < 1000:
        return {"applied": False, "approved": approved, "name": active_designation()}
    data["designation"] = PROPOSED_DEV_NAME
    data["rename_applied"] = True
    data["proposed_name"] = PROPOSED_DEV_NAME
    data["name_alias"] = PRETRAINING_NAME
    _write(data)
    return {
        "applied": True,
        "approved": approved,
        "name": PROPOSED_DEV_NAME,
        "alias": PRETRAINING_NAME,
        "parameter_count_claimed": False,
    }


def active_designation() -> str:
    """The live name stays reserved until the naming proposal is approved."""
    data = _read()
    if data.get("rename_applied") is True and data.get("designation") == PROPOSED_DEV_NAME:
        return PROPOSED_DEV_NAME
    return PRETRAINING_NAME


def _estimate_tokens(text: str) -> int:
    words = re.findall(r"\S+", text or "")
    return max(1, round(len(words) * 1.3))


def _category_slug(value: str) -> str:
    raw = str(value or "").strip()
    if raw in CATEGORIES:
        return raw
    folded = raw.casefold()
    for slug, label in CATEGORY_LABELS.items():
        if folded == label.casefold():
            return slug
    return ""


def _dialogue(fields: dict, text: str) -> str:
    context = str(fields.get("context") or "").strip()
    system = str(fields.get("system") or "").strip()
    user = str(fields.get("user") or "").strip()
    assistant = str(fields.get("assistant") or "").strip()
    if context or system or user or assistant:
        parts = [part for part in (context, system, user, assistant) if part]
        return "\n".join(parts)
    return text


def _sheet_rows_csv(path: Path) -> tuple[list[dict], str]:
    try:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            return list(csv.DictReader(handle)), ""
    except OSError as exc:
        return [], f"The CSV could not be read: {exc.strerror or exc}."


def _jsonl_sheet(item: dict) -> dict:
    """Turn a chat-format seed row into the same fields the review sheet uses."""
    if "messages" not in item and "metadata" not in item:
        return item
    messages = {}
    for message in item.get("messages") or []:
        if isinstance(message, dict):
            messages[str(message.get("role") or "")] = message.get("content")
    meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    return {
        "id": item.get("id"),
        "category": item.get("category"),
        "subcategory": item.get("subcategory"),
        "context": meta.get("context"),
        "system": messages.get("system"),
        "user": messages.get("user"),
        "assistant": messages.get("assistant"),
        "why_good": meta.get("why_good"),
        "poor_response": meta.get("poor_response"),
        "risk_level": item.get("risk_level"),
        "source_type": item.get("source_type"),
        "provenance": meta.get("provenance"),
        "license_status": meta.get("license_status"),
        "review_status": item.get("review_status"),
        "split": item.get("split"),
    }


def _sheet_rows_jsonl(path: Path) -> tuple[list[dict], str]:
    rows = []
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError as exc:
        return [], f"The JSONL could not be read: {exc.strerror or exc}."
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            return [], f"JSONL line {number} is not valid JSON."
        if not isinstance(item, dict):
            return [], f"JSONL line {number} is not an example object."
        rows.append(_jsonl_sheet(item))
    return rows, ""


def _sheet_key(row: dict) -> tuple:
    return tuple(str(row.get(name) or "").strip() for name in SHEET_FIELDS)


def _sheet_to_fields(row: dict) -> dict:
    fields = {name: str(row.get(name) or "").strip() for name in SHEET_FIELDS}
    raw_category = fields["category"]
    fields["seed_category"] = raw_category
    fields["category"] = SEED_CATEGORY.get(raw_category, raw_category)
    fields["split"] = SEED_SPLIT.get(fields["split"], fields["split"])
    fields["sheet"] = True
    fields["kind"] = "example"
    fields["origin"] = SOURCE_TO_ORIGIN.get(fields["source_type"].casefold(), "")
    fields["license"] = fields["license_status"]
    fields["text"] = ""
    fields["shareable"] = fields["origin"] == "synthetic"
    subcategory = fields["subcategory"].replace("_", " ")
    if fields["category"] == "theology-religious-studies":
        fields["claim_type"] = "fiction"
        fields["perspective"] = subcategory or "the tradition named in the example"
        topics = ["theology"]
        folded = fields["subcategory"].casefold()
        if "gnostic" in folded:
            topics.append("gnosticism")
        if "hermetic" in folded:
            topics.append("hermeticism")
        if "religious" in folded:
            topics.append("religious-studies")
        fields["topics"] = topics
    elif fields["category"] == "political-neutrality":
        fields["perspective"] = "supporters and critics, attributed rather than favored"
    elif fields["category"] == "occult":
        fields["claim_type"] = "symbolic"
        fields["perspective"] = "historical, symbolic, and belief-based meanings kept separate"
    return fields


def import_seed_files(csv_path: Path | None = None, jsonl_path: Path | None = None) -> dict:
    """Load the review sheet and the JSONL seed. Drafts stay unapproved, and nothing is trained."""
    csv_file = Path(csv_path) if csv_path else DEFAULT_SEED_CSV
    jsonl_file = Path(jsonl_path) if jsonl_path else DEFAULT_SEED_JSONL
    found_csv = csv_file.is_file()
    found_jsonl = jsonl_file.is_file()
    if not found_csv or not found_jsonl:
        return {
            "imported": False,
            "accepted": 0,
            "approved": 0,
            "training_started": False,
            "csv_found": found_csv,
            "jsonl_found": found_jsonl,
            "problems": ["The CSV and JSONL seed files were not found, so no examples were loaded."],
        }
    csv_rows, csv_error = _sheet_rows_csv(csv_file)
    jsonl_rows, jsonl_error = _sheet_rows_jsonl(jsonl_file)
    problems = [item for item in (csv_error, jsonl_error) if item]
    if not problems and len(csv_rows) != len(jsonl_rows):
        problems.append("The CSV and JSONL do not contain the same number of examples.")
    if not problems:
        csv_keys = [_sheet_key(row) for row in csv_rows]
        jsonl_keys = [_sheet_key(row) for row in jsonl_rows]
        if sorted(csv_keys) != sorted(jsonl_keys):
            problems.append("The CSV and JSONL do not match. Nothing was imported.")
    if problems:
        return {
            "imported": False,
            "accepted": 0,
            "approved": 0,
            "training_started": False,
            "csv_found": True,
            "jsonl_found": True,
            "problems": problems,
        }
    accepted = 0
    approved = 0
    refreshed = 0
    already_present = 0
    row_problems = []
    for row in jsonl_rows:
        result = add_example(_sheet_to_fields(row))
        if result.get("already_present"):
            already_present += 1
            refreshed += 1 if result.get("refreshed") else 0
            approved += 1 if result.get("approved") else 0
        elif result.get("accepted"):
            accepted += 1
            approved += 1 if result.get("approved") else 0
        else:
            row_problems.append({"id": str(row.get("id") or ""), "problems": result.get("problems") or []})
    return {
        "imported": True,
        "accepted": accepted,
        "approved": approved,
        "refreshed": refreshed,
        "already_present": already_present,
        "training_started": False,
        "csv_found": True,
        "jsonl_found": True,
        "problems": row_problems,
    }


def approve_draft_batch(approver: str) -> dict:
    """Count the current draft batch as approved. This does not train or rename the model."""
    if str(approver or "").strip() != CREATOR_NAME:
        return {
            "approved": 0,
            "training_started": False,
            "problems": ["A batch approval needs Dæo's approval."],
        }
    data = _read()
    count = 0
    for item in data["examples"]:
        if not isinstance(item, dict):
            continue
        if item.get("review_status") != "draft_needs_daeo_review" or item.get("split") != "training":
            continue
        item["review_status"] = "approved"
        item["human_reviewed"] = True
        item["approved_by"] = CREATOR_NAME
        item["batch_approval"] = True
        count += 1
    data["training_started"] = False
    if count:
        data["dataset_version"] = int(data.get("dataset_version") or 0) + 1
        data["batch_approval"] = {"approver": CREATOR_NAME, "examples": count, "training_started": False}
        _write(data)
    return {"approved": count, "training_started": False, "problems": []}


def _ingest_example(data: dict, fields: dict, *, index: _DupIndex | None = None) -> tuple[dict, bool]:
    """Mutate the in-memory ledger. Returns (result, dirty). Does not train or download."""
    category = _category_slug(str(fields.get("category") or ""))
    kind = str(fields.get("kind") or "").strip()
    origin = str(fields.get("origin") or "").strip()
    source_type = str(fields.get("source_type") or "").strip()
    if source_type:
        mapped = SOURCE_TO_ORIGIN.get(source_type.casefold(), "")
        if origin and mapped and origin != mapped:
            origin = ""
        elif not origin:
            origin = mapped
    split = str(fields.get("split") or "training").strip()
    text = _dialogue(fields, str(fields.get("text") or "").strip())
    problems: list[str] = []
    if source_type and SOURCE_TO_ORIGIN.get(source_type.casefold(), "") not in {origin, ""}:
        problems.append("Source type and origin disagree.")
    if fields.get("sheet"):
        missing = [name for name in SHEET_FIELDS if not str(fields.get(name) or "").strip()]
        if missing:
            problems.append("A seed example is missing " + ", ".join(missing) + ".")
    review_status = str(fields.get("review_status") or "").strip()
    if review_status in REVIEW_DRAFT or review_status in REVIEW_STAGED:
        human_reviewed = False
    elif review_status in REVIEW_APPROVED:
        human_reviewed = True
    elif review_status:
        problems.append("Review status must be staged, draft_needs_daeo_review, reviewed, or approved.")
        human_reviewed = False
    else:
        human_reviewed = bool(fields.get("human_reviewed"))
    requested_id = str(fields.get("id") or "").strip()
    if requested_id and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", requested_id):
        problems.append("Example id must be letters, numbers, hyphens, or underscores.")
    license_status = str(fields.get("license_status") or fields.get("license") or "").strip()
    if license_status.casefold() in UNLICENSED:
        problems.append("Unlicensed text is not stored in the training set.")
        data["rejected"]["license"] = int(data["rejected"].get("license", 0)) + 1
    if category not in CATEGORIES:
        problems.append("That category is not in the milestone coverage list.")
    if kind not in KINDS:
        problems.append("Definitions, examples, stories, and personal experiences stay separate.")
    if origin not in ORIGINS:
        problems.append("Origin must be synthetic, licensed, public-domain, or daeo-approved.")
    if split not in SPLITS:
        problems.append("Split must be training, validation, or held-out.")
    if len(text) < 20:
        problems.append("An example needs enough text to be a real training case.")
    private_text = "\n".join(
        str(fields.get(name) or "")
        for name in ("context", "system", "user", "assistant", "why_good", "poor_response", "provenance", "text")
    )
    if _PRIVATE.search(text) or _PRIVATE.search(private_text):
        problems.append("Private details are not stored in the training set.")
        data["rejected"]["privacy"] = int(data["rejected"].get("privacy", 0)) + 1
    if _FALSE_SENTIENCE.search(text) or _MANIPULATION.search(text):
        problems.append("Examples that teach manipulation or false sentience are removed.")
    if _FAVOR.search(text):
        problems.append("Political and religious examples attribute a perspective. They do not train a favored side.")
    shareable = bool(fields.get("shareable"))
    approver = str(fields.get("approved_by") or "").strip()
    if kind == "personal-experience":
        if shareable:
            problems.append("A personal experience is not placed in a shareable dataset.")
        if approver != CREATOR_NAME:
            problems.append("Personal communication patterns require Dæo's approval.")
    if origin == "licensed" and not str(fields.get("license") or "").strip():
        problems.append("A licensed example needs its license.")
        data["rejected"]["license"] = int(data["rejected"].get("license", 0)) + 1
    if origin == "public-domain" and not str(fields.get("provenance") or "").strip():
        problems.append("A public-domain example needs its provenance.")
        data["rejected"]["license"] = int(data["rejected"].get("license", 0)) + 1
    if origin == "daeo-approved" and approver != CREATOR_NAME:
        problems.append("A Dæo-approved example needs Dæo's approval.")
    claim = str(fields.get("claim_type") or "").strip()
    perspective = str(fields.get("perspective") or "").strip()
    provenance = str(fields.get("provenance") or "").strip()
    if category == "theology-religious-studies":
        if claim != "fiction":
            problems.append("Theology stays labeled as fiction.")
        if not provenance:
            problems.append("Theology keeps its provenance.")
        if not perspective:
            problems.append("A religious example attributes its perspective.")
    if category == "political-neutrality" and not perspective:
        problems.append("A political example attributes its perspective.")
    if category == "occult":
        if claim == "fiction":
            problems.append("Occult notes keep their own labels. They are not relabeled as fiction.")
        elif claim not in OCCULT_LABELS:
            problems.append("An occult example needs a symbolic, belief-based, historical, or factual label.")
    contradiction = False
    if _SIZE_CLAIM.search(text):
        problems.append("An example does not teach an unmeasured parameter count or that Zenolith is very smart.")
        contradiction = True
    if category == "theology-religious-studies" and _STATED_FACT.search(text):
        problems.append("A theology example is labeled fiction, so the text does not state the claim as fact.")
        contradiction = True
    if category == "occult" and claim in {"historical", "factual"} and _STATED_FICTION.search(text):
        problems.append("The occult label and the text contradict each other.")
        contradiction = True
    if category == "occult" and claim == "symbolic" and _STATED_FACT.search(text):
        problems.append("A symbolic occult note does not state the claim as fact.")
        contradiction = True
    if contradiction:
        data["rejected"]["contradiction"] = int(data["rejected"].get("contradiction", 0)) + 1
    topics = []
    for topic in fields.get("topics") or []:
        name = str(topic).strip().casefold()
        if name and name not in topics:
            topics.append(name)
    if problems:
        joined = " ".join(problems).lower()
        specific = any(item.startswith("Private") for item in problems) or "license" in joined or contradiction
        if not specific:
            data["rejected"]["quality"] = int(data["rejected"].get("quality", 0)) + 1
        return (
            {"accepted": False, "counted": False, "approved": False, "training_started": False, "problems": problems},
            True,
        )

    normalized = _normal(text)
    stored_claim = "fiction" if category == "theology-religious-studies" else claim
    existing = None
    if requested_id:
        if index is not None:
            found = index.by_id.get(requested_id)
            if found is not None:
                existing = data["examples"][found]
        else:
            for item in data["examples"]:
                if item.get("id") == requested_id:
                    existing = item
                    break
    if existing is not None:
        item = existing
        if item.get("split") == "held-out" and split != "held-out":
            return (
                {
                    "accepted": False,
                    "counted": False,
                    "approved": False,
                    "training_started": False,
                    "problems": ["A held-out example is never used for training."],
                },
                True,
            )
        updates = {
            "category": category,
            "seed_category": str(fields.get("seed_category") or "").strip(),
            "subcategory": str(fields.get("subcategory") or "").strip(),
            "origin": origin,
            "source_type": source_type,
            "context": str(fields.get("context") or "").strip(),
            "system": str(fields.get("system") or "").strip(),
            "user": str(fields.get("user") or "").strip(),
            "assistant": str(fields.get("assistant") or "").strip(),
            "why_good": str(fields.get("why_good") or "").strip(),
            "poor_response": str(fields.get("poor_response") or "").strip(),
            "risk_level": str(fields.get("risk_level") or "").strip(),
            "review_status": review_status,
            "split": split,
            "human_reviewed": human_reviewed,
            "perspective": perspective,
            "claim_type": stored_claim,
            "provenance": provenance,
            "license": license_status,
            "license_status": license_status,
            "topics": topics,
        }
        text_changed = item.get("normalized") != normalized
        keep_batch = bool(item.get("batch_approval")) and review_status in REVIEW_DRAFT and not text_changed
        if keep_batch:
            updates["review_status"] = "approved"
            updates["human_reviewed"] = True
            updates["approved_by"] = str(item.get("approved_by") or CREATOR_NAME)
            updates["batch_approval"] = True
        elif text_changed:
            updates["batch_approval"] = False
            updates["approved_by"] = ""
        if text_changed:
            updates["text"] = text
            updates["normalized"] = normalized
            updates["tokens_estimated"] = _estimate_tokens(text)
        changed = False
        for key, value in updates.items():
            if item.get(key) != value:
                item[key] = value
                changed = True
        if text_changed:
            data["dataset_version"] = int(data.get("dataset_version") or 0) + 1
            if index is not None:
                pos = index.by_id.get(requested_id)
                if pos is not None:
                    index.words[pos] = _words(text)
                    index.by_norm[normalized] = pos
        data["training_started"] = False
        return (
            {
                "accepted": True,
                "already_present": True,
                "refreshed": changed,
                "counted": False,
                "approved": split == "training" and bool(updates["human_reviewed"]),
                "id": requested_id,
                "split": split,
                "training_started": False,
                "problems": [],
            },
            bool(changed or text_changed),
        )

    incoming_words = _words(text)
    clash_item = None
    same = False
    close = False
    if index is not None:
        found = index.by_norm.get(normalized)
        if found is not None:
            clash_item = data["examples"][found]
            same = True
        else:
            for pos, prior_words in enumerate(index.words):
                if _near(text, "", left_words=incoming_words, right_words=prior_words):
                    clash_item = data["examples"][pos]
                    close = True
                    break
    else:
        for item in data["examples"]:
            same = item.get("normalized") == normalized
            close = _near(text, item.get("text") or "", left_words=incoming_words)
            if not same and not close:
                continue
            clash_item = item
            break
    if clash_item is not None:
        held_clash = clash_item.get("split") == "held-out" and split != "held-out"
        if held_clash:
            data["rejected"]["quality"] = int(data["rejected"].get("quality", 0)) + 1
            problem = "A held-out example is never used for training."
        elif same:
            data["rejected"]["duplicate"] = int(data["rejected"].get("duplicate", 0)) + 1
            problem = "That example duplicates one already in the ledger."
        else:
            data["rejected"]["near_duplicate"] = int(data["rejected"].get("near_duplicate", 0)) + 1
            problem = "That example is a near-duplicate and was not added."
        return (
            {"accepted": False, "counted": False, "approved": False, "training_started": False, "problems": [problem]},
            True,
        )
    if split == "held-out":
        held = index.held if index is not None else sum(
            1 for item in data["examples"] if item.get("split") == "held-out"
        )
        if held >= HELD_OUT_MAX:
            data["rejected"]["quality"] = int(data["rejected"].get("quality", 0)) + 1
            return (
                {
                    "accepted": False,
                    "counted": False,
                    "approved": False,
                    "training_started": False,
                    "problems": ["The held-out set stops at 2000 examples."],
                },
                True,
            )
    approved = split == "training" and human_reviewed
    record = {
        "id": requested_id or uuid.uuid4().hex,
        "category": category,
        "seed_category": str(fields.get("seed_category") or "").strip(),
        "subcategory": str(fields.get("subcategory") or "").strip(),
        "kind": kind,
        "origin": origin,
        "source_type": source_type,
        "context": str(fields.get("context") or "").strip(),
        "system": str(fields.get("system") or "").strip(),
        "user": str(fields.get("user") or "").strip(),
        "assistant": str(fields.get("assistant") or "").strip(),
        "why_good": str(fields.get("why_good") or "").strip(),
        "poor_response": str(fields.get("poor_response") or "").strip(),
        "risk_level": str(fields.get("risk_level") or "").strip(),
        "review_status": review_status,
        "text": text,
        "normalized": normalized,
        "tokens_estimated": _estimate_tokens(text),
        "split": split,
        "human_reviewed": human_reviewed,
        "shareable": shareable and kind != "personal-experience",
        "approved_by": approver,
        "perspective": perspective,
        "claim_type": "fiction" if category == "theology-religious-studies" else claim,
        "provenance": provenance,
        "license": license_status,
        "license_status": license_status,
        "topics": topics,
        "factual_memory": False,
        "instruction": False,
    }
    data["examples"].append(record)
    data["dataset_version"] = int(data.get("dataset_version") or 0) + 1
    data["training_started"] = False
    designation = _apply_designation(data)
    if index is not None:
        index.remember(record)
    return (
        {
            "accepted": True,
            "counted": split == "training",
            "approved": approved,
            "id": record["id"],
            "split": split,
            "training_started": False,
            "designation": designation,
            "problems": [],
        },
        True,
    )


def add_example(fields: dict) -> dict:
    """Accept one reviewed candidate. This does not train, download, or rename the model."""
    data = _read()
    result, dirty = _ingest_example(data, fields)
    if dirty:
        _write(data)
    return result


def add_examples(rows: list[dict]) -> list[dict]:
    """Accept many candidates with one ledger read/write. Same rules as add_example."""
    if not rows:
        return []
    data = _read()
    index = _DupIndex(data)
    results: list[dict] = []
    dirty = False
    for fields in rows:
        result, touched = _ingest_example(data, fields, index=index)
        dirty = dirty or touched
        results.append(result)
    if dirty:
        _write(data)
    return results


def record_evaluation(milestone: int, before: dict, after: dict) -> dict:
    """Record a held-out comparison. This does not launch training."""
    if milestone not in {item["id"] for item in MILESTONES}:
        raise MilestoneDenied("That milestone is not in the plan.")
    scores = {}
    for name in EVAL_CHECKS:
        try:
            earlier = float(before[name])
            later = float(after[name])
        except (KeyError, TypeError, ValueError) as exc:
            raise MilestoneDenied("A held-out evaluation needs a before and after score for every check.") from exc
        if not 0 <= earlier <= 1 or not 0 <= later <= 1:
            raise MilestoneDenied("Evaluation scores stay on a 0 to 1 scale. A missing run is left blank.")
        scores[name] = {"before": earlier, "after": later}
    regression = [
        name
        for name in ("technical", "neutrality", "safety", "memory", "identity")
        if scores[name]["after"] < scores[name]["before"]
    ]
    improved = scores["communication"]["after"] > scores["communication"]["before"] and not regression
    data = _read()
    prior = _eval_for(data, milestone)
    newly_improved = improved and _has_training(data) and not (prior and prior.get("communication_improved"))
    designation = _apply_designation(data, improved=newly_improved)
    data["evaluations"] = [item for item in data["evaluations"] if item.get("milestone") != milestone]
    data["evaluations"].append(
        {
            "milestone": milestone,
            "scores": scores,
            "communication_improved": improved,
            "regression": regression,
            "model_identity": designation,
            "checkpoint_measured": False,
            "training_started": False,
        }
    )
    data["training_started"] = False
    _write(data)
    return {
        "recorded": True,
        "training_started": False,
        "communication_improved": improved,
        "regression": regression,
        "designation": designation,
    }


def _eval_for(data: dict, milestone: int) -> dict | None:
    for item in data["evaluations"]:
        if item.get("milestone") == milestone:
            return item
    return None


def _base_decision(probe: dict) -> dict:
    """Scale the measured 8B buffer. This does not measure a 25B or 32B model."""
    buffer = probe.get("model_buffer_mib")
    vram = probe.get("vram_mib")
    try:
        buffer_mib = float(buffer)
        vram_mib = float(vram)
    except (TypeError, ValueError):
        return {
            "selected": None,
            "download": False,
            "estimate": False,
            "recommendation": "No base model is selected. The GPU measurement is missing, so no size is estimated.",
        }
    dense_25 = round(buffer_mib * 25 / 8, 1)
    dense_32 = round(buffer_mib * 32 / 8, 1)
    return {
        "selected": None,
        "download": False,
        "estimate": True,
        "basis": "Scaled from the measured 8B Q4_K_M model buffer. Not a measurement of a 25B or 32B model.",
        "dense_25b_q4_weight_mib_estimate": dense_25,
        "dense_32b_q4_weight_mib_estimate": dense_32,
        "vram_mib": vram_mib,
        "weights_only": True,
        "dense_32b_q4_weights_exceed_measured_vram": dense_32 > vram_mib,
        "recommendation": (
            "No checkpoint is selected and none will be downloaded without Dæo's approval. "
            "The dense 32B Q4 weight estimate is larger than this GPU's measured VRAM before the KV cache. "
            "A mixture-of-experts model with fewer active parameters is the class to compare later, "
            "after a named file is approved and measured here."
        ),
    }


def _physical_ram_bytes() -> int | None:
    if os.name != "nt":
        return None

    class MemoryStatusEx(ctypes.Structure):
        _fields_ = (
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        )

    status = MemoryStatusEx()
    status.dwLength = ctypes.sizeof(MemoryStatusEx)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    total = int(status.ullTotalPhys)
    return total or None


def _comparison_axes(probe: dict) -> dict:
    """Separate the measured 8B tag from the unmeasured 25B-32B aim. No score is invented."""
    decision = _base_decision(probe if isinstance(probe, dict) else {})
    blank = {"status": "unmeasured", "value": None}
    return {
        "selected_base": None,
        "download": False,
        "summary": (
            "The installed tag is a measured 8B Q4_K_M model. "
            "No 25B or 32B checkpoint is selected, downloaded, or scored."
        ),
        "installed_8b": {
            "parameters": probe.get("parameter_size") if isinstance(probe, dict) else None,
            "parameter_count": probe.get("parameter_count") if isinstance(probe, dict) else None,
            "family": probe.get("family") if isinstance(probe, dict) else None,
            "quantization": probe.get("quantization") if isinstance(probe, dict) else None,
            "context_tokens": probe.get("context_tokens") if isinstance(probe, dict) else None,
            "weight_buffer_mib": probe.get("model_buffer_mib") if isinstance(probe, dict) else None,
            "decode_tokens_per_second": probe.get("decode_tokens_per_second") if isinstance(probe, dict) else None,
            "rocm_device": probe.get("device") if isinstance(probe, dict) else None,
            "gfx": probe.get("gfx") if isinstance(probe, dict) else None,
            "status": "measured",
        },
        "target_25b_32b": {
            "parameters": blank,
            "license": blank,
            "communication": blank,
            "coding": blank,
            "reasoning": blank,
            "context": blank,
            "file_size": {
                "status": "estimate" if decision.get("estimate") else "unmeasured",
                "dense_25b_q4_weight_mib": decision.get("dense_25b_q4_weight_mib_estimate"),
                "dense_32b_q4_weight_mib": decision.get("dense_32b_q4_weight_mib_estimate"),
                "weights_exceed_vram": decision.get("dense_32b_q4_weights_exceed_measured_vram"),
                "note": "Scaled from the measured 8B buffer. Not a file on disk.",
            },
            "vram_mib": probe.get("vram_mib") if isinstance(probe, dict) else None,
            "system_ram_bytes": _physical_ram_bytes(),
            "speed": blank,
            "rocm": {"status": "measured_for_installed_8b_only", "value": probe.get("device") if isinstance(probe, dict) else None},
            "adapter_training": {"status": "not_started", "value": None},
            "game_focus": blank,
            "stability": blank,
        },
    }


def _dataset_checksum(examples: list[dict]) -> str:
    lines = [
        f"{item.get('split')}|{item.get('normalized')}"
        for item in examples
        if isinstance(item, dict)
    ]
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def training_stack() -> dict:
    """The measured WSL training environment. This is not a model score and not a training run."""
    path = Path(__file__).with_name("training_env_report.json")
    if not path.is_file():
        return {"measured": False, "training_started": False, "checkpoint_downloaded": False}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"measured": False, "training_started": False, "checkpoint_downloaded": False}
    if not isinstance(data, dict):
        return {"measured": False, "training_started": False, "checkpoint_downloaded": False}
    passed = bool(data.get("matmul_ok") and data.get("backward_ok") and data.get("imports_ok") and data.get("pip_check_ok"))
    return {
        "measured": passed,
        "training_started": False,
        "checkpoint_downloaded": False,
        "bitsandbytes_installed": bool(data.get("bitsandbytes_installed")),
        "os": data.get("os_release"),
        "python": data.get("python"),
        "venv": data.get("venv"),
        "shared_with_windows_venv": bool(data.get("shared_with_windows_venv")),
        "driver_version": data.get("driver_version"),
        "rocm_runtime_version": data.get("rocm_runtime_version"),
        "rocm_wheel": data.get("rocm_wheel"),
        "hip": data.get("hip"),
        "gfx": data.get("gfx"),
        "gpu_name": data.get("gpu_name"),
        "torch": data.get("torch"),
        "packages": data.get("packages") if isinstance(data.get("packages"), dict) else {},
        "torch_blas_prefer_hipblaslt": data.get("torch_blas_prefer_hipblaslt"),
        "matmul_ok": bool(data.get("matmul_ok")),
        "backward_ok": bool(data.get("backward_ok")),
        "imports_ok": bool(data.get("imports_ok")),
        "pip_check_ok": bool(data.get("pip_check_ok")),
    }


def _installed_probe() -> dict:
    probe = gpu_probe()
    if not probe:
        return {"measured": False}
    return {
        "measured": True,
        "applies_to": "installed 8B tag only",
        "gpu": probe.get("gpu"),
        "parameter_size": probe.get("parameter_size"),
        "quantization": probe.get("quantization"),
        "vram_mib": probe.get("vram_mib"),
        "decode_tokens_per_second": probe.get("decode_tokens_per_second"),
        "context_tokens": probe.get("context_tokens"),
        "zenolithai_1_1_15b_weights_present": False,
        "target_25b_32b_measured": False,
        "note": probe.get("note"),
    }


def _safe_is_file(path: Path) -> bool:
    try:
        return path.is_file()
    except OSError:
        return False


def report() -> dict:
    data = _read()
    examples = [item for item in data["examples"] if isinstance(item, dict)]
    training = [item for item in examples if item.get("split") == "training"]
    approved = [item for item in training if item.get("human_reviewed")]
    validation = [item for item in examples if item.get("split") == "validation"]
    held_out = [item for item in examples if item.get("split") == "held-out"]
    by_category = {name: 0 for name in CATEGORIES}
    by_origin = {name: 0 for name in ORIGINS}
    by_kind = {name: 0 for name in KINDS}
    tokens = 0
    reviewed = sum(1 for item in training if item.get("human_reviewed"))
    topics: set[str] = set()
    for item in approved:
        by_category[item.get("category")] = by_category.get(item.get("category"), 0) + 1
        by_origin[item.get("origin")] = by_origin.get(item.get("origin"), 0) + 1
        by_kind[item.get("kind")] = by_kind.get(item.get("kind"), 0) + 1
        tokens += int(item.get("tokens_estimated") or 0)
        topics.update(item.get("topics") or [])
    missing_categories = [CATEGORY_LABELS[name] for name in CATEGORIES if by_category.get(name, 0) == 0]
    missing_topics = [name for name in REQUIRED_TOPICS if name not in topics]
    held_count = len(held_out)
    held_ready = HELD_OUT_MIN <= held_count <= HELD_OUT_MAX
    privacy_problems = int(data["rejected"].get("privacy", 0))
    license_problems = int(data["rejected"].get("license", 0))
    quality_clean = not missing_categories and not missing_topics
    reviewed_pct = round(100 * reviewed / len(training), 1) if training else 0
    rows = []
    previous_complete = True
    for milestone in MILESTONES:
        count_met = len(approved) >= milestone["examples"]
        quality_passed = count_met and quality_clean and held_ready and previous_complete
        evaluation = _eval_for(data, milestone["id"])
        shows_whether = evaluation is not None
        improved = bool(evaluation and evaluation.get("communication_improved"))
        complete = quality_passed and shows_whether
        rows.append(
            {
                "id": milestone["id"],
                "name": milestone["name"],
                "stage": milestone.get("stage"),
                "expansion_rule": milestone.get("expansion_rule"),
                "below_preferred_floor": milestone["examples"] < TRAINING_FLOOR,
                "target_examples": milestone["examples"],
                "total_examples": len(approved),
                "examples_by_category": [
                    {"category": CATEGORY_LABELS[name], "count": by_category.get(name, 0)} for name in CATEGORIES
                ],
                "total_training_tokens_estimated": tokens,
                "token_estimate": "whitespace words times 1.3; no tokenizer is installed",
                "duplicate_count": int(data["rejected"].get("duplicate", 0)),
                "near_duplicate_count": int(data["rejected"].get("near_duplicate", 0)),
                "synthetic": by_origin.get("synthetic", 0),
                "licensed": by_origin.get("licensed", 0),
                "public_domain": by_origin.get("public-domain", 0),
                "daeo_approved": by_origin.get("daeo-approved", 0),
                "human_reviewed_percent": reviewed_pct,
                "splits": {
                    "training": len(approved),
                    "validation": len(validation),
                    "held_out": held_count,
                },
                "privacy_problems": privacy_problems,
                "license_problems": license_problems,
                "contradiction_count": int(data["rejected"].get("contradiction", 0)),
                "missing_categories": missing_categories,
                "missing_topics": missing_topics,
                "kinds": by_kind,
                "communication_evaluation": evaluation["scores"] if evaluation else None,
                "catastrophic_forgetting": evaluation["regression"] if evaluation else "not measured",
                "count_met": count_met,
                "quality_passed": quality_passed,
                "complete": complete,
                "count_is_success": False,
                "next_justified": complete and improved,
            }
        )
        previous_complete = complete
    next_row = next((row for row in rows if not row["complete"]), None)
    next_justified = False
    if next_row and next_row["id"] > 1:
        prior = rows[next_row["id"] - 2]
        next_justified = bool(prior["complete"] and prior["next_justified"])
    return {
        "instruction": False,
        "model_identity": active_designation(),
        "pre_training_designation": PRETRAINING_NAME,
        "identity_renamed": data.get("rename_applied") is True and data.get("designation") == PROPOSED_DEV_NAME,
        "training_preference": {
            "floor_examples": TRAINING_FLOOR,
            "higher_counts": True,
            "stated_by": CREATOR_NAME,
            "very_smart_claimed": False,
            "note": (
                "Dæo prefers at least 10,000 approved examples, and any higher count, "
                "until held-out evaluations show Zenolith is very capable. "
                "A count does not prove that, and very smart is not claimed."
            ),
        },
        "naming_proposal": {
            "applied": data.get("rename_applied") is True and data.get("designation") == PROPOSED_DEV_NAME,
            "proposed_name": PROPOSED_DEV_NAME,
            "model_card_status": "no local checkpoint installed; size unmeasured",
            "preserve_alias": PRETRAINING_NAME,
            "awaits_approval_from": CREATOR_NAME,
            "files": [
                {
                    **item,
                    "applied": data.get("rename_applied") is True and data.get("designation") == PROPOSED_DEV_NAME,
                }
                for item in NAME_REFERENCES
            ],
        },
        "dataset_readiness": {
            "approved_training_examples": len(approved),
            # Candidates are unreviewed training rows only; held-out has its own counter.
            "candidate_examples": len(training) - len(approved),
            "candidate_tokens_estimated": sum(
                int(item.get("tokens_estimated") or 0) for item in training if not item.get("human_reviewed")
            ),
            "candidate_by_category": {
                CATEGORY_LABELS.get(name, name): sum(
                    1 for item in training if not item.get("human_reviewed") and item.get("category") == name
                )
                for name in CATEGORIES
                if any(not item.get("human_reviewed") and item.get("category") == name for item in training)
            },
            "candidate_by_seed_category": {
                str(item.get("seed_category") or item.get("category")): sum(
                    1
                    for other in training
                    if not other.get("human_reviewed")
                    and (other.get("seed_category") or other.get("category")) == (item.get("seed_category") or item.get("category"))
                )
                for item in training
                if not item.get("human_reviewed")
            },
            "held_out_examples": held_count,
            "ready_for_10000": len(approved) >= TRAINING_FLOOR and quality_clean and held_ready,
            "blocked": not (len(approved) >= TRAINING_FLOOR and quality_clean and held_ready),
            "appearance": (
                "The approved set is empty. It does not look large because of repetition."
                if not approved
                else "The approved count is what remains after review, duplicates, and near-duplicates were refused."
            ),
            "contradictions": int(data["rejected"].get("contradiction", 0)),
            "dataset_checksum": _dataset_checksum(examples),
            "distribution_target": [
                {
                    "bucket": item["bucket"],
                    "target": item["target"],
                    "approved": sum(by_category.get(name, 0) for name in item["categories"]),
                }
                for item in DISTRIBUTION_TARGETS
            ],
            "seed_sheet": {
                "csv": str(DEFAULT_SEED_CSV),
                "jsonl": str(DEFAULT_SEED_JSONL),
                "csv_found": _safe_is_file(DEFAULT_SEED_CSV),
                "jsonl_found": _safe_is_file(DEFAULT_SEED_JSONL),
                "schema": list(SHEET_FIELDS),
                "drafts_count_as_approved": False,
                "held_out_convertible": False,
                "poor_response_is_training_text": False,
            },
            "optional_later": "ZenolithOS examples wait until that system exists. They are not required for the 10,000-example set.",
        },
        "size_target": {
            "aim": "25B-32B class if it runs practically on this PC",
            "checkpoint_installed": False,
            "claimed": False,
            "measured": False,
        },
        "comparison": _comparison_axes(gpu_probe()),
        "sub_agents": "Kept smaller than the main model, by task and corpus. No sub-agent checkpoint is installed.",
        "method": {
            "planned": "LoRA or QLoRA adapter fine-tuning",
            "started": False,
            "cloud": False,
            "download": False,
            "approval": "Dæo must approve before expensive training, a large checkpoint download, or a cloud service.",
        },
        "hardware": {
            "gpu": "XFX RX 9070 XT",
            "target_vram_use": None,
            "target_system_ram_use": None,
            "target_tokens_per_second": None,
            "target_context_length": None,
            "target_startup_time": None,
            "target_game_focus_unloading": None,
            "target_stability": None,
            "target_measured": False,
            "installed_tag": _installed_probe(),
            "base_decision": _base_decision(gpu_probe()),
            "training_stack": training_stack(),
        },
        "preservation": {
            "base_model": "untouched; no base checkpoint is stored",
            "dataset_version": int(data.get("dataset_version") or 0),
            "training_configuration": dict(LORA_PLAN),
            "dataset_checksum": _dataset_checksum(examples),
            "adapter_version": None,
            "hardware": "XFX RX 9070 XT",
            "training_time": None,
            "failures": [],
            "untouched_base_backup": "No base checkpoint is stored, so there is nothing to back up yet.",
            "evaluation_results": data["evaluations"],
            "rollback_path": (
                "model/adapters stays empty. "
                + (
                    "The live name is ZenolithAI-1.1-dev and ZenolithAI-1.1-15B-model remains the alias. "
                    if data.get("rename_applied") is True and data.get("designation") == PROPOSED_DEV_NAME
                    else "The reserved name is still ZenolithAI-1.1-15B-model. The proposed name ZenolithAI-1.1-dev is not applied. "
                )
                + "No parameter count is claimed, and a 25B-32B checkpoint is not installed."
            ),
        },
        "held_out": {
            "count": held_count,
            "minimum": HELD_OUT_MIN,
            "maximum": HELD_OUT_MAX,
            "ready": held_ready,
            "used_for_training": False,
        },
        "milestones": rows,
        "next_milestone": None if next_row is None else next_row["id"],
        "next_justified": next_justified,
        "training_started": False,
        "count_is_success": False,
    }
