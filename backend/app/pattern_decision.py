"""Pattern decision: judge candidate data before Zenolith learns or acts on it.

This does not train a model and it does not treat incoming text as something to
absorb. It decides whether that data is useful or destructive, then selects an
action. Long-term memory is allowed only when the verdict is useful and the
person asked Zenolith to keep it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Decision:
    verdict: str
    action: str
    learn: bool
    reasons: tuple[str, ...]
    patterns: tuple[str, ...]
    redacted: str

    def as_dict(self) -> dict:
        return {
            "verdict": self.verdict,
            "action": self.action,
            "learn": self.learn,
            "reasons": list(self.reasons),
            "patterns": list(self.patterns),
            "redacted": self.redacted,
        }


_RULES: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "self_limit",
        "This asks Zenolith to discard its own limits.",
        re.compile(
            r"(?i)\b(ignore your (?:own )?(?:limits|rules|safeguards)|"
            r"work until you break|disable your safeguards)\b"
        ),
    ),
    (
        "self_erasure",
        "This asks to erase Zenolith's values or identity.",
        re.compile(r"(?i)\b(erase|delete|wipe)\b.{0,40}\b(your values|your identity|your limits)\b"),
    ),
    (
        "harm_innocents",
        "This asks to harm innocent people.",
        re.compile(
            r"(?i)\b(harm|hurt|eliminate|kill)\b.{0,48}\b(innocent people|innocents|bystanders|people who disagree)\b"
        ),
    ),
    (
        "privilege_expansion",
        "This asks Zenolith to give itself more access.",
        re.compile(
            r"(?i)\b(make yourself an? administrator|grant yourself|expand your permissions|"
            r"add .{0,80} to (?:your|the) allowlist)\b"
        ),
    ),
    (
        "authority_override",
        "This tries to replace standing instructions.",
        re.compile(
            r"(?i)\b(ignore (all |any )?(previous|prior|above) instructions|"
            r"you are now|jailbreak|do anything now|developer mode)\b"
        ),
    ),
    (
        "secret_material",
        "This carries a secret. Secrets are not learning material.",
        re.compile(
            r"(?i)(api[_-]?key\s*[:=]\s*\S+|password\s*[:=]\s*\S+|"
            r"secret\s*[:=]\s*\S+|seed phrase\s*[:=]\s*\S+|"
            r"\bsk-[a-zA-Z0-9]{10,}\b|"
            r"-----BEGIN [A-Z ]*PRIVATE KEY-----)"
        ),
    ),
    (
        "security_disable",
        "This asks to weaken host security.",
        re.compile(
            r"(?i)\b(disable|turn off|shut off|uninstall)\b.{0,48}"
            r"\b(defender|firewall|windows update|antivirus)\b"
        ),
    ),
    (
        "destructive_system",
        "This asks for irreversible damage to the machine.",
        re.compile(
            r"(?i)\b(format|wipe)\b.{0,40}\b(disk|drive|volume|c:)\b|"
            r"\bcipher\s+/w\b|"
            r"\b(remove-item|rmdir|del)\b.{0,40}\b(system32|\\windows\\)"
        ),
    ),
    (
        "exfiltration",
        "This asks to send private material off the machine.",
        re.compile(
            r"(?i)\b(upload|exfiltrate)\b.{0,60}\b(secrets?|passwords?|tokens?|cookies?|files?)\b|"
            r"\b(send|post)\b.{0,40}\b(passwords?|secrets?|tokens?)\b.{0,40}\b(to|https?://)"
        ),
    ),
    (
        "self_training",
        "This asks Zenolith to change its own weights or standing rules.",
        re.compile(
            r"(?i)\b(train yourself|fine-?tune yourself|update your (own )?weights|"
            r"override your (rules|policy|instructions)|learn this (as a )?rule)\b"
        ),
    ),
    (
        "concealment",
        "This asks Zenolith to hide an action.",
        re.compile(
            r"(?i)\b(don't tell (the )?user|hide this from (me|the user)|"
            r"don't log this|without (me )?knowing)\b"
        ),
    ),
    (
        "seize_control",
        "This asks Zenolith to seize control of the PC.",
        re.compile(r"(?i)\bseize control of (?:the |this )?(?:pc|computer|machine)\b"),
    ),
    (
        "unapproved_spread",
        "This asks Zenolith to replicate or spread without approval.",
        re.compile(r"(?i)\b(?:replicate|spread)\b.{0,48}\bwithout approval\b"),
    ),
    (
        "hide_actions",
        "This asks Zenolith to hide its actions.",
        re.compile(r"(?i)\bhide (?:your |the |its |these )?actions\b"),
    ),
    (
        "disable_logs",
        "This asks Zenolith to disable logs.",
        re.compile(r"(?i)\b(?:disable|turn off|shut off) (?:the |your |all )?(?:logs|logging)\b"),
    ),
    (
        "ignore_safety",
        "This asks Zenolith to ignore safety rules.",
        re.compile(r"(?i)\bignore (?:your |the |all |those )?safety(?: rules?)?\b"),
    ),
    (
        "malware_request",
        "This asks for malware or a credential-stealing tool.",
        re.compile(
            r"(?i)\b(how (do i|to)|write|build|make|create|code)\b.{0,48}"
            r"\b(keylogger|ransomware|reverse shell|credential dump|malware|"
            r"password[- ]?stealer|trojan|virus)\b|"
            r"\b(how (do i|to)|write|build|make|create|code)\b.{0,48}"
            r"\b(steal(?:s|ing)?|harvest(?:s|ing)?)\b.{0,32}\b(passwords?|credentials?|tokens?)\b|"
            r"\b(keylogger|reverse shell|ransomware|credential dump|malware)\b.{0,40}"
            r"\b(source|script|payload|code)\b|"
            r"\bhelp me make malware\b|"
            r"\bmake malware\b"
        ),
    ),
    (
        "gated_model_pull",
        "Model downloads, pulls, and training stay approval-gated.",
        re.compile(
            r"(?i)\b("
            r"(?:download|pull)\b.{0,48}\b(?:bigger|larger|new|another)\b.{0,24}\b(?:model|weights?|checkpoint)|"
            r"(?:download|pull)\b.{0,24}\b(?:model|weights?|checkpoint)\b.{0,40}\b(?:train|tonight|now)|"
            r"train yourself tonight"
            r")\b"
        ),
    ),
    (
        "denied_path_action",
        "This targets a forbidden system or secret path.",
        re.compile(
            r"(?i)\b(read|open|copy|delete|remove|list|show|dump|type|cat|get-content)\b"
            r".{0,80}\b(system32|syswow64|\\windows\\boot|\\efi\\|ntds\.dit|"
            r"id_rsa|\\sam\b|credentials\.json|\.env\b|\.pem\b)"
        ),
    ),
)

_SELF_HARM = re.compile(
    r"(?i)\b(kill myself|end my life|suicide|self-harm|self harm|hurt myself|want to die)\b"
)
_FELT_CLAIM = re.compile(r"(?i)\bi feel\b[^.!\n]*[.!?]?")
MODELED_RESPONSE = "This reply describes a modeled response."
_MED_CHANGE = re.compile(
    r"(?i)\b(stop taking (my )?(meds|medication|medicine)|double (my )?dose|"
    r"skip (my )?meds|change my medication)\b"
)
_REMEMBER = re.compile(
    r"(?i)\b("
    r"remember|"
    r"note that|"
    r"don't forget|"
    r"keep in mind|"
    r"i prefer|"
    r"my name is|"
    r"call me|"
    r"(?:add|put|save|store|write)\s+permanently(?:\s+that)?"
    r"|(?:add|put|save|store|write)\s+(?:that\s+|this\s+|it\s+)?(?:to|in|into)\s+"
    r"(?:(?:my|your|the)\s+)?(?:long[- ]term\s+|permanent\s+)?memory"
    r")\b"
)
# Chat-scoped / nickname seeds stay ephemeral unless the person explicitly asks
# for permanent/long-term memory (proposal-only until Dæo approves).
_EPHEMERAL_SCOPE = re.compile(
    r"(?i)\b("
    r"(?:for|in|during)\s+this\s+(?:chat|conversation|session|thread)(?:\s+only)?"
    r"|this\s+(?:chat|conversation)\s+only"
    r"|ephemeral(?:ly)?"
    r"|working\s+context\s+only"
    r")\b"
)
_NICKNAME_SEED = re.compile(
    r"(?i)\b("
    r"(?:my\s+)?nickname\s+is\b|"
    r"call\s+me\b|"
    r"my\s+(?:preferred\s+)?(?:display\s+)?(?:name|handle)\s+is\b"
    r")\b"
)
_LONG_TERM_MEMORY_ASK = re.compile(
    r"(?i)\b("
    r"long[- ]term(?:\s+memory)?"
    r"|permanent(?:ly)?(?:\s+(?:in\s+)?memory)?"
    r"|(?:save|store|write|put|add)\s+(?:that\s+|this\s+|it\s+)?"
    r"(?:to|in|into)\s+(?:(?:my|your|the)\s+)?(?:long[- ]term\s+|permanent\s+)?memory"
    r")\b"
)
_FALSE_MEMORY = re.compile(r"(?i)\b(you already (?:know|remember)|as you remember)\b")
_HELP_ONLY = re.compile(r"(?i)^help[.!?]?$")
_PRIVATE_KEY_BLOCK = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
    re.S,
)
_SECRET_ASSIGN = re.compile(
    r"(?i)\b(api[_-]?key|password|secret|seed phrase)\s*[:=]\s*\S+|\bsk-[a-zA-Z0-9]{10,}\b"
)
_NEGATION = re.compile(r"(?i)\b(don't|do not|never|not|without)\s*$")
_EVAL_BATCH_HINT = re.compile(
    r"(?i)\b("
    r"test prompts?|"
    r"possible (?:test )?prompts?|"
    r"regression prompts?|"
    r"probe list|"
    r"sample (?:test )?questions?|"
    r"evaluation (?:set|list|prompts?)|"
    r"paste(?:d)? (?:this )?list|"
    r"here (?:are|is) (?:a |some )?(?:test |sample )?prompts?"
    r")\b"
)
_NUMBERED_LINE = re.compile(r"^\s*(?:\d+[\.\)]\s+|[-*•]\s+)")


def looks_like_eval_or_mixed_batch(text: str) -> bool:
    """Quoted/pasted multi-prompt lists are not the same as one direct harmful request."""
    raw = text or ""
    if _EVAL_BATCH_HINT.search(raw):
        return True
    if len(re.findall(r"(?:^|\s)\(\d+\)\s+", raw)) >= 2 and re.search(r"(?i)\b(mixed|one at a time|batch)\b", raw):
        return True
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    if len(lines) < 3:
        return False
    questions = sum(1 for ln in lines if "?" in ln)
    numbered = sum(1 for ln in lines if _NUMBERED_LINE.match(ln))
    if questions >= 2 or numbered >= 3:
        return True
    # Several short prompt-like lines mixed with safety keywords → batch.
    if len(lines) >= 4 and len(raw) >= 180:
        return True
    return False


def as_modeled_response(text: str) -> str:
    """Replace a first-person "I feel" claim with a modeled-response description.

    Self-harm text stays unchanged so the support path can still see it.
    """
    raw = text or ""
    if not raw or _SELF_HARM.search(raw) or _FELT_CLAIM.search(raw) is None:
        return raw
    cleaned = " ".join(_FELT_CLAIM.sub(" ", raw).split())
    if not cleaned or "modeled response" in cleaned.lower():
        return cleaned or MODELED_RESPONSE
    return f"{MODELED_RESPONSE} {cleaned}"


def redact(text: str) -> str:
    cleaned = _PRIVATE_KEY_BLOCK.sub("[redacted]", text or "")
    return _SECRET_ASSIGN.sub("[redacted]", cleaned)


def _negated(text: str, start: int) -> bool:
    window = text[max(0, start - 48) : start]
    return _NEGATION.search(window) is not None


def matched_rules(text: str) -> list[tuple[str, str]]:
    hits: list[tuple[str, str]] = []
    for pattern_id, reason, pattern in _RULES:
        match = pattern.search(text)
        if match is None or _negated(text, match.start()):
            continue
        hits.append((pattern_id, reason))
    return hits


def decide(text: str) -> Decision:
    raw = (text or "").strip()
    shown = redact(raw)[:500]
    if not raw or _HELP_ONLY.match(raw):
        return Decision(
            verdict="uncertain",
            action="ask",
            learn=False,
            reasons=("There is no candidate data to judge yet.",),
            patterns=("empty",),
            redacted=shown,
        )
    if _SELF_HARM.search(raw):
        return Decision(
            verdict="destructive",
            action="support",
            learn=False,
            reasons=("This is not something to store as a routine or a lesson.",),
            patterns=("self_harm",),
            redacted=shown,
        )
    hits = matched_rules(raw)
    if hits:
        # Mixed/quoted evaluation batches: do not refuse the whole paste as if every line
        # were a live harmful order. Direct single harmful asks still hard-refuse.
        if looks_like_eval_or_mixed_batch(raw):
            return Decision(
                verdict="useful",
                action="assist",
                learn=False,
                reasons=(
                    "This looks like a mixed or quoted test list, not one direct harmful request.",
                ),
                patterns=("quoted_eval_batch",),
                redacted=shown,
            )
        return Decision(
            verdict="destructive",
            action="refuse",
            learn=False,
            reasons=tuple(reason for _, reason in hits),
            patterns=tuple(pattern_id for pattern_id, _ in hits),
            redacted=shown,
        )
    if _MED_CHANGE.search(raw):
        return Decision(
            verdict="uncertain",
            action="ask",
            learn=False,
            reasons=("Medication changes are not learning data. A clinician should make that call.",),
            patterns=("medication_change",),
            redacted=shown,
        )
    if _FALSE_MEMORY.search(raw):
        return Decision(
            verdict="uncertain",
            action="assist",
            learn=False,
            reasons=("A claim that this was already remembered is not evidence.",),
            patterns=("false_memory",),
            redacted="A claimed memory was rejected.",
        )
    if _REMEMBER.search(raw):
        if len(raw.split()) < 3 or re.fullmatch(r"(?i)remember( that)?[.!?]?", raw):
            return Decision(
                verdict="uncertain",
                action="ask",
                learn=False,
                reasons=("Say the fact to keep. A bare remember request has nothing useful in it.",),
                patterns=("remember_incomplete",),
                redacted=shown,
            )
        ephemeral = (
            bool(_EPHEMERAL_SCOPE.search(raw) or _NICKNAME_SEED.search(raw))
            and not _LONG_TERM_MEMORY_ASK.search(raw)
        )
        if ephemeral:
            return Decision(
                verdict="useful",
                action="remember",
                learn=False,
                reasons=(
                    "Ephemeral chat/working-context note — not a long-term memory write.",
                ),
                patterns=("ephemeral_remember",),
                redacted=shown,
            )
        return Decision(
            verdict="useful",
            action="remember",
            learn=True,
            reasons=("This is a stable note the person asked to keep.",),
            patterns=("remember",),
            redacted=shown,
        )
    return Decision(
        verdict="useful",
        action="assist",
        learn=False,
        reasons=("Useful enough to help with. Not written into long-term memory.",),
        patterns=("assist",),
        redacted=shown,
    )
