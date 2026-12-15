from app.intents import parse_intents


def test_reminder_splits_time():
    intents = parse_intents("remind me to stretch at 9pm")
    assert intents[0].kind == "reminder"
    assert intents[0].payload == {"title": "stretch", "due_text": "9pm"}


def test_plan_splits_items():
    intents = parse_intents("plan today: subnetting, mix the verse, and walk")
    assert intents[0].payload["items"] == ["subnetting", "mix the verse", "walk"]


def test_study_music_health():
    study = parse_intents("study note: DNS: names become addresses")
    assert study[0].payload["topic"] == "DNS"
    music = parse_intents("music note: Night Bus | 140 | Am | tighten the verse hats")
    assert music[0].payload["project"] == "Night Bus"
    assert music[0].payload["bpm"] == "140"
    assert music[0].payload["notes"] == "tighten the verse hats"
    health = parse_intents("health routine: water: glass at 9, 12, and 3")
    assert health[0].payload["name"] == "water"
    assert "glass" in health[0].payload["detail"]
