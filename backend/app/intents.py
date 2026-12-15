"""Turn a useful message into local actions. Destructive messages never reach this."""

from __future__ import annotations

import re
from dataclasses import dataclass

_REMIND = re.compile(r"(?i)^remind me (?:to )?(.+?)[.!?]?$")
_PLAN = re.compile(r"(?i)^plan (?:my |the |to)?day[:\s]+(.+)$")
_STUDY = re.compile(r"(?i)^study note[:\s]+(.+)$")
_MUSIC = re.compile(r"(?i)^music note[:\s]+(.+)$")
_HEALTH = re.compile(r"(?i)^health routine[:\s]+(.+)$")
_LIST = re.compile(r"(?i)^list files in\s+(.+)$")
_READ = re.compile(r"(?i)^read file\s+(.+)$")
_WRITE = re.compile(r"(?i)^(?:write|edit) own file\s+(.+?)\s+::\s+(.+)$", re.S)
_FIND = re.compile(r"(?i)^find own file\s+(.+)$")
_DISK = re.compile(r"(?i)^(disk space|how full is (?:my |the )?disk)[.!?]?$")


@dataclass(frozen=True)
class Intent:
    kind: str
    payload: dict


def _split_items(blob: str) -> list[str]:
    parts = re.split(r",|\band\b", blob)
    return [part.strip(" .") for part in parts if part.strip(" .")]


def parse_intents(text: str) -> list[Intent]:
    raw = (text or "").strip()
    found: list[Intent] = []
    reminder = _REMIND.match(raw)
    if reminder:
        body = reminder.group(1).strip()
        title, due = body, ""
        if " at " in body:
            title, due = body.rsplit(" at ", 1)
        found.append(Intent("reminder", {"title": title.strip(), "due_text": due.strip()}))
    plan = _PLAN.match(raw)
    if plan:
        found.append(Intent("plan", {"items": _split_items(plan.group(1))}))
    study = _STUDY.match(raw)
    if study:
        body = study.group(1).strip()
        topic, _, notes = body.partition(":")
        if notes.strip():
            found.append(Intent("study", {"topic": topic.strip(), "notes": notes.strip()}))
        else:
            found.append(Intent("study", {"topic": body[:80], "notes": body}))
    music = _MUSIC.match(raw)
    if music:
        parts = [part.strip() for part in music.group(1).split("|")]
        if len(parts) >= 4:
            project, bpm, musical_key, notes = parts[0], parts[1], parts[2], " ".join(parts[3:]).strip()
        else:
            project, bpm, musical_key, notes = "session", "", "", " ".join(parts).strip()
        found.append(
            Intent(
                "music",
                {"project": project or "session", "bpm": bpm, "musical_key": musical_key, "notes": notes},
            )
        )
    health = _HEALTH.match(raw)
    if health:
        body = health.group(1).strip()
        name, _, detail = body.partition(":")
        found.append(
            Intent(
                "health",
                {"name": name.strip() if detail else "routine", "detail": detail.strip() or body},
            )
        )
    listing = _LIST.match(raw)
    if listing:
        found.append(Intent("list_files", {"path": listing.group(1).strip().strip('"')}))
    reading = _READ.match(raw)
    if reading:
        found.append(Intent("read_file", {"path": reading.group(1).strip().strip('"')}))
    editing = _WRITE.match(raw)
    if editing:
        found.append(
            Intent(
                "write_own_file",
                {"path": editing.group(1).strip().strip('"'), "text": editing.group(2)},
            )
        )
    finding = _FIND.match(raw)
    if finding:
        found.append(Intent("find_own_file", {"query": finding.group(1).strip()}))
    if _DISK.match(raw):
        found.append(Intent("disk", {}))
    return found


def memory_category(text: str) -> str:
    lowered = text.lower()
    if any(word in lowered for word in ("fl studio", "ableton", "bpm", "mix", "daw", "midi")):
        return "music"
    if any(word in lowered for word in ("stretch", "sleep", "water", "routine", "walk")):
        return "health"
    if any(word in lowered for word in ("study", "subnet", "cert", "osi", "dns")):
        return "study"
    if any(word in lowered for word in ("remind", "plan", "today")):
        return "planning"
    return "note"
