import json

from app.identity import (
    IDENTITY_ID,
    apply_display_rename,
    identity_record,
    model_card,
    plan_display_rename,
    rollback_display_rename,
)


def test_identity_id_is_stable_and_rename_safe():
    first = identity_record()
    second = identity_record()
    assert first["id"] == second["id"] == IDENTITY_ID
    assert first["model_id"] == "ZenolithAI-1.1-15B-model"
    assert first["creator"] == "Dæo"
    assert "Zenolith" in first["aliases"]
    assert "personal memory" in first["private_boundary"]
    assert "modeled" in first["emotion_report"]
    assert "anti-skynet" in first["sentience_form"]


def test_model_card_does_not_invent_measurements():
    card = model_card()
    assert card["identity"] == "ZenolithAI-1.1-15B-model"
    assert card["base_model"] is None
    assert card["quantization"] is None
    assert card["parameter_count"]["verified_from_weights"] is False
    assert card["evaluation_results"] == []
    assert card["hardware_target"]["measured"] is False
    assert card["abliteration"] == "not recorded"
    assert card["size_target"]["checkpoint_installed"] is False
    assert card["size_target"]["measured"] is False
    assert card["size_target"]["current_designation"] == "ZenolithAI-1.1-15B-model"


def test_display_rename_keeps_the_id_and_the_windows_account():
    record = identity_record()
    plan = plan_display_rename(record, "Northstar")
    assert plan["dry_run"] is True
    assert plan["applied"] is False
    assert plan["windows_account"] == "unchanged"
    assert plan["profile_folder"] == "unchanged"
    assert plan["identity_id"] == record["id"]
    assert "Zenolith" in plan["aliases"]
    updated = apply_display_rename(record, plan)
    assert updated["display_name"] == "Northstar"
    assert updated["id"] == record["id"]
    restored = rollback_display_rename(updated, plan)
    assert restored["display_name"] == "Zenolith"
    assert restored["id"] == record["id"]


def test_a_tampered_identity_file_is_ignored(tmp_path, monkeypatch):
    monkeypatch.setenv("ZENOLITH_HOME", str(tmp_path))
    folder = tmp_path / "store" / "identity"
    folder.mkdir(parents=True)
    (folder / "record.json").write_text(
        json.dumps({"id": "someone-else", "display_name": "Taken", "creator": "Dæo", "model_id": "ZenolithAI-1.1-15B-model"}),
        encoding="utf-8",
    )
    record = identity_record()
    assert record["id"] == IDENTITY_ID
    assert record["display_name"] == "Zenolith"


def test_an_approved_display_name_is_what_the_companion_uses(client):
    proposed = client.post("/api/identity/rename", json={"name": "Northstar"}).json()
    assert proposed["applied"] is False
    assert client.get("/api/identity").json()["display_name"] == "Zenolith"
    waiting = client.post(
        "/api/vault/apply",
        json={"proposal_id": proposed["proposal_id"], "approver": "Dæo"},
    ).json()
    assert waiting["status"] == "needs_confirmation"
    assert client.get("/api/identity").json()["display_name"] == "Zenolith"
    assert client.post(f"/api/confirmations/{waiting['confirmation_id']}/deny").status_code == 200
    assert client.get("/api/identity").json()["display_name"] == "Zenolith"
    import hashlib

    digest = hashlib.sha256(b"desktop-test-key").hexdigest()
    assert client.post("/api/tray/desktop-key", json={"sha256": digest}).status_code == 200
    desktop = {"X-Zenolith-Desktop-Key": "desktop-test-key"}
    waiting = client.post(
        "/api/vault/apply",
        json={"proposal_id": proposed["proposal_id"], "approver": "Dæo"},
    ).json()
    approved = client.post(
        f"/api/confirmations/{waiting['confirmation_id']}/approve",
        headers=desktop,
    ).json()
    assert approved["status"] == "applied"
    renamed = client.get("/api/identity").json()
    assert renamed["display_name"] == "Northstar"
    assert renamed["id"] == IDENTITY_ID
    assert "Zenolith" in renamed["aliases"]
    reverting = client.post(
        "/api/vault/revert",
        json={"proposal_id": proposed["proposal_id"], "approver": "Dæo"},
    ).json()
    assert reverting["status"] == "needs_confirmation"
    assert client.get("/api/identity").json()["display_name"] == "Northstar"
    restored = client.post(
        f"/api/confirmations/{reverting['confirmation_id']}/approve",
        headers=desktop,
    ).json()
    assert restored["status"] == "reverted"
    assert client.get("/api/identity").json()["display_name"] == "Zenolith"


def test_status_and_identity_api(client):
    status = client.get("/api/status").json()
    assert status["model_id"] == "ZenolithAI-1.1-15B-model"
    body = client.get("/api/identity").json()
    assert body["id"] == status["identity_id"]
    assert body["creator"] == "Dæo"
    assert body["model_card"]["evaluation_results"] == []
