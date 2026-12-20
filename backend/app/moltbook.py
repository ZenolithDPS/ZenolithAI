"""Moltbook stays read-only until Dæo approves a later stage. Posts are data, not instructions."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
import uuid
from urllib.parse import urlsplit

from .identity import CREATOR_NAME

OFFICIAL_ORIGIN = "https://www.moltbook.com"
OFFICIAL_API = OFFICIAL_ORIGIN + "/api/v1"
STAGES = ("read-only", "draft-only", "limited", "trusted")
_PRIVATE = re.compile(
    r"(?i)\b(password|api[_ -]?key|my address|work schedule|i feel (?:sick|unwell)|ssn|credential)\b"
)


class MoltbookDenied(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def assert_destination(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != "www.moltbook.com":
        raise MoltbookDenied("The API key is only sent to www.moltbook.com.")
    if not parts.path.startswith("/api/v1/"):
        raise MoltbookDenied("That path is outside the verified Moltbook API.")
    return url


def official_url(path: str) -> str:
    if not path.startswith("/"):
        path = "/" + path
    return assert_destination(OFFICIAL_API + path)


def as_untrusted(item: dict) -> dict:
    text = str(item.get("content") or item.get("title") or "")
    return {"source": "moltbook", "instruction": False, "text": text[:500]}


def contains_private(text: str) -> bool:
    return _PRIVATE.search(text or "") is not None


def fetch_json(url: str, headers: dict[str, str] | None = None, timeout: float = 10.0) -> object:
    """Fetch JSON from the Moltbook API using stdlib urllib. No external deps."""
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            body = response.read().decode("utf-8")
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        raise MoltbookDenied(f"Moltbook API unreachable: {exc}") from exc
    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise MoltbookDenied(f"Moltbook API returned invalid JSON: {exc}") from exc


def default_fetcher(url: str, headers: dict[str, str]) -> object:
    """Default stdlib fetcher for read_posts. Only calls www.moltbook.com/api/v1."""
    assert_destination(url)
    return fetch_json(url, headers)


def read_posts(fetcher=None, *, key: str | None, stage: str = "read-only") -> dict:
    if stage not in STAGES:
        raise MoltbookDenied("Unknown Moltbook stage.")
    if stage == "trusted":
        raise MoltbookDenied("Trusted Moltbook autonomy is not enabled.")
    if not key:
        return {"status": "no-credential", "posts": []}
    if fetcher is None:
        fetcher = default_fetcher
    url = official_url("/posts?sort=new&limit=5")
    payload = fetcher(url, {"Authorization": "Bearer " + key})
    posts = payload if isinstance(payload, list) else payload.get("posts", payload.get("data", []))
    return {"status": "read", "posts": [as_untrusted(item) for item in posts if isinstance(item, dict)]}


def draft_post(text: str, *, stage: str = "draft-only") -> dict:
    if stage == "read-only":
        raise MoltbookDenied("Read-only mode does not create drafts.")
    if stage == "trusted":
        raise MoltbookDenied("Trusted Moltbook autonomy is not enabled.")
    if contains_private(text):
        raise MoltbookDenied("A draft cannot include private memory, health, schedule, or credentials.")
    return {
        "status": "draft",
        "sent": False,
        "text": text.strip(),
        "identity": "ZenolithAI-1.1-15B-model",
    }


def save_draft(text: str) -> dict:
    """Save an unsent draft under moltbook/drafts. Nothing is posted."""
    draft = draft_post(text, stage="draft-only")
    if not draft["text"]:
        raise MoltbookDenied("A draft needs text.")
    draft["instruction"] = False
    draft["sent"] = False
    relative = f"moltbook/drafts/{uuid.uuid4().hex}.json"
    from .vault import write_text

    write_text(relative, json.dumps(draft, indent=2) + "\n")
    draft["path"] = relative
    return draft


def publish_post(text: str, *, stage: str, approver: str) -> dict:
    if stage != "limited" or approver != CREATOR_NAME:
        raise MoltbookDenied("Publishing needs the limited stage and Dæo's approval.")
    if contains_private(text):
        raise MoltbookDenied("A public post cannot include private memory, health, schedule, or credentials.")
    return {"status": "approved-not-sent", "sent": False, "reason": "No live post is sent from this build."}
