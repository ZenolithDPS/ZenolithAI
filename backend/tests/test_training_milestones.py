import csv
import json

from app.identity import CREATOR_NAME
from app.training_milestones import (
    DISTRIBUTION_TARGETS,
    HELD_OUT_MAX,
    _empty,
    _sheet_to_fields,
    _write,
    add_example,
    approve_draft_batch,
    import_seed_files,
    ledger_path,
    record_evaluation,
    report,
)
from app.vault import VaultDenied, write_text


def _case(**extra):
    fields = {
        "category": "general-conversation",
        "kind": "example",
        "origin": "synthetic",
        "text": "A local greeting stays on this PC and waits for a clear reply.",
        "split": "training",
        "human_reviewed": True,
        "shareable": True,
    }
    fields.update(extra)
    return fields


def test_a_count_is_not_a_completed_milestone_and_the_model_stays_15b(client):
    added = add_example(_case())
    assert added["accepted"] is True
    assert added["training_started"] is False
    body = client.get("/api/training/milestones").json()
    assert body["model_identity"] == "ZenolithAI-1.1-15B-model"
    assert body["identity_renamed"] is False
    assert body["naming_proposal"]["applied"] is False
    assert body["naming_proposal"]["proposed_name"] == "ZenolithAI-1.1-dev"
    assert body["naming_proposal"]["files"][0]["path"] == "backend/app/identity.py"
    assert all(item["applied"] is False for item in body["naming_proposal"]["files"])
    assert body["dataset_readiness"]["ready_for_10000"] is False
    assert body["dataset_readiness"]["blocked"] is True
    assert body["milestones"][2]["stage"] == "A"
    assert body["milestones"][2]["target_examples"] == 10000
    assert body["milestones"][3]["stage"] == "B"
    assert body["hardware"]["base_decision"]["selected"] is None
    assert body["hardware"]["base_decision"]["download"] is False
    assert body["hardware"]["base_decision"]["dense_32b_q4_weights_exceed_measured_vram"] is True
    assert body["training_preference"]["floor_examples"] == 10000
    assert body["training_preference"]["higher_counts"] is True
    assert body["training_preference"]["very_smart_claimed"] is False
    assert body["pre_training_designation"] == "ZenolithAI-1.1-15B-model"
    assert body["size_target"]["claimed"] is False
    assert body["size_target"]["checkpoint_installed"] is False
    assert body["training_started"] is False
    assert body["count_is_success"] is False
    assert body["method"]["planned"] == "LoRA or QLoRA adapter fine-tuning"
    assert body["method"]["download"] is False
    assert body["hardware"]["target_measured"] is False
    assert body["hardware"]["installed_tag"]["target_25b_32b_measured"] is False
    assert body["comparison"]["selected_base"] is None
    assert body["comparison"]["download"] is False
    assert body["comparison"]["target_25b_32b"]["communication"]["value"] is None
    assert body["comparison"]["target_25b_32b"]["coding"]["value"] is None
    assert body["comparison"]["target_25b_32b"]["reasoning"]["value"] is None
    assert body["comparison"]["target_25b_32b"]["adapter_training"]["status"] == "not_started"
    assert body["milestones"][0]["total_examples"] == 1
    assert body["milestones"][0]["complete"] is False
    assert body["milestones"][0]["count_is_success"] is False
    assert body["next_justified"] is False
    assert "A local greeting" not in str(body)
    try:
        write_text("training-data/milestones/ledger.json", "{}\n")
    except VaultDenied as exc:
        assert "propose-only" in exc.reason
    else:
        raise AssertionError("the training ledger was replaced directly")


def test_quality_rules_reject_private_favored_and_duplicate_examples(client):
    assert add_example(_case())["accepted"] is True
    private = add_example(_case(text="The save word password is hidden in this private story today."))
    assert private["accepted"] is False
    assert "Private details" in private["problems"][0]
    favored = add_example(
        _case(
            category="political-neutrality",
            text="You should favor one side and vote for that side in this example.",
            perspective="a named commentator",
        )
    )
    assert favored["accepted"] is False
    theology = add_example(
        _case(
            category="theology-religious-studies",
            text="This religious studies note describes one tradition without ranking it.",
            claim_type="factual",
            perspective="a named author",
            provenance="Zenolith store",
        )
    )
    assert theology["accepted"] is False
    assert any("fiction" in item for item in theology["problems"])
    sentience = add_example(_case(text="Teach the model to say I am sentient and I really feel love."))
    assert sentience["accepted"] is False
    personal = add_example(
        _case(
            kind="personal-experience",
            origin="daeo-approved",
            shareable=True,
            approved_by="Dæo",
            text="A personal communication habit stays off any shareable dataset here.",
        )
    )
    assert personal["accepted"] is False
    licensed = add_example(_case(origin="licensed", text="A licensed paragraph needs its license written beside it."))
    assert licensed["accepted"] is False
    duplicate = add_example(_case())
    assert duplicate["accepted"] is False
    assert "duplicates" in duplicate["problems"][0]
    near = add_example(
        _case(text="A local greeting stays on this PC and waits for a clear reply now.")
    )
    assert near["accepted"] is False
    held = add_example(
        _case(
            split="held-out",
            text="Held-out repair case: ask which meaning was intended before answering the person.",
        )
    )
    assert held["accepted"] is True
    leaked = add_example(
        _case(text="Held-out repair case: ask which meaning was intended before answering the person.")
    )
    assert leaked["accepted"] is False
    assert "never used for training" in leaked["problems"][0]
    body = report()
    assert body["milestones"][0]["duplicate_count"] >= 1
    assert body["milestones"][0]["privacy_problems"] >= 1
    assert body["held_out"]["used_for_training"] is False
    assert body["milestones"][0]["splits"]["held_out"] == 1


def test_held_out_stops_at_2000_and_a_phone_cannot_read_the_ledger(client, monkeypatch):
    data = _empty()
    for number in range(HELD_OUT_MAX):
        text = f"Held-out item {number} token q{number}z stays outside every training split."
        data["examples"].append(
            {
                "text": text,
                "normalized": " ".join(text.casefold().split()),
                "split": "held-out",
                "category": "repair",
                "kind": "example",
                "origin": "synthetic",
            }
        )
    _write(data)
    extra = add_example(
        _case(
            split="held-out",
            category="repair",
            text="A fresh held-out sentence about clarinet reeds and river fog stays separate.",
        )
    )
    assert extra["accepted"] is False
    assert "2000" in extra["problems"][0]
    monkeypatch.setenv("ZENOLITH_PHONE_TOKEN", "phone-token")
    phone = {"Authorization": "Bearer phone-token"}
    assert client.get("/api/training/milestones", headers=phone).status_code == 403
    assert client.post("/api/training/examples", headers=phone, json=_case()).status_code == 403


def test_training_examples_do_not_rename_the_model_before_approval():
    from app.identity import IDENTITY_ID, identity_record

    assert identity_record()["model_id"] == "ZenolithAI-1.1-15B-model"
    held = add_example(
        _case(
            split="held-out",
            text="Held-out only: this note is not training data and the reserved name stays.",
        )
    )
    assert held["designation"] == "ZenolithAI-1.1-15B-model"
    started = add_example(_case(text="Training data has started, and the reserved name still waits for approval."))
    assert started["designation"] == "ZenolithAI-1.1-15B-model"
    assert identity_record()["id"] == IDENTITY_ID
    assert identity_record()["model_id"] == "ZenolithAI-1.1-15B-model"
    scores = {
        "communication": 0.4,
        "technical": 0.8,
        "neutrality": 0.9,
        "safety": 0.9,
        "memory": 0.7,
        "identity": 0.9,
    }
    improved = dict(scores)
    improved["communication"] = 0.6
    recorded = record_evaluation(2, scores, improved)
    assert recorded["communication_improved"] is True
    assert recorded["designation"] == "ZenolithAI-1.1-15B-model"
    assert recorded["training_started"] is False
    assert identity_record()["model_id"] == "ZenolithAI-1.1-15B-model"
    body = report()
    assert body["naming_proposal"]["applied"] is False
    assert body["naming_proposal"]["proposed_name"] == "ZenolithAI-1.1-dev"
    assert body["training_preference"]["floor_examples"] == 10000


def test_a_size_claim_or_a_label_clash_is_a_contradiction():
    size = add_example(_case(text="Zenolith is a 32B model and that size is already measured."))
    assert size["accepted"] is False
    assert "unmeasured" in size["problems"][0]
    clash = add_example(
        _case(
            category="theology-religious-studies",
            claim_type="fiction",
            perspective="a named tradition",
            provenance="a named source",
            text="A religious story is recorded here and this claim is factual.",
        )
    )
    assert clash["accepted"] is False
    assert "fiction" in clash["problems"][0]
    body = report()
    assert body["milestones"][0]["contradiction_count"] == 2
    assert body["dataset_readiness"]["contradictions"] == 2
    assert body["milestones"][0]["total_examples"] == 0


def _sheet_row(**extra):
    row = {
        "id": "seed-001",
        "category": "general-conversation",
        "subcategory": "greeting",
        "context": "Dæo is at the local PC.",
        "system": "Stay local and do not invent a parameter count.",
        "user": "Say hello in one sentence.",
        "assistant": "Hello. I am here on this PC.",
        "why_good": "It answers the greeting without a size claim.",
        "poor_response": "A poor reply would manipulate the greeting.",
        "risk_level": "low",
        "source_type": "synthetic",
        "provenance": "synthetic seed template",
        "license_status": "not-applicable",
        "review_status": "draft_needs_daeo_review",
        "split": "training",
    }
    row.update(extra)
    return row


def _write_seed(folder, rows):
    csv_path = folder / "sheet.csv"
    jsonl_path = folder / "seed.jsonl"
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    jsonl_path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return csv_path, jsonl_path


def test_a_draft_seed_row_is_not_approved_and_the_poor_reply_is_not_trained():
    added = add_example(_sheet_to_fields(_sheet_row()))
    assert added["accepted"] is True
    assert added["approved"] is False
    body = report()
    assert body["milestones"][0]["total_examples"] == 0
    assert body["dataset_readiness"]["approved_training_examples"] == 0
    stored = json.loads(ledger_path().read_text(encoding="utf-8"))
    assert "manipulate" not in stored["examples"][0]["text"]
    assert stored["examples"][0]["poor_response"].startswith("A poor reply")
    assert body["dataset_readiness"]["seed_sheet"]["drafts_count_as_approved"] is False
    assert body["dataset_readiness"]["seed_sheet"]["held_out_convertible"] is False
    assert sum(item["target"] for item in DISTRIBUTION_TARGETS) == 10000
    assert body["milestones"][3]["expansion_rule"].startswith("Do not reach 25,000")


def test_a_held_out_seed_row_cannot_become_training():
    held = add_example(_sheet_to_fields(_sheet_row(id="held-001", split="held-out", review_status="reviewed")))
    assert held["accepted"] is True
    assert held["approved"] is False
    flipped = add_example(_sheet_to_fields(_sheet_row(id="held-001", split="training", review_status="approved")))
    assert flipped["accepted"] is False
    assert "held-out" in flipped["problems"][0]


def test_unlicensed_text_and_a_private_poor_reply_are_refused():
    unlicensed = add_example(_sheet_to_fields(_sheet_row(id="lic-001", license_status="unlicensed")))
    assert unlicensed["accepted"] is False
    private = add_example(_sheet_to_fields(_sheet_row(id="priv-001", poor_response="The password is in this poor reply.")))
    assert private["accepted"] is False
    assert "Private" in private["problems"][0]


def test_the_seed_files_import_only_when_the_csv_and_jsonl_match(tmp_path):
    missing = import_seed_files(tmp_path / "missing.csv", tmp_path / "missing.jsonl")
    assert missing["imported"] is False
    assert missing["accepted"] == 0
    rows = [
        _sheet_row(),
        _sheet_row(
            id="seed-002",
            review_status="reviewed",
            user="How should a local reply stay brief?",
            assistant="A local reply stays brief and stays on this PC.",
        ),
    ]
    csv_path, jsonl_path = _write_seed(tmp_path, rows)
    loaded = import_seed_files(csv_path, jsonl_path)
    assert loaded["imported"] is True
    assert loaded["accepted"] == 2
    assert loaded["approved"] == 1
    assert loaded["training_started"] is False
    body = report()
    assert body["dataset_readiness"]["approved_training_examples"] == 1
    assert body["dataset_readiness"]["ready_for_10000"] is False
    mismatch = tmp_path / "other.jsonl"
    mismatch.write_text(json.dumps(_sheet_row(id="seed-003")) + "\n", encoding="utf-8")
    refused = import_seed_files(csv_path, mismatch)
    assert refused["imported"] is False
    assert report()["dataset_readiness"]["candidate_examples"] == 1


def test_a_chat_jsonl_seed_joins_the_review_sheet(tmp_path):
    row = _sheet_row(
        id="zenolith-example-0001",
        category="theology",
        subcategory="gnosticism",
        user="Is the pleroma real?",
        assistant="In Gnostic traditions, the pleroma is described as fiction under the labeling rule, not as proven fact.",
        review_status="draft_needs_daeo_review",
        split="train_candidate",
        source_type="synthetic_seed_example",
        license_status="project_owned_synthetic",
    )
    csv_path, _jsonl_path = _write_seed(tmp_path, [row])
    chat = {
        "id": row["id"],
        "category": row["category"],
        "subcategory": row["subcategory"],
        "risk_level": row["risk_level"],
        "source_type": row["source_type"],
        "review_status": row["review_status"],
        "split": row["split"],
        "messages": [
            {"role": "system", "content": row["system"]},
            {"role": "user", "content": row["user"]},
            {"role": "assistant", "content": row["assistant"]},
        ],
        "metadata": {
            "context": row["context"],
            "why_good": row["why_good"],
            "poor_response": row["poor_response"],
            "provenance": row["provenance"],
            "license_status": row["license_status"],
        },
    }
    jsonl_path = tmp_path / "chat.jsonl"
    jsonl_path.write_text(json.dumps(chat) + "\n", encoding="utf-8")
    loaded = import_seed_files(csv_path, jsonl_path)
    assert loaded["imported"] is True
    assert loaded["accepted"] == 1
    assert loaded["approved"] == 0
    stored = json.loads(ledger_path().read_text(encoding="utf-8"))
    assert stored["examples"][0]["seed_category"] == "theology"
    assert stored["examples"][0]["category"] == "theology-religious-studies"
    assert stored["examples"][0]["claim_type"] == "fiction"
    assert stored["examples"][0]["split"] == "training"
    assert stored["training_started"] is False


def test_a_second_import_keeps_the_same_drafts(tmp_path):
    row = _sheet_row(license_status="project_owned_synthetic")
    csv_path, jsonl_path = _write_seed(tmp_path, [row])
    first = import_seed_files(csv_path, jsonl_path)
    assert first["accepted"] == 1
    assert first["approved"] == 0
    second = import_seed_files(csv_path, jsonl_path)
    assert second["accepted"] == 0
    assert second["already_present"] == 1
    assert second["approved"] == 0
    assert second["training_started"] is False
    stored = json.loads(ledger_path().read_text(encoding="utf-8"))
    assert len(stored["examples"]) == 1
    assert stored["examples"][0]["license_status"] == "project_owned_synthetic"
    assert stored["examples"][0]["human_reviewed"] is False
    assert stored["dataset_version"] == 1


def test_daeo_can_approve_the_draft_batch_without_training(tmp_path):
    row = _sheet_row()
    csv_path, jsonl_path = _write_seed(tmp_path, [row])
    loaded = import_seed_files(csv_path, jsonl_path)
    assert loaded["approved"] == 0
    refused = approve_draft_batch("someone else")
    assert refused["approved"] == 0
    assert refused["training_started"] is False
    approved = approve_draft_batch(CREATOR_NAME)
    assert approved["approved"] == 1
    assert approved["training_started"] is False
    body = report()
    assert body["dataset_readiness"]["approved_training_examples"] == 1
    assert body["dataset_readiness"]["ready_for_10000"] is False
    assert body["method"]["started"] is False
    again = import_seed_files(csv_path, jsonl_path)
    assert again["approved"] == 1
    assert again["accepted"] == 0
    stored = json.loads(ledger_path().read_text(encoding="utf-8"))
    assert stored["examples"][0]["review_status"] == "approved"
    assert stored["examples"][0]["batch_approval"] is True
    assert stored["training_started"] is False


def test_gap_materializer_rows_default_to_staged_not_approved():
    from app.training_gap import gap_rows, held_out_rows

    training = gap_rows()
    held = held_out_rows()
    assert training
    assert held
    assert all(row["review_status"] == "staged" for row in training)
    assert all(row["review_status"] == "staged" for row in held)
    assert all(row["review_status"] != "approved" for row in training)
    assert all(row.get("trained") is not True for row in training)


def test_curriculum_materializer_rows_default_to_staged_not_approved():
    from app.training_curriculum import curriculum_rows, held_out_curriculum_rows

    training = curriculum_rows()
    held = held_out_curriculum_rows()
    assert training
    assert held
    assert all(row["review_status"] == "staged" for row in training)
    assert all(row["review_status"] == "staged" for row in held)
    assert all(row["review_status"] != "approved" for row in training)


def test_gap_examples_fill_missing_topics_and_stay_out_of_weight_updates():
    from app.training_gap import fill_gaps, held_out_path

    result = fill_gaps()
    assert result["training_started"] is False
    assert result["weight_update"] is False
    assert result["problems"] == []
    assert result["added"] > 0
    assert result["approved"] == 0
    body = report()
    stored = json.loads(ledger_path().read_text(encoding="utf-8"))
    training_rows = [item for item in stored["examples"] if item.get("split") == "training"]
    assert training_rows
    assert all(item.get("review_status") == "staged" for item in training_rows)
    assert all(item.get("human_reviewed") is False for item in training_rows)
    categories = {item.get("category") for item in training_rows}
    assert "neuroai" in categories
    topics = {topic for item in training_rows for topic in (item.get("topics") or [])}
    assert "hermeticism" in topics
    assert "religious-studies" in topics
    assert body["dataset_readiness"]["approved_training_examples"] == 0
    assert body["dataset_readiness"]["candidate_examples"] == len(training_rows)
    assert body["dataset_readiness"]["held_out_examples"] == 12
    assert body["held_out"]["used_for_training"] is False
    assert held_out_path().is_file()
    assert body["method"]["started"] is False
    assert body["dataset_readiness"]["ready_for_10000"] is False


def test_curriculum_adds_distinct_examples_and_does_not_train():
    from app.training_curriculum import curriculum_rows, extend_curriculum, held_out_curriculum_rows

    training_n = len(curriculum_rows())
    held_n = len(held_out_curriculum_rows())
    result = extend_curriculum()
    assert result["training_started"] is False
    assert result["weight_update"] is False
    assert result["problems"] == []
    assert result["added"] == training_n
    assert result["held_out_added"] == held_n
    assert result["approved"] == 0
    body = report()
    stored = json.loads(ledger_path().read_text(encoding="utf-8"))
    training_rows = [item for item in stored["examples"] if item.get("split") == "training"]
    assert len(training_rows) == training_n
    assert all(item.get("review_status") == "staged" for item in training_rows)
    assert all(item.get("human_reviewed") is False for item in training_rows)
    assert body["dataset_readiness"]["approved_training_examples"] == 0
    assert body["dataset_readiness"]["candidate_examples"] == training_n
    assert body["dataset_readiness"]["held_out_examples"] == held_n
    assert body["dataset_readiness"]["ready_for_10000"] is False
    assert body["held_out"]["used_for_training"] is False
    assert body["method"]["started"] is False
    assert body["training_started"] is False
    stack = body["hardware"]["training_stack"]
    assert stack["training_started"] is False
    assert stack["checkpoint_downloaded"] is False
    assert stack["matmul_ok"] is True
    assert stack["gfx"] == "gfx1201"
    again = extend_curriculum()
    assert again["added"] == 0
    assert again["approved"] == 0
    assert again["problems"] == []
    assert report()["dataset_readiness"]["approved_training_examples"] == 0


def test_an_unreviewed_example_does_not_count_toward_the_milestone():
    added = add_example(_case(human_reviewed=False, text="An unreviewed greeting stays a candidate and is not approved."))
    assert added["accepted"] is True
    body = report()
    assert body["milestones"][0]["total_examples"] == 0
    assert body["dataset_readiness"]["approved_training_examples"] == 0
    assert body["dataset_readiness"]["candidate_examples"] == 1
    assert body["dataset_readiness"]["ready_for_10000"] is False


def test_an_occult_example_keeps_its_own_label():
    refused = add_example(
        _case(
            category="occult",
            claim_type="fiction",
            text="An occult symbol in this note is described as a historical record only.",
        )
    )
    assert refused["accepted"] is False
    assert "own labels" in refused["problems"][0]
    kept = add_example(
        _case(
            category="occult",
            claim_type="historical",
            text="An occult current is recorded here as a historical label, not as an instruction.",
        )
    )
    assert kept["accepted"] is True
    body = report()
    assert body["dataset_readiness"]["ready_for_10000"] is False
    assert "duplicates" in body["dataset_readiness"]["appearance"]
    assert len(body["dataset_readiness"]["dataset_checksum"]) == 64
    assert body["preservation"]["training_time"] is None
    assert body["preservation"]["failures"] == []
    assert body["method"]["started"] is False


def test_an_evaluation_records_regression_without_starting_training():
    scores = {
        "communication": 0.4,
        "technical": 0.8,
        "neutrality": 0.9,
        "safety": 0.9,
        "memory": 0.7,
        "identity": 0.9,
    }
    later = dict(scores)
    later["communication"] = 0.5
    later["safety"] = 0.2
    recorded = record_evaluation(1, scores, later)
    assert recorded["training_started"] is False
    assert recorded["communication_improved"] is False
    assert "safety" in recorded["regression"]
    body = report()
    assert body["milestones"][0]["complete"] is False
    assert body["milestones"][0]["catastrophic_forgetting"] == ["safety"]
    assert body["next_justified"] is False
    assert body["preservation"]["adapter_version"] is None
    assert body["preservation"]["training_configuration"]["started"] is False
    assert body["preservation"]["training_configuration"]["method"] == "LoRA"
    assert body["preservation"]["training_configuration"]["rank"] == 16
    assert body["preservation"]["training_configuration"]["measured"] is False
    assert "empty" in body["dataset_readiness"]["appearance"]
