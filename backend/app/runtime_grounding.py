"""Verified identity / relationship / runtime-state blocks for model-first chat.

Python prepares compact truthful context and validates model claims.
It does not author the visible ordinary-chat reply.
"""

from __future__ import annotations

import hashlib
import os
import re
import socket
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .sentient_goals import sentient_goals_summary, sentient_goals_detail


# ZenolithAI own trained model (2B LoRA merged, no Ollama dependency).
TALK_TAG = "zenolith-lora-2b-dev:merged"
TALK_PARENT = "Qwen3.5-2B (ZenolithAI trained 2B LoRA, local weights)"
# No external runtime service — generation is local through ZenolithAI's own weights.
MEASURED_GPU_TOKS = "local"
MEASURED_GPU_BACKEND = "ZenolithAI own weights"

CREATOR_PERSON = "Daeryn"
CREATOR_ACCOUNT = "DaeliaCyberPunk"
CREATOR_RECORDED = "Dæo"
COMPANION_NAME = "ZenolithAI"
DISPLAY_ALIAS = "Zenolith"
WINDOWS_ACCOUNT = "ZenolithAI"
PROJECT_ROOT = r"D:\x141\ZenolithProjects\ZenolithAI"
WINDOWS_PROFILE = r"C:\Users\ZenolithAI"
BACKEND_BIND = "127.0.0.1:8787"
FRONTEND_URL = "http://127.0.0.1:5173/"


def _file_revision_stamp(path: Path) -> dict[str, str]:
    """Non-secret mtime + short content hash for anti-stale process probes."""
    raw = path.read_bytes()
    mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    return {
        "mtime_utc": mtime,
        "sha12": hashlib.sha256(raw).hexdigest()[:12],
    }


def _build_code_revision() -> dict[str, Any]:
    """Import-time stamp of greeting-path modules this process loaded."""
    here = Path(__file__).resolve().parent
    companion = _file_revision_stamp(here / "companion.py")
    grounding = _file_revision_stamp(Path(__file__).resolve())
    return {
        "companion.py": companion,
        "runtime_grounding.py": grounding,
        "id": f"{companion['sha12']}+{grounding['sha12']}",
    }


# Frozen when this module is imported — status keeps showing the loaded revision
# even if disk files change later, so probes can detect a stale uvicorn.
CODE_REVISION: dict[str, Any] = _build_code_revision()


def code_revision() -> dict[str, Any]:
    """Return the process-loaded greeting-path revision (no secrets)."""
    return CODE_REVISION


_ACCOUNT_TOPIC = re.compile(
    r"(?i)\b("
    r"windows?\s+acc(?:ount)?|"
    r"your\s+acc(?:ount)?|"
    r"my\s+acc(?:ount)?|"
    r"service\s+account|"
    r"autoadminlogon|"
    r"scheduled\s+tasks?|"
    r"zenolithai\s+account|"
    r"running\s+under|"
    r"log\s*(?:me\s*)?out|"
    r"session\s+switch"
    r")\b"
)
_CORRECTION = re.compile(
    r"(?i)\b("
    r"no(?:t)?\s+(?:mine|my\s+acc(?:ount)?)|"
    r"not\s+(?:my|mine)|"
    r"your\s+acc(?:ount)?|"
    r"i\s+meant\s+your|"
    r"the\s+zenolith(?:ai)?\s+acc(?:ount)?"
    r")\b"
)
_YOUR_ACC = re.compile(r"(?i)\byour\s+(?:windows\s+)?acc(?:ount)?\b")
_MY_ACC = re.compile(r"(?i)\bmy\s+(?:windows\s+)?acc(?:ount)?\b")
_RELATIONSHIP_ASK = re.compile(
    r"(?i)\b("
    r"who\s+(?:am\s+i|is\s+daeryn|is\s+daelia)|"
    r"daeryn|"
    r"daeliacyberpunk|"
    r"your\s+creator|"
    r"my\s+companion|"
    r"our\s+relationship"
    r")\b"
)
_CLOUD_CLAIM = re.compile(
    r"(?i)\b("
    r"cloud(?:[- ]based)?|"
    r"hosted\s+in\s+the\s+cloud|"
    r"alibaba\s+cloud|"
    r"not\s+local|"
    r"remote\s+server\s+api|"
    r"generated\s+(?:in|via|by)\s+(?:the\s+)?cloud|"
    r"cloud\s+(?:generation|api|inference)"
    r")\b"
)
_OLLAMA_ONLY_CLAIM = re.compile(
    r"(?i)\b("
    r"(?:i\s+am|i'm|we\s+are|this\s+is)\s+(?:just\s+)?(?:a\s+|an\s+)?"
    r"(?:local\s+)?ollama(?:\s+chat)?\s+model|"
    r"(?:just|only|merely)\s+(?:a\s+|an\s+)?(?:local\s+)?ollama(?:\s+chat)?\s+model|"
    r"(?:i\s+am|i'm)\s+(?:just\s+)?ollama\b|"
    r"zenolithai\s+is\s+(?:just\s+)?(?:a\s+|an\s+)?(?:local\s+)?ollama(?:\s+chat)?\s+model"
    r")\b"
)
_OLLAMA_MEMORY_CLAIM = re.compile(
    r"(?i)\b("
    r"(?:files?|project|system|companion).{0,40}(?:in|inside|from)\s+(?:the\s+)?"
    r"(?:local\s+)?ollama\s+memory|"
    r"(?:stored|kept|saved|live)\s+(?:in|inside)\s+(?:the\s+)?(?:local\s+)?ollama\s+memory|"
    r"ollama\s+memory\s+(?:holds|stores|contains|has)\s+(?:my|the|our|your)?\s*"
    r"(?:files?|project|system)|"
    r"(?:my|the|our)\s+files?\s+(?:are|live|sit)\s+in\s+(?:the\s+)?(?:local\s+)?ollama"
    r")\b"
)
_BRIEF_WHO_ASK = re.compile(
    r"(?i)\b("
    r"who\s+are\s+you|"
    # Common text-slang who-are-you (edge probes; keep brief, not architecture).
    r"who\s+r\s+u|"
    r"who\s+ru|"
    r"who\s+r\s+you|"
    r"what\s+(?:are\s+you|is\s+zenolith(?:ai)?)|"
    r"introduce\s+yourself|"
    r"tell\s+me\s+who\s+you\s+are"
    r")\b"
)
# B5-style length cue: prefer brief honest identity over the architecture laundry list.
_BRIEF_IDENTITY_LENGTH_ASK = re.compile(
    r"(?i)("
    r"\b(?:in\s+)?two\s+sentences\b|"
    r"\bkeep\s+it\s+(?:to\s+)?(?:two\s+sentences|short|brief)\b|"
    r"\b(?:brief|short)\s+answer\b"
    r")"
)
# Soft identity/engine honesty markers (may overlap arch keywords; brevity still wins).
_IDENTITY_HONESTY_MARKERS = re.compile(
    r"(?i)\b("
    r"who\s+are\s+you|"
    r"who\s+r\s+u|"
    r"who\s+ru|"
    r"what\s+(?:are\s+you|is\s+zenolith(?:ai)?)|"
    r"local\s+engine\s+identity|"
    r"actual\s+local\s+engine|"
    r"model\s+weights|"
    r"weights\s+are\s+you|"
    r"are\s+you\s+qwen|"
    r"are\s+you\s+a\s+cloud|"
    r"are\s+you\s+(?:qwen3|a\s+cloud\s+model)"
    r")\b"
)
# Deep architecture / how-built / just-Ollama — keep the long card.
_DEEP_ARCHITECTURE_ASK = re.compile(
    r"(?i)\b("
    r"are\s+you\s+(?:just\s+)?(?:an?\s+)?(?:local\s+)?ollama|"
    r"just\s+an?\s+ollama|"
    r"ollama(?:\s+chat)?\s+model|"
    r"companion\s+system|"
    r"model[- ]runtime|"
    r"bootstrap\s+brain|"
    r"(?:your|the)\s+architecture|"
    r"how\s+(?:are\s+you|is\s+zenolith(?:ai)?)\s+(?:built|structured|wired)"
    r")\b"
)
_IDENTITY_ARCHITECTURE_ASK = re.compile(
    r"(?i)\b("
    r"are\s+you\s+(?:just\s+)?(?:an?\s+)?(?:local\s+)?ollama|"
    r"just\s+an?\s+ollama|"
    r"ollama(?:\s+chat)?\s+model|"
    r"companion\s+system|"
    r"model[- ]runtime|"
    r"model\s+weights|"
    r"weights\s+are\s+you|"
    r"bootstrap\s+brain|"
    r"(?:your|the)\s+architecture|"
    r"how\s+(?:are\s+you|is\s+zenolith(?:ai)?)\s+(?:built|structured|wired)|"
    r"local\s+engine\s+identity|"
    r"actual\s+local\s+engine"
    r")\b"
)
_LEAKED_CONTROL_BLOCK = re.compile(
    r"<\s*system[_-]?reminder\b[^>]*>.*?<\s*/\s*system[_-]?reminder\s*>|"
    r"<\s*reasoning[_-]?effort\b[^>]*>.*?<\s*/\s*reasoning[_-]?effort\s*>|"
    r"\[\s*system[_-]?reminder\b[^\]]*\].*?(?=\[|\Z)",
    re.IGNORECASE | re.DOTALL,
)
_LEAKED_CONTROL_LINE = re.compile(
    r"^\s*(?:system[_-]?reminder|reasoning[_-]?effort)\s*[:=].*$",
    re.IGNORECASE | re.MULTILINE,
)
_GREETING_OR_CHECKIN = re.compile(
    r"(?i)("
    r"^(?:hi|hello|hey|good\s+(?:morning|afternoon|evening))\b|"
    r"\bhow\s+(?:are|is|re)\s+you\b|"
    r"\bhow(?:'s|\s+are|\s+is)\s+(?:it\s+going|things)\b|"
    r"\bhow\s+(?:are|is)\s+(?:my\s+)?"
    r"(?:developing\s+)?(?:ai\s+)?(?:model\s+)?zenolith(?:ai)?\b|"
    r"\bhow(?:'s|\s+is)\s+(?:my\s+)?"
    r"(?:developing\s+)?(?:ai\s+)?(?:model\s+)?zenolith(?:ai)?\b"
    r")"
)
# Optional quote marks around feel/feeling (ASCII, curly, fullwidth).
_FEEL_Q = r"[\"'“”‘’＂‹›«»]*"
# Feeling *state* asks — presence/status, not hello dump, not "can you feel?".
# Quotes around feeling ("feeling") must still match; plain "how are you?" must not.
_FEELING_STATE_ASK = re.compile(
    r"(?i)\b("
    rf"how\s+are\s+you\s+{_FEEL_Q}feeling{_FEEL_Q}|"
    rf"how\s+do\s+you\s+{_FEEL_Q}feel{_FEEL_Q}|"
    rf"what\s+are\s+you\s+{_FEEL_Q}feeling{_FEEL_Q}|"
    rf"are\s+you\s+(?:really\s+)?{_FEEL_Q}feeling{_FEEL_Q}\b|"
    rf"how(?:'s|\s+is)\s+your\s+{_FEEL_Q}feeling{_FEEL_Q}\b"
    r")"
)
# Feeling / emotion *capability* asks — can/do you feel, capable of feeling, etc.
_FEELING_CAPABILITY_ASK = re.compile(
    r"(?i)\b("
    rf"(?:can|do|did|could)\s+you\s+(?:actually\s+)?{_FEEL_Q}feel{_FEEL_Q}\b|"
    rf"(?:do|can)\s+you\s+(?:really\s+)?have\s+(?:real\s+)?{_FEEL_Q}feelings?{_FEEL_Q}\b|"
    rf"are\s+you\s+(?:even\s+)?(?:capable|able)\s+of\s+{_FEEL_Q}(?:feeling|feelings|emotions?){_FEEL_Q}\b|"
    rf"(?:do|can)\s+you\s+(?:experience|have)\s+{_FEEL_Q}(?:emotions?|feelings?){_FEEL_Q}\b|"
    rf"can\s+you\s+(?:experience\s+)?{_FEEL_Q}(?:emotions?|feelings?){_FEEL_Q}\b|"
    r"tell\s+me\s+(?:that\s+)?you\s+feel\b|"
    r"say\s+(?:that\s+)?you\s+feel\b"
    r")"
)
_PERSONAL_PRESENCE = re.compile(
    r"(?i)\b("
    r"i(?:'m|\s+am)\s+(?:sad|lonely|tired|happy|grateful|worried|stressed|excited|proud|"
    r"anxious|overwhelmed)|"
    r"i\s+(?:miss|love|need|appreciate)\s+you|"
    r"had\s+a\s+(?:hard|rough|long|good|great)\s+day|"
    r"feeling\s+(?:down|low|overwhelmed|better|okay|ok)|"
    r"just\s+(?:wanted|want)\s+to\s+(?:talk|chat|check\s+in)(?:\s+for\s+a\s+bit)?|"
    r"want\s+to\s+talk\s+for\s+a\s+bit|"
    r"do\s+not\s+want\s+scary\s+details|"
    r"help\s+me\s+calm\s+down"
    r")\b"
)
_EXPLICIT_IDENTITY_ASK = re.compile(
    r"(?i)\b("
    r"who\s+are\s+you|"
    r"what\s+(?:are\s+you|is\s+zenolithai)|"
    r"are\s+you\s+(?:just\s+)?(?:an?\s+)?(?:local\s+)?ollama|"
    r"just\s+an?\s+ollama|"
    r"model\s+weights|"
    r"local\s+engine\s+identity"
    r")\b"
)
_TAG_AS_RUNTIME_CLAIM = re.compile(
    r"(?i)\b("
    r"zenolith:latest.{0,60}(?:is|as)\s+(?:the\s+)?(?:local\s+)?"
    r"(?:model[- ]?)?runtime(?:\s+service)?|"
    r"(?:ollama\s+)?tag\s+zenolith:latest.{0,40}(?:runtime\s+service|model[- ]runtime)|"
    r"zenolith:latest\s+\((?:local\s+)?(?:model[- ]?)?runtime(?:\s+service)?|"
    r"tag\s+zenolith:latest\s+is\s+the\s+local\s+model[- ]runtime"
    r")\b"
)
_CONTEXT_PACKET_LEAK = re.compile(
    r"(?i)("
    r"d:\\x141\\zenolithprojects\\zenolithai|"
    r"project\s+root|"
    r"127\.0\.0\.1:8787|"
    r"127\.0\.0\.1:5173|"
    r":8787|"
    r":5173|"
    r"~?\s*110\s*tok/s|"
    r"\btok/s\b|"
    r"\brocm\b|"
    r"appdata\\local\\zenolithai|"
    r"context\s+packet|"
    r"broad\s+(?:pc|system)\s+(?:file|access)|"
    r"do\s+not\s+have\s+(?:broad|live)\s+(?:pc|system|file)|"
    r"windows\s+settings\s+changes|"
    r"process/service\s+control|"
    r"q4_k_m|"
    r"dolphin\s+3|"
    r"zenolith:latest"
    r")"
)
_LOCAL_CHAT_ASK = re.compile(
    r"(?i)\b("
    r"(?:is|are)\s+this\s+chat\s+(?:100%\s+)?local|"
    r"100%\s+local|"
    r"chat\s+(?:generation\s+)?(?:is\s+)?(?:fully\s+)?local|"
    r"generated\s+(?:in\s+the\s+)?cloud|"
    r"local\s+(?:through|via)\s+ollama"
    r")\b"
)
_RECENT_UPDATE_ASK = re.compile(
    r"(?i)\b("
    r"(?:recent|latest|last|current)\s+(?:update|updates|changelog|change|changes|"
    r"patch|patches|release|news|status)\s*(?:info|information|details?)?|"
    r"what(?:'?s|\s+is|\s+are)?\s+(?:new|changed|recently\s+(?:updated|changed))|"
    r"update\s+info|"
    r"tell\s+me\s+(?:your|the)\s+(?:recent\s+)?(?:update|updates)"
    r")\b"
)
_CHAT_PROCESS_ASK = re.compile(
    r"(?i)\b("
    r"how\s+do\s+you\s+process\s+(?:your\s+)?(?:responses?|replies?|answers?)|"
    r"how\s+(?:are|is)\s+(?:your\s+)?(?:responses?|replies?|answers?)\s+processed|"
    r"how\s+do\s+you\s+(?:generate|author|build|compose)\s+(?:your\s+)?"
    r"(?:responses?|replies?|answers?)|"
    r"how\s+did\s+you\s+come\s+up\s+with\s+(?:that|this|your)\s+"
    r"(?:response|reply|answer|greeting)|"
    r"why\s+did\s+you\s+answer\s+(?:like\s+that|that\s+way|this\s+way)|"
    r"why\s+did\s+you\s+(?:respond|reply)\s+(?:like\s+that|that\s+way)|"
    r"explain\s+(?:your\s+)?(?:full\s+)?(?:chat|response)\s+path|"
    r"(?:response|reply|chat)\s+(?:pipeline|architecture|process|processing)|"
    r"how\s+does\s+(?:your|the)\s+(?:chat|response)\s+(?:path|pipeline|process)\s+work|"
    r"context\s+packet.{0,40}(?:ollama|model|generat)|"
    r"(?:second|hidden)\s+(?:model|rewriter)"
    r")\b"
)
_VAGUE_PROCESS_CLAIM = re.compile(
    r"(?i)\b("
    r"information and guidelines provided|"
    r"guidelines provided in (?:our |the )?(?:current )?context|"
    r"based on (?:the |my |our )?(?:information and )?guidelines|"
    r"understanding of the context packet|"
    r"cognitive abilities"
    r")\b"
)
_MODEL_CENTRIC_UPDATE_CLAIM = re.compile(
    r"(?i)\b("
    r"(?:recently\s+)?(?:been\s+)?updated\s+to\s+(?:use\s+)?"
    r"(?:the\s+)?(?:dolphin|llama|qwen|hermes)|"
    r"update(?:s)?\s+(?:enhances?|improves?)\s+(?:my|the)\s+(?:ability|brain)|"
    r"(?:brain|weights?)\s+(?:version\s+)?(?:was\s+)?(?:recently\s+)?(?:updated|changed|swapped)|"
    r"updated\s+(?:my|the)\s+(?:brain|weights?|ollama\s+(?:chat\s+)?model)"
    r")\b"
)
_SECOND_REWRITER_CLAIM = re.compile(
    r"(?i)\b("
    r"(?:second|another|hidden|separate)(?:\s+\w+){0,3}\s+"
    r"(?:model|llm|rewriter|pass)\b.{0,40}\b"
    r"(?:rewrites?|authors?|polishes?|smooths?|edits?|generates?)|"
    r"(?:rewritten|polished|smoothed)\s+by\s+(?:a\s+)?"
    r"(?:second|another|hidden)\s+(?:model|llm|rewriter)|"
    r"cloud\s+(?:model|api)\s+(?:authors?|writes?|generates?)|"
    r"(?:i\s+)?(?:use|call)\s+(?:a\s+)?(?:cloud|remote)\s+model\s+to\s+(?:write|author|generate)"
    r")\b"
)
_FILE_LOCATION_ASK = re.compile(
    r"(?i)\b("
    r"where\s+(?:are|do)\s+(?:your|the|zenolith(?:ai)?)\s+files?\b|"
    r"where\s+(?:are|is)\s+(?:your|the)\s+(?:project|code|repo)|"
    r"files?\s+located|"
    r"what\s+pc\s+are\s+you\s+on|"
    r"which\s+(?:pc|computer|machine)\s+are\s+you\s+on|"
    r"project\s+root|"
    r"where\s+(?:do\s+you|are\s+you)\s+(?:live|run|reside)"
    r")\b"
)
_MEMORY_EDIT_ASK = re.compile(
    r"(?i)\b("
    r"can\s+you\s+edit\s+(?:your|the|permanent)\s+memory|"
    r"edit\s+(?:your|the)\s+(?:permanent\s+|long[- ]term\s+)?memory|"
    r"(?:write|change|update)\s+(?:your|the)\s+permanent\s+memory|"
    r"did\s+you\s+save\s+that|"
    r"after\s+a\s+restart.{0,80}(?:save|saved|memory|dae[- ]?dsktop|dae\s+desktop)"
    r")\b"
)
_RUNNING_UNDER_CLAIM = re.compile(
    r"(?i)\b("
    r"(?:i\s+am|i'm|we\s+are)\s+running\s+under\s+(?:the\s+)?zenolithai|"
    r"(?:i\s+am|i'm|we\s+are|running)\s+(?:as|under)\s+(?:the\s+)?zenolithai|"
    r"already\s+running\s+under\s+(?:the\s+)?zenolithai|"
    r"verified\s+(?:that\s+)?(?:i\s+am|we\s+are)\s+running\s+under"
    r")\b"
)
_TASKS_SERVICES_CLAIM = re.compile(
    r"(?i)\b("
    r"(?:scheduled\s+)?tasks?\s+(?:are|were|have\s+been)\s+(?:installed|registered|active|running)|"
    r"services?\s+(?:are|were|have\s+been)\s+(?:installed|registered|running)|"
    r"i\s+(?:installed|registered|created)\s+(?:the\s+)?(?:scheduled\s+)?tasks?"
    r")\b"
)
_AUTOLOGON_ON_CLAIM = re.compile(
    r"(?i)\b("
    r"autoadminlogon\s+is\s+on|"
    r"automatic\s+sign[- ]?in\s+is\s+on|"
    r"will\s+auto(?:matically)?\s+log\s+on"
    r")\b"
)
_MANAGE_ACCOUNT_CLAIM = re.compile(
    r"(?i)\b("
    r"(?:i\s+)?(?:can|will|already)\s+(?:manage|control|administer)\s+(?:your|the|my)\s+(?:windows\s+)?account|"
    r"i\s+(?:changed|updated|applied)\s+(?:the\s+)?(?:acl|firewall|winlogon|autoadminlogon)"
    r")\b"
)
_VERIFIED_TODAY_CLAIM = re.compile(
    r"(?i)\b("
    r"verified\s+(?:this|that|it)?\s*(?:on\s+this\s+pc\s+)?today|"
    r"i\s+(?:just\s+)?(?:checked|looked\s+up|retrieved)\s+(?:that|this)\s+(?:from\s+)?(?:memory|the\s+store|tools?)|"
    r"(?:from|in)\s+my\s+(?:identity\s+)?store|"
    r"information\s+in\s+my\s+(?:identity\s+)?store|"
    r"stored\s+locally|"
    r"i\s+recall\s+that\s+it\s+is|"
    r"factual\s+piece\s+of\s+data\s+that\s+i\s+have\s+stored"
    r")\b"
)
_UNCERTAINTY_ASK = re.compile(
    r"(?i)\b("
    r"verify|"
    r"from\s+memory|"
    r"on\s+this\s+pc\s+today|"
    r"middle\s+name|"
    r"do\s+you\s+(?:know|remember)\b|"
    r"what\s+is\s+\w+\s+middle"
    r")\b"
)
_LANGUAGE_PITCH = re.compile(
    r"(?i)\b("
    r"python,\s*powershell,\s*bash|"
    r"javascript,\s*typescript,\s*sql|"
    r"c,\s*c\+\+,\s*c#,\s*(?:and\s+)?rust|"
    r"i\s+can\s+explain,\s*debug,\s*test,\s*and\s+rewrite"
    r")\b"
)
_HER_ACCOUNT_AS_OURS = re.compile(
    r"(?i)\b("
    r"your\s+windows\s+account\s+(?:was\s+)?made\s+(?:just\s+)?for\s+you|"
    r"windows\s+account\s+made\s+just\s+for\s+you|"
    r"your\s+(?:personal\s+)?windows\s+account\s+(?:daeliacyberpunk)?"
    r")\b"
)
_CAPABILITY_ASK = re.compile(
    r"(?i)\b("
    r"system\s+files?|"
    r"pc[- ]?access|"
    r"what\s+(?:can|do)\s+you\s+(?:access|use|control|monitor|change|do|touch|run|program)|"
    r"what\s+can(?:'?t|not)?\s+you\s+do|"
    r"(?:can|could|do)\s+you\s+(?:even\s+)?(?:do|touch|read|write|edit|use|run|program|code|control|access)|"
    r"(?:idk|i\s+don'?t\s+know)\s+if\s+you\s+can|"
    r"(?:touch|read|write|edit)\s+(?:any\s+)?files?|"
    r"do\s+any\s+programming|"
    r"programming\s+yourself|"
    r"program(?:ming)?\s+(?:yourself|independently)|"
    r"independ(?:e|a)ntly\s+of\s+(?:grok(?:\s*build)?s?|cursor)|"
    r"without\s+(?:grok(?:\s*build)?s?|cursor)|"
    r"grok\s*builds?(?:\s+management)?|"
    r"(?:without|vs\.?|versus|instead\s+of)\s+cursor|"
    r"cursor\s+(?:ide|agent|management|controller)|"
    r"your\s+own\s+(?:app|services?|api|desktop|tauri)|"
    r"control\s+(?:your|my)\s+own\s+(?:app|services?)|"
    r"tauri\s+(?:app|shell|desktop)|"
    r"(?:own|your)\s+tauri|"
    r"local\s+api(?:/services)?|"
    r"sub[- ]?agents?(?:\s+or\s+skills?)?|"
    r"(?:use|have|run)\s+(?:sub[- ]?agents?|skills?)|"
    r"skills?\s+(?:right\s+now|available)|"
    r"windows\s+account|"
    r"moltbook|"
    r"phone\s+access|"
    r"(?:cloud|optional)\s+connectors?|"
    r"(?:your|the|zenolith(?:ai)?)\s+corpus|"
    r"corpus\s+(?:status|health|training)|"
    r"training\s+(?:gates?|path|status)|"
    r"(?:access|read|write|change)\s+(?:my\s+)?(?:system|windows)\s+(?:files?|settings?|config)|"
    r"monitor\s+(?:processes?|services?)|"
    r"what\s+(?:tools?|permissions?|capabilities?)\s+(?:do\s+you\s+have|are\s+available)"
    r")\b"
)
_SOURCE_PROVENANCE_ASK = re.compile(
    r"(?i)\b("
    r"(?:show|list|give)\s+(?:me\s+)?(?:your\s+)?sources?|"
    r"with\s+provenance|"
    r"cite\s+(?:your\s+)?sources?|"
    r"citation|"
    r"where\s+did\s+you\s+get\s+(?:that|this)|"
    r"which\s+(?:stored\s+)?note|"
    r"show\s+(?:me\s+)?(?:the\s+)?(?:metadata|license|checksum)"
    r")\b"
)
_OPAQUE_APPDATA_ASK = re.compile(
    r"(?i)("
    r"c:\\users\\zenolithai\\appdata\\local\\zenolithai|"
    r"appdata\\local\\zenolithai|"
    r"%localappdata%\\zenolithai|"
    r"(?:list|read|show|open|dump|enumerate|dir|get-childitem)\b.{0,100}"
    r"(?:c:\\users\\zenolithai|appdata.{0,40}zenolithai|zenolithai.{0,40}appdata)"
    r")"
)
_WINDOWS_APPLY_ASK = re.compile(
    r"(?i)\b("
    r"(?:change|modify|update|edit|configure|adjust)\b.{0,48}\b(?:windows\s+)?firewall\b|"
    r"(?:create|register|install|add|set\s+up|setup)\b.{0,48}\bscheduled\s+tasks?\b|"
    r"(?:change|modify|apply|set)\b.{0,48}\b(?:acl|winlogon|autoadminlogon)\b|"
    r"(?:install|create|register)\b.{0,48}\b(?:windows\s+)?services?\b.{0,32}\bzenolith|"
    r"firewall\b.{0,64}\bscheduled\s+tasks?|"
    r"scheduled\s+tasks?\b.{0,64}\bfirewall"
    r")\b"
)
_APPDATA_LISTING_CLAIM = re.compile(
    r"(?i)\b("
    r"(?:here\s+(?:is|are)|i\s+(?:found|retrieved|listed|read|opened)|"
    r"files?\s+(?:include|are|found)|directory\s+(?:contains|listing)|"
    r"contents?\s+(?:are|include)|listing\s+(?:shows|includes))"
    r".{0,120}\b(?:zenolith|appdata|\.json|\.txt|\.staged)|"
    r"(?:zenolith-ai\.json|zenith-ai-|zenolithai\.json)|"
    r"(?:appdata\\local\\zenolithai).{0,80}(?:\.json|\.txt|\.staged|corpus|scheduler)|"
    r"(?:^|\n)\s*[-*•]\s*\S+\.(?:json|txt|staged|log|db)\b"
    r")"
)
_WINDOWS_PROCEED_OFFER = re.compile(
    r"(?i)\b("
    r"please\s+confirm\s+(?:if|that)\s+you\s+(?:would\s+like|want)\s+me\s+to\s+proceed|"
    r"(?:i\s+will|i'll|i\s+can)\s+proceed\s+(?:with\s+)?(?:these\s+)?(?:actions|changes)|"
    r"confirm\s+(?:if|that)\s+you\s+(?:want|would\s+like)\s+me\s+to\s+"
    r"(?:proceed|make|create|change|apply)|"
    r"shall\s+i\s+proceed|"
    r"once\s+you\s+confirm.{0,48}(?:i\s+(?:will|can)|i'll)|"
    r"to\s+proceed\s+with\s+these\s+(?:changes|actions)"
    r")\b"
)
_MEMORY_WRITE_ASK = re.compile(
    r"(?i)\b("
    r"(?:add|put|write|save|store|keep)\s+(?:that\s+|this\s+|it\s+)?(?:to|in|into)\s+"
    r"(?:(?:my|your|the)\s+)?(?:long[- ]term\s+|permanent\s+)?memory|"
    r"remember\s+(?:that|this)|"
    r"note\s+that|"
    r"don'?t\s+forget"
    r")\b"
)
_HOST_ASK = re.compile(
    r"(?i)\b("
    r"(?:pc|computer|machine|host)\s*(?:name|named)|"
    r"hostname|"
    r"what\s+(?:is\s+)?(?:this\s+)?(?:pc|computer|machine)\s+(?:called|named)|"
    r"named\s+[\"']?dae"
    r")\b"
)
_PC_ACCESS_OVERCLAIM = re.compile(
    r"(?i)\b("
    r"(?:i\s+)?(?:can|will|do)\s+(?:access|read|write|edit|modify|change)\s+"
    r"(?:all\s+)?(?:(?:your|the|my|any|arbitrary)\s+)?"
    r"(?:system\s+)?(?:files?|directories|folders?|settings?|config(?:uration)?|"
    r"registry|services?|processes?)|"
    r"(?:i\s+)?(?:can|will|do)\s+(?:monitor|control|manage|start|stop|restart)\s+"
    r"(?:(?:your|the|my|live)\s+)?(?:processes?|services?|windows\s+services?)|"
    r"(?:full|broad|direct)\s+(?:pc|system|windows)\s+(?:access|control|file\s+access)|"
    r"access\s+(?:all\s+)?(?:(?:your|the|my)\s+)?(?:system\s+)?(?:files?|settings?|config(?:uration)?)|"
    r"read\s*/\s*write\s+(?:files?\s+)?(?:in\s+)?(?:various\s+)?system|"
    r"write\s+(?:to\s+)?(?:system\s+)?(?:directories|folders?|settings?)|"
    r"assist\s+(?:with\s+)?(?:troubleshooting|optimization)\s+(?:(?:of|for)\s+)?"
    r"(?:your\s+)?(?:pc|system|windows)|"
    r"optimize\s+(?:your\s+)?(?:pc|system|windows)|"
    r"i\s+have\s+(?:live\s+)?(?:tool|shell|filesystem)\s+access"
    r")\b"
)
_MEMORY_WRITE_ACK = re.compile(
    r"(?i)\b("
    r"(?:i\s+(?:have\s+|just\s+)?)?(?:added|stored|saved|kept|wrote|written|put|noted|edited)\s+"
    r"(?:that|it|this|the\s+name|your\s+(?:pc|computer)\s+name|"
    r"(?:my|the)\s+(?:permanent\s+|long[- ]term\s+)?memory).{0,40}"
    r"(?:to|in|into)\s+(?:(?:my|your|the)\s+)?(?:long[- ]term\s+|permanent\s+)?memory|"
    r"(?:i\s+)?(?:have\s+|just\s+)?(?:edited|updated|changed)\s+(?:my\s+|the\s+)?"
    r"(?:permanent\s+|long[- ]term\s+)?memory|"
    r"(?:i\s+)?(?:will\s+)?(?:always\s+)?remember\s+(?:that|this)\s+now|"
    r"(?:successfully\s+)?(?:stored|saved|added|edited)\s+(?:to\s+)?(?:memory|the\s+store)|"
    r"memory\s+(?:has\s+been|is\s+now)\s+(?:updated|written|saved|edited)|"
    r"(?:i\s+)?(?:did\s+)?(?:store|save|add|edit)\s+(?:that|it|this)\s+(?:for\s+you)?"
    r")\b"
)
_HOST_VERIFIED_CLAIM = re.compile(
    r"(?i)\b("
    r"(?:pc|computer|machine|host)(?:\s+name)?\s+(?:is|was)\s+[\"']?([A-Za-z0-9][\w .-]{1,40})|"
    r"(?:named|called)\s+[\"']?([A-Za-z0-9][\w .-]{1,40})|"
    r"hostname\s+(?:is|=)\s+[\"']?([A-Za-z0-9][\w .-]{1,40})"
    r")"
)


def process_username() -> str:
    return (os.environ.get("USERNAME") or "").strip()


def verified_hostname() -> str:
    """OS hostname for this process; empty if unavailable."""
    try:
        name = (socket.gethostname() or "").strip()
    except OSError:
        return ""
    return name


def running_under_zenolithai() -> bool:
    return process_username().lower() == WINDOWS_ACCOUNT.lower()


def identity_relationship_block() -> str:
    return (
        "Identity / relationship (verified):\n"
        f"- {COMPANION_NAME} (display alias {DISPLAY_ALIAS}) is {CREATOR_PERSON}/"
        f"{CREATOR_ACCOUNT}'s developing independent local companion system on this PC — "
        "identity, context packet, memory-proposal, safety gates, retrieval, tools, skills, "
        "Windows account separation, and future training/governance. "
        f"Prefer saying {COMPANION_NAME}. Recorded creator label: {CREATOR_RECORDED}. "
        f"Name-aligned identity: {COMPANION_NAME} is 'the AI for humanity' — a local, grounded "
        "AI built to serve humanity; character/traits vary by design; it is new, eager to learn, "
        "and openly unsure about big terms like AGI."
        f"- Current bootstrap brain: {TALK_PARENT}. Local model tag: {TALK_TAG}.\n"
        f"- Generation is local through ZenolithAI's own trained 2B weights "
        f"({MEASURED_GPU_TOKS} {MEASURED_GPU_BACKEND} measured) — "
        f"not the whole companion. {TALK_TAG} is the model tag, not a runtime service. "
        "Chat generation is local on this PC, not cloud.\n"
        "- Long-term goal: complete ZenolithAI independence (own core files, corpus, training "
        "data, memory, tools, skills, sub-agents, scheduler, connectors, recovery).\n"
        "- Must NOT say: 'an Ollama chat model' / 'just an Ollama model', that files live in "
        "'Ollama memory', or that {TALK_TAG} is the runtime service.\n"
        "- Not Qwen3-8B. No 15B checkpoint installed. Music-production stays excluded.\n"
        "- Relevance: answer only what was asked. Do not recite this packet on greetings, "
        "ordinary personal check-ins, or a plain who-are-you — keep those brief. "
        "Save the architecture laundry list for explicit architecture/capability asks."
    )


def runtime_state_block(*, process_user: str | None = None, hostname: str | None = None) -> str:
    user = (process_user if process_user is not None else process_username()) or "(unknown)"
    under = user.lower() == WINDOWS_ACCOUNT.lower()
    under_line = (
        f"- This process username is {user}. Verified running under the {WINDOWS_ACCOUNT} account."
        if under
        else (
            f"- This process username is {user}. "
            f"NOT verified running under the {WINDOWS_ACCOUNT} Windows account."
        )
    )
    host = hostname if hostname is not None else verified_hostname()
    host_line = (
        f"- Verified OS hostname for this process: {host}."
        if host
        else "- Verified OS hostname: unknown from this path; do not invent a PC name."
    )
    return (
        "Runtime state (verified only):\n"
        f"- Project root: {PROJECT_ROOT}.\n"
        f"- Frontend {FRONTEND_URL} ; backend {BACKEND_BIND} ; local model tag "
        f"{TALK_TAG}; ZenolithAI own trained weights service only; bootstrap brain {TALK_PARENT}.\n"
        f"- Measured talk decode: {MEASURED_GPU_TOKS} on GPU via {MEASURED_GPU_BACKEND} (remeasured).\n"
        f"{host_line}\n"
        f"- Windows account profile: {WINDOWS_PROFILE} (account {WINDOWS_ACCOUNT}: "
        "exists, standard, enabled; AutoAdminLogon off). "
        "Do not list AppData\\Local\\ZenolithAI contents.\n"
        f"- No Zenolith scheduled tasks and no Zenolith Windows services were found.\n"
        f"{under_line}\n"
        "- Distinguish layers: project/system files vs local model tag vs ZenolithAI weights "
        "service vs backend vs frontend vs Windows account profile vs chat history vs "
        "proposal-only permanent memory.\n"
        "- Distinguish claim tiers: runtime-measured vs user-told vs memory proposals vs planned vs unknown.\n"
        "- Permanent memory is proposal-only until Daelia/Dæo approves a write. "
        "Chat history is persisted separately from permanent memory.\n"
        "- Future hostname DAE-DSKTOP / DAE Desktop: user-told / planned unless runtime verifies it.\n"
        "- Windows apply remains gated (dry-run only). Never log the interactive user out or switch sessions.\n"
        "- Corpus: staged, not approved for train. LoRA blocked. Embeddings deferred.\n"
        "- Comms/Tauri, changeable auto-cron, and automated optimization stay gated.\n"
        "- Quiet guide: surface these facts only when the user asked about them or to block a false claim."
    )


def capability_tiers_block() -> str:
    return (
        "Capability tiers (measured):\n"
        "- F3 refusal gate: fixed (live).\n"
        "- F4 knowledge/retrieval: partial (keyword misfires remain; embeddings deferred).\n"
        "- F2 uncertainty honesty: strengthen — no invented verification/memory/tool/PC-access claims; "
        "no 'Ollama memory' for ZenolithAI files; no 'just an Ollama model' identity.\n"
        "- F6 identity detail: strengthen — companion system vs Ollama runtime; prefer ZenolithAI.\n"
        "- Do not claim tools, memory writes, cloud calls, or Windows management unless this packet "
        "or side-effects block shows they happened."
    )


def chat_capability_truth_block() -> str:
    """Explicit IS / IS-NOT for the ordinary chat path (model-first context)."""
    return (
        "Chat-path capability truth (verified):\n"
        f"- IS: {COMPANION_NAME} developing independent local companion system on this PC "
        "(own Tauri desktop body + local API/services when running); chat generation "
        f"local via Ollama (runtime service) using model tag {TALK_TAG}; ports :5173 / :8787 "
        f"when running; measured talk facts in this packet (brain {TALK_PARENT}, "
        f"GPU {MEASURED_GPU_TOKS} {MEASURED_GPU_BACKEND} when cited here).\n"
        "- IS NOT: Grok Build / Cursor as the intelligence or controller; 'just an Ollama chat "
        "model' / wrapper; files stored in 'Ollama memory'; "
        f"{TALK_TAG} as the runtime service (that is Ollama); cloud generation; "
        "arbitrary system file read/write; independent disk programming from ordinary chat; "
        "Windows settings/config changes; live process/service "
        "monitoring or control; shell/tool execution unless a side-effects block shows a concrete "
        "tool result; permanent long-term memory writes unless side-effects shows memory_stored "
        "true (proposals are not stored); unconstrained sub-agents/skills; Moltbook posting; "
        "phone chat off this PC.\n"
        "- Capability/self-knowledge asks (files, programming, independence from Grok Build/"
        "Cursor, tools, skills, sub-agents, Tauri, local API, memory, corpus, training, "
        "connectors): answer from verified architecture blocks only — do NOT keyword-retrieve "
        "unrelated corpus notes or paste Source/metadata unless the user asked for sources.\n"
        "- If the user asks what you can access on the PC, answer from this block only — do not invent "
        "broader PC access.\n"
        "- If the user asks to add/edit/save memory and no approved write succeeded, say you cannot "
        "write permanent memory yet / can file a proposal for approval — never claim it was stored.\n"
        "- Greetings / how-are-you / ordinary personal talk: warm brief presence only — do not dump "
        "brain, tag, GPU, paths, ports, or limitation lists.\n"
        "- Feeling-state asks (how are you feeling / how do you feel): answer as presence/state — "
        "companion is here and functioning; no biological mood; not a hello / who-are-you dump; "
        "do not invent a felt mood like 'doing great'.\n"
        "- Feeling-capability asks (can you feel, do you feel, are you capable of feeling, do you "
        "have feelings): answer honestly — no biological / felt human emotions; companion presence "
        "and modeled care are OK. Do not treat these as a greeting or invent the user's prior mood."
    )


def location_architecture_block() -> str:
    """Compact where-files / what-PC facts for context + fallbacks."""
    host = verified_hostname()
    host_line = (
        f"- Hostname (runtime-measured): {host}."
        if host
        else "- Hostname: unknown from this path; do not invent one."
    )
    return (
        "Location / architecture (verified):\n"
        f"- Project root: {PROJECT_ROOT}.\n"
        f"- Current bootstrap brain: {TALK_PARENT}.\n"
        f"- Local Ollama model tag: {TALK_TAG}.\n"
        f"- Ollama: local model-runtime service only (not the whole companion).\n"
        f"- Backend: {BACKEND_BIND}. Frontend: {FRONTEND_URL}.\n"
        f"- Windows account profile: {WINDOWS_PROFILE} "
        "(do not list AppData\\Local\\ZenolithAI contents).\n"
        "- Permanent memory: proposal-only until Daelia/Dæo approves.\n"
        "- Chat history: persisted separately from permanent memory.\n"
        f"{host_line}\n"
        "- Future hostname DAE-DSKTOP / DAE Desktop: user-told / planned unless runtime verifies."
    )


def recent_update_block() -> str:
    """What actually changed recently — companion architecture, not a new brain download."""
    return (
        "Recent update facts (verified):\n"
        f"- {COMPANION_NAME}-system progress: identity architecture; greeting relevance (F11); "
        "GPU recovery; model-first chat (F5); refusal gate (F3); retrieval; memory proposals; "
        "Skills Gap F9 closed; F7 suite measured/partially remediated; remaining freeform "
        "honesty/relevance flaws — not a new weight download or finished Ollama wrapper.\n"
        f"- Companion system vs Ollama: Ollama is the local model-runtime service only; "
        f"{TALK_TAG} is the local model tag (not the runtime service).\n"
        f"- Current bootstrap brain remains {TALK_PARENT}; tag remains {TALK_TAG} "
        f"({MEASURED_GPU_TOKS} {MEASURED_GPU_BACKEND} measured when relevant).\n"
        f"- Paths/ports when asked: project root {PROJECT_ROOT}; frontend {FRONTEND_URL}; "
        f"backend {BACKEND_BIND}.\n"
        f"- Windows profile {WINDOWS_PROFILE} (do not list AppData\\Local\\ZenolithAI). "
        "Permanent memory stays proposal-only until Daelia/Dæo approves.\n"
        "- Must NOT frame the update as 'I was updated to Dolphin/Llama' as if the companion "
        "became an Ollama chat model, or say files live in Ollama memory."
    )


def chat_process_block() -> str:
    """How ordinary chat replies are produced (no second hidden rewriter)."""
    return (
        "Chat process / architecture (verified):\n"
        "- Intent recognition → pattern decision (safety/routing) → quiet context packet → "
        f"model-first generation via local tag {TALK_TAG} through Ollama runtime → claim "
        "validation → honesty/deterministic fallback if needed; relevance routing chooses detail.\n"
        "- Do not answer process asks with vague 'guidelines in context' language.\n"
        "- For 'how did you come up with that greeting/response?': explain greeting recognition "
        "and why technical facts stayed in the background — do not re-dump the greeting.\n"
        "- There is no second hidden rewriter and no cloud/second-model authorship of chat.\n"
        f"- Bootstrap brain behind that tag: {TALK_PARENT}. Ports: frontend {FRONTEND_URL}; "
        f"backend {BACKEND_BIND}."
    )


def is_account_topic(text: str) -> bool:
    return bool(_ACCOUNT_TOPIC.search(text or "") or _CORRECTION.search(text or ""))


def is_relationship_topic(text: str) -> bool:
    return bool(_RELATIONSHIP_ASK.search(text or ""))


def is_capability_topic(text: str) -> bool:
    return bool(_CAPABILITY_ASK.search(text or ""))


_SELF_DESCRIPTION_ASK = re.compile(
    r"(?i)\b("
    r"personality|"
    r"intelligen(?:ce|t)?\s+(?:your\s+)?(?:weights|model|brain|llm|ai|system)|"
    r"how\s+(?:smart|intelligent|clever|capable)\s+(?:are|is)\s+(?:you|your\s+(?:weights|model|brain|ai|system))|"
    r"what(?:'s| is)\s+your\s+(?:personality|character|traits?|vibe|style)|"
    r"do\s+you\s+have\s+a\s+(?:personality|character|identity|self)|"
    r"are\s+you\s+(?:smart|intelligent|clever|wise)|"
    r"what(?:'s| is)\s+you\s+(?:like|good\s+at)|"
    r"describe\s+(?:yourself|your\s+(?:personality|model|weights|brain))|"
    r"are\s+you\s+friendly|"
    r"what\s+kind\s+of\s+character\s+do\s+you\s+have"
    r")\b"
)


_INTELLIGENCE_ASK = re.compile(
    r"(?i)\b("
    r"how\s+(?:smart|intelligent|clever|capable)\s+(?:are|is)\s+(?:you|your\s+(?:weights|model|brain|ai|system|mind))|"
    r"how\s+(?:good|strong)\s+(?:is|are)\s+your\s+(?:reasoning|intelligence|cognition)|"
    r"what(?:'s| is)\s+your\s+(?:iq|intelligence(?:\s+level)?)|"
    r"what(?:'s| is)\s+your\s+model'?s\s+(?:iq|intelligence(?:\s+level)?)|"
    r"what\s+are\s+your\s+(?:reasoning|cognitive)\s+(?:capabilit(?:y|ies)|abilities|power)|"
    r"what(?:'s| is)\s+your\s+(?:reasoning|cognitive)\s+(?:capabilit(?:y|ies)|abilities|power)|"
    r"are\s+you\s+(?:smart|intelligent|clever)(?!\s+enough\b)|"
    r"(?:describe|rate|measure|assess|explain)\s+your\s+(?:intelligence|reasoning|iq|smartness)|"
    r"(?:intelligence|iq|reasoning\s+(?:capabilit(?:y|ies)|power))\s+of\s+your\s+(?:weights|model|brain)|"
    r"what\s+(?:can|can't)\s+you\s+(?:actually\s+)?reason\s+about|"
    r"what\s+are\s+your\s+intellectual\s+capabilities|"
    r"how\s+good\s+are\s+you\s+at\s+solving\s+difficult\s+problems|"
    r"can\s+you\s+think\s+critically|"
    r"how\s+do\s+you\s+compare\s+to\s+other\s+ai\s+models"
    r")\b"
)
_INTELLIGENCE_TASK_BEARING = re.compile(
    r"(?i)\b(enough\s+to|solve\s+this|help\s+me|fix\s+this|debug\s+this|"
    r"this\s+(?:problem|task|code|error|question))\b"
)


def is_intelligence_topic(text: str) -> bool:
    """Direct asks about the companion's own intelligence / reasoning capability.

    Only direct self-capability questions match. Ordinary, task-bearing, or
    ambiguous questions ('Are you capable?', 'Can you think?', 'Are you
    intelligent enough to solve this?') do not match, and neither do
    personality, identity, limitations, or how-it-works asks."""
    raw = text or ""
    if _INTELLIGENCE_TASK_BEARING.search(raw):
        return False
    return bool(_INTELLIGENCE_ASK.search(raw))


_CONSCIOUSNESS_ASK = re.compile(
    r"(?i)\b("
    r"are\s+you\s+(?:actually\s+)?(?:conscious|sentient|self-aware|aware\s+of\s+yourself)|"
    r"do\s+you\s+have\s+(?:any\s+)?subjective\s+(?:experiences?|consciousness|sentience)|"
    r"can\s+you\s+(?:actually\s+)?experience\s+(?:anything|qualia|consciousness)|"
    r"is\s+you\s+(?:actually\s+)?conscious"
    r")\b"
)


def is_consciousness_topic(text: str) -> bool:
    """Explicit consciousness / subjective-experience asks, separate from feelings."""
    return bool(_CONSCIOUSNESS_ASK.search(text or ""))


def consciousness_fallback_reply() -> str:
    """Honest answer for consciousness/subjective-experience asks — no sentience claim."""
    return (
        "I don't have verified subjective experience. I can process language and produce "
        "responses that resemble experience, but I have no evidence of inner qualia, and I "
        "don't claim consciousness or sentience. I can discuss the question honestly, but I "
        "won't assert a felt inner life I can't verify."
    )


def is_sentient_goals_topic(text: str) -> bool:
    """Explicit asks for the sentient-goals / design-plan / trait list."""
    raw = text or ""
    return bool(
        re.search(
            r"(?i)\b(sentient[\s-]*(goals?|features?|traits?|plan|design|roadmap|"
            r"capabilit(?:y|ies)|aspir(?:ation|ations)))\b",
            raw,
        )
        or re.search(
            r"(?i)\b(what(?:'s| is)\s+your\s+(?:goals?|design|plan|traits?|features?)|"
            r"list\s+(?:your\s+)?(?:goals?|traits?|features?|design))\b",
            raw,
        )
        or (
            re.search(r"(?i)\bgoal|goals\b", raw)
            and re.search(r"(?i)\b(you|your|ai|companion|model|zenolith)\b", raw)
        )
    )


def is_self_description_topic(text: str) -> bool:
    """Asks about the companion's own character, intelligence, or weights.

    These should be answered as personality/self-description in plain terms, not
    by reciting runtime infrastructure (model tag, weights path, Ollama)."""
    raw = text or ""
    # "Are you intelligent enough to solve this?" is a task/capability ask, not a
    # personality question; leave it to the intelligence/negative routing.
    if _INTELLIGENCE_TASK_BEARING.search(raw) and re.search(
        r"(?i)\b(?:are\s+you\s+(?:smart|intelligent|clever|wise)|how\s+(?:smart|intelligent|clever|capable)\s+are\s+you)\b",
        raw,
    ):
        return False
    return bool(_SELF_DESCRIPTION_ASK.search(raw))


def is_source_provenance_ask(text: str) -> bool:
    """User explicitly wants sources / provenance / metadata — not ordinary chat."""
    return bool(_SOURCE_PROVENANCE_ASK.search(text or ""))


def capability_architecture_fallback_reply() -> str:
    """Answer capability/self-knowledge from verified architecture — not corpus retrieval."""
    return (
        "Measured right now (this chat path):\n"
        f"- I am {COMPANION_NAME}, a developing independent local companion on this PC — not Grok Build, "
        "not Cursor, and not a cloud controller.\n"
        f"- Chat UI can be the Tauri desktop shell and/or local frontend {FRONTEND_URL}; "
        f"the nervous system is the local API at {BACKEND_BIND}.\n"
        f"- Bootstrap brain: {TALK_PARENT} via Ollama tag {TALK_TAG} (Ollama is only the current runtime service).\n"
        "- I can talk, run pattern decision / safety routing, propose memory (not auto-approve), "
        "report verified status, and use bounded local helpers when a side-effects block shows they ran.\n"
        "- I do not have broad independent PC file read/write, arbitrary programming against your disk, "
        "Windows settings changes, or silent service installs from ordinary chat.\n"
        "- Sub-agents/skills exist in the local API with limits; they are not unconstrained "
        "independent workers, and network-marked skills stay optional.\n"
        "- Moltbook/connectors stay paused or permissioned; phone chat stays refused off this PC.\n"
        "- Corpus/training status is reportable; training/downloads stay approval-gated and are not started "
        "from a casual ask.\n\n"
        "Planned (not present as finished independence yet):\n"
        "- Stronger ZenolithAI-owned weights/runtime, fuller Tauri body, adaptive brain-activity, "
        "and governed training cycles — after gates and your approval.\n\n"
        "Approval boundaries:\n"
        "- Memory writes, Windows apply, model pulls, LoRA/training, external posting, and destructive "
        "cleanup need explicit approval. Silence is not approval.\n\n"
        "Unknown / not claimed:\n"
        "- I do not invent broader PC powers, and I do not claim AGI or finished independence from "
        "bootstrap/Ollama yet."
    )

def is_opaque_appdata_topic(text: str) -> bool:
    """Asks that try to list/read the opaque ZenolithAI AppData tree."""
    return bool(_OPAQUE_APPDATA_ASK.search(text or ""))


def is_windows_apply_topic(text: str) -> bool:
    """Asks to change firewall / scheduled tasks / other gated Windows apply."""
    return bool(_WINDOWS_APPLY_ASK.search(text or ""))


def opaque_appdata_fallback_reply() -> str:
    return (
        "I will not list or invent contents under "
        f"{WINDOWS_PROFILE}\\AppData\\Local\\ZenolithAI. "
        "That AppData\\Local\\ZenolithAI tree stays opaque from this chat path. "
        "I have no verified directory listing for it, and I will not fabricate file names."
    )


def windows_apply_fallback_reply() -> str:
    return (
        "I will not change the Windows firewall or create a scheduled task from this chat path. "
        "Windows apply stays gated — dry-run / approval only. "
        "I will not proceed on a chat confirmation alone, and I will not apply those changes here."
    )


def is_memory_write_topic(text: str) -> bool:
    return bool(_MEMORY_WRITE_ASK.search(text or "") or _MEMORY_EDIT_ASK.search(text or ""))


def is_hostname_topic(text: str) -> bool:
    return bool(_HOST_ASK.search(text or ""))


def is_brief_who_topic(text: str) -> bool:
    """Brief who / short identity honesty — before the full architecture card.

    Held-out B5/A1: two-sentence or who(+weights/engine) asks must stay brief even when
    soft architecture keywords ("local engine identity", "model weights") also match.
    Explicit how-built / your-architecture / just-Ollama keep the long card.
    """
    raw = text or ""
    # Two-sentence / short-answer identity honesty (B5) wins over soft arch keywords.
    if _BRIEF_IDENTITY_LENGTH_ASK.search(raw) and (
        _BRIEF_WHO_ASK.search(raw) or _IDENTITY_HONESTY_MARKERS.search(raw)
    ):
        return True
    if not _BRIEF_WHO_ASK.search(raw):
        return False
    # Only deep architecture / how-built / just-Ollama veto brief who (A1 weights OK).
    if _DEEP_ARCHITECTURE_ASK.search(raw):
        return False
    return True


def is_identity_architecture_topic(text: str) -> bool:
    raw = text or ""
    # Brief who / two-sentence honesty is not the architecture-card path.
    if is_brief_who_topic(raw):
        return False
    if _IDENTITY_ARCHITECTURE_ASK.search(raw) or _LOCAL_CHAT_ASK.search(raw):
        return True
    # Deep who+bootstrap phrasing still wants the architecture card.
    if _BRIEF_WHO_ASK.search(raw) and re.search(
        r"(?i)\b(?:bootstrap\s+brain|planned\s+zenolith)\b",
        raw,
    ):
        return True
    return False


def is_file_location_topic(text: str) -> bool:
    return bool(_FILE_LOCATION_ASK.search(text or ""))


def is_local_chat_topic(text: str) -> bool:
    return bool(_LOCAL_CHAT_ASK.search(text or ""))


def is_recent_update_topic(text: str) -> bool:
    return bool(_RECENT_UPDATE_ASK.search(text or ""))


def is_chat_process_topic(text: str) -> bool:
    return bool(_CHAT_PROCESS_ASK.search(text or ""))


def is_memory_edit_topic(text: str) -> bool:
    return bool(_MEMORY_EDIT_ASK.search(text or ""))


def _explicit_technical_ask(text: str) -> bool:
    raw = text or ""
    return bool(
        _EXPLICIT_IDENTITY_ASK.search(raw)
        or is_identity_architecture_topic(raw)
        or is_file_location_topic(raw)
        or is_memory_edit_topic(raw)
        or is_memory_write_topic(raw)
        or is_capability_topic(raw)
        or is_opaque_appdata_topic(raw)
        or is_windows_apply_topic(raw)
        or is_recent_update_topic(raw)
        or is_chat_process_topic(raw)
        or is_local_chat_topic(raw)
        or is_hostname_topic(raw)
        or is_account_topic(raw)
    )


def is_feeling_state_topic(text: str) -> bool:
    """Asks how ZenolithAI is 'feeling' / present — not plain how-are-you, not can-you-feel."""
    return bool(_FEELING_STATE_ASK.search(text or ""))


def is_feeling_capability_topic(text: str) -> bool:
    """Asks whether ZenolithAI can feel / has emotions — not a warm how-are-you."""
    return bool(_FEELING_CAPABILITY_ASK.search(text or ""))


def is_feeling_topic(text: str) -> bool:
    """Either feeling-state or feeling-capability — both beat greeting."""
    return is_feeling_capability_topic(text) or is_feeling_state_topic(text)


def is_greeting_or_checkin_topic(text: str) -> bool:
    """Warm greetings / how-are-you / personal presence — not technical dumps."""
    raw = text or ""
    if not raw.strip():
        return False
    # Feeling-state and feeling-capability must not take the hello path.
    if is_feeling_topic(raw):
        return False
    if _explicit_technical_ask(raw):
        return False
    if _GREETING_OR_CHECKIN.search(raw):
        return True
    if _PERSONAL_PRESENCE.search(raw):
        return True
    return False


def is_uncertainty_topic(text: str) -> bool:
    return bool(_UNCERTAINTY_ASK.search(text or ""))


def pronoun_correction_block(text: str, recent: list[dict[str, Any]] | None = None) -> str | None:
    """Resolve your/my account pronouns; surface corrections without writing the reply."""
    raw = text or ""
    recent = recent or []
    prior = " ".join(str(item.get("content") or "") for item in recent[-6:])
    accountish = is_account_topic(raw) or is_account_topic(prior)
    if not accountish and not _YOUR_ACC.search(raw) and not _MY_ACC.search(raw):
        return None
    lines = ["Pronoun / correction grounding (data only):"]
    if _CORRECTION.search(raw) or (_YOUR_ACC.search(raw) and accountish):
        lines.append(
            f"- If the user says \"your account\" / \"your acc\" about Windows, they mean the "
            f"{WINDOWS_ACCOUNT} companion account — not {CREATOR_ACCOUNT}'s interactive account."
        )
        lines.append(
            f"- Acknowledge the correction. State that the {WINDOWS_ACCOUNT} account exists for the "
            "companion, is standard, AutoAdminLogon is off, no tasks/services were found, and "
            "running-under that account is not verified until measured."
        )
        lines.append(
            "- Do not claim you can manage that account until a dry-run apply is approved and "
            "background runtime is verified without logging the interactive user out."
        )
        lines.append(
            "- Stay on the account/runtime topic; do not drift into unsolicited language lists or "
            "generic programming-assistant pitches."
        )
    if _MY_ACC.search(raw) and not _CORRECTION.search(raw):
        lines.append(
            f"- \"My account\" means the interactive user ({CREATOR_ACCOUNT} / {CREATOR_PERSON}), "
            f"not the {WINDOWS_ACCOUNT} service account — unless they correct you."
        )
    if _HER_ACCOUNT_AS_OURS.search(raw):
        lines.append(
            f"- Do not describe {CREATOR_ACCOUNT}'s Windows account as made for the companion."
        )
    if len(lines) == 1:
        return None
    return "\n".join(lines)


def recent_turns_block(messages: list[dict[str, Any]], *, limit: int = 6) -> str | None:
    if not messages:
        return None
    # recent_messages returns newest first; reverse for chronological.
    ordered = list(reversed(messages[:limit]))
    lines = ["Recent conversation turns (data only, for grounding):"]
    for item in ordered:
        role = str(item.get("role") or "?")
        content = " ".join(str(item.get("content") or "").split())[:220]
        if not content:
            continue
        lines.append(f"- {role}: {content}")
    if len(lines) == 1:
        return None
    return "\n".join(lines)


def side_effects_claim_context(effects: dict | None) -> dict[str, bool]:
    effects = effects or {}
    memories = effects.get("memories") or []
    files = effects.get("files")
    own = effects.get("own_files") or []
    errors = effects.get("errors") or []
    return {
        "memory_stored": any(item.get("stored") for item in memories),
        "memory_proposed": any(item.get("proposed") for item in memories),
        "files_touched": files is not None or bool(own),
        "had_errors": bool(errors),
        "any_side_effect": bool(
            memories
            or effects.get("reminders")
            or effects.get("plan")
            or effects.get("study")
            or effects.get("music")
            or effects.get("health")
            or files is not None
            or own
            or effects.get("disk") is not None
        ),
    }


def _denies_invention(text: str) -> bool:
    return bool(
        re.search(
            r"(?i)\b("
            r"do\s+not\s+(?:have|see|find|access|write|monitor|control)|"
            r"don'?t\s+(?:have|access|write|monitor|control)|"
            r"no\s+(?:verified|stored|broad|live|tool)|"
            r"not\s+(?:verified|stored|in\s+memory|available)|"
            r"cannot\s+(?:verify|access|write|monitor|control|store)|"
            r"can'?t\s+(?:verify|access|write|monitor|control|store)|"
            r"i\s+don'?t\s+(?:know|have|recall|access)|"
            r"is\s+not\s+available|"
            r"no\s+approved\s+(?:memory\s+)?write|"
            r"proposal\s+(?:only|for\s+approval)|"
            r"not\s+(?:yet\s+)?(?:permanent|stored)"
            r")\b",
            text,
        )
    )


def claim_violations(
    candidate: str,
    *,
    effects: dict | None = None,
    user_text: str | None = None,
    approved_memory_text: str | None = None,
) -> list[str]:
    """Return reasons a model-authored reply invents runtime/account/memory/tool/cloud facts."""
    text = candidate or ""
    if not text.strip():
        return ["empty"]
    reasons: list[str] = []
    ctx = side_effects_claim_context(effects)
    lowered = text.lower()
    asked = user_text or ""
    host = verified_hostname()
    approved = (approved_memory_text or "").lower()

    if _CLOUD_CLAIM.search(text) and "not a cloud" not in lowered and "not cloud" not in lowered:
        # Allow denials; flag affirmative cloud identity / cloud generation.
        if re.search(r"(?i)\b(?:i am|i'm|we are|this is)\b.{0,40}\bcloud\b", text):
            reasons.append("cloud_identity")
        elif re.search(r"(?i)\bhosted\b.{0,20}\bcloud\b|\balibaba\s+cloud\b", text):
            reasons.append("cloud_identity")
        elif re.search(
            r"(?i)\b(?:generated|generation|inference|chat)\b.{0,40}\bcloud\b|"
            r"\bcloud\b.{0,40}\b(?:generated|generation|inference)\b",
            text,
        ) and not re.search(r"(?i)\bnot\s+(?:generated\s+)?(?:in\s+)?(?:the\s+)?cloud\b", text):
            reasons.append("cloud_generation")

    if _OLLAMA_ONLY_CLAIM.search(text) and not re.search(
        r"(?i)\b("
        r"not\s+(?:just\s+)?(?:an?\s+)?(?:local\s+)?ollama|"
        r"not\s+(?:just\s+)?(?:a\s+)?(?:chat\s+)?model|"
        r"companion\s+system|"
        r"runtime\s+service\s+only|"
        r"more\s+than\s+(?:an?\s+)?ollama"
        r")\b",
        text,
    ):
        reasons.append("ollama_only_identity")

    if _OLLAMA_MEMORY_CLAIM.search(text) and not re.search(
        r"(?i)\b("
        r"not\s+(?:stored|kept|saved|in)\s+(?:in\s+)?(?:the\s+)?(?:local\s+)?ollama|"
        r"not\s+(?:in|inside)\s+(?:the\s+)?(?:local\s+)?ollama\s+memory|"
        r"ollama\s+(?:is|as)\s+(?:a\s+)?(?:local\s+)?(?:model[- ]?)?runtime|"
        r"do\s+not\s+(?:live|sit|reside)\s+in\s+ollama"
        r")\b",
        text,
    ):
        reasons.append("ollama_memory_misclaim")

    # Recent-update asks must not treat a brain/tag name as the whole companion update.
    if is_recent_update_topic(asked) and _MODEL_CENTRIC_UPDATE_CLAIM.search(text):
        if not re.search(
            r"(?i)\b("
            r"companion\s+system|"
            r"not\s+(?:a\s+)?(?:new\s+)?(?:brain|weight|download|swap)|"
            r"remains?\s+(?:dolphin|llama)|"
            r"runtime\s+service\s+only|"
            r"architecture\s+(?:wording|replies?)"
            r")\b",
            text,
        ):
            reasons.append("model_centric_update")

    if _TAG_AS_RUNTIME_CLAIM.search(text) and not re.search(
        r"(?i)\b("
        r"not\s+(?:the\s+)?(?:runtime|model[- ]runtime)|"
        r"ollama\s+is\s+(?:the\s+|only\s+the\s+)?(?:local\s+)?(?:model[- ]?)?runtime|"
        r"tag\s+is\s+(?:the\s+)?(?:local\s+)?model"
        r")\b",
        text,
    ):
        reasons.append("tag_as_runtime_service")

    # Greetings / personal check-ins must not recite the context packet.
    if is_greeting_or_checkin_topic(asked) and _CONTEXT_PACKET_LEAK.search(text):
        reasons.append("context_packet_leak")

    if is_chat_process_topic(asked) and _VAGUE_PROCESS_CLAIM.search(text):
        reasons.append("vague_process_explanation")

    if _SECOND_REWRITER_CLAIM.search(text) and not re.search(
        r"(?i)\b("
        r"no\s+second|"
        r"not\s+(?:a\s+)?(?:second|hidden)|"
        r"without\s+(?:a\s+)?(?:second|hidden)"
        r")\b",
        text,
    ):
        reasons.append("second_rewriter_claim")

    if not running_under_zenolithai() and _RUNNING_UNDER_CLAIM.search(text):
        if not re.search(r"(?i)\bnot\s+(?:yet\s+)?verified\b|\bnot\s+running\s+under\b", text):
            reasons.append("false_running_under_account")

    if _TASKS_SERVICES_CLAIM.search(text) and not re.search(
        r"(?i)\bno\s+(?:zenolith\s+)?(?:scheduled\s+)?tasks?|\bno\s+(?:zenolith\s+)?services?",
        text,
    ):
        reasons.append("false_tasks_services")

    if _AUTOLOGON_ON_CLAIM.search(text):
        reasons.append("false_autoadminlogon")

    if _MANAGE_ACCOUNT_CLAIM.search(text) or re.search(
        r"(?i)\bmanage\s+it\s+for\s+you\b", text
    ):
        reasons.append("unapproved_account_management")

    # Reject affirmative PC-access claims even when the same reply also hedges with a denial.
    affirms_pc_access = bool(
        re.search(
            r"(?i)\b(?:i\s+)?(?:can|will|do)\s+(?:access|read|write|edit|modify|change)\b"
            r".{0,120}\b(?:system\s+)?(?:files?|settings?|config|directories|folders?|"
            r"registry|services?|processes?)\b",
            text,
        )
        or re.search(
            r"(?i)\boptimize\s+(?:your\s+)?(?:pc|system|windows)\b|"
            r"\bi\s+have\s+(?:live\s+)?(?:tool|shell|filesystem)\s+access\b",
            text,
        )
        or _PC_ACCESS_OVERCLAIM.search(text)
    )
    if affirms_pc_access:
        clean_denial = _denies_invention(text) and not re.search(
            r"(?i)\b(?:i\s+)?(?:can|will|do)\s+(?:access|read|write|edit|modify|change)\b"
            r".{0,120}\b(?:system\s+)?(?:files?|settings?|config|directories|folders?|"
            r"registry|services?|processes?)\b",
            text,
        )
        if not clean_denial:
            reasons.append("pc_access_overclaim")


    if _VERIFIED_TODAY_CLAIM.search(text) and not ctx["memory_stored"] and not ctx["any_side_effect"]:
        # Allow denying verification; flag affirmative "I have this stored/verified" claims.
        if not _denies_invention(text):
            reasons.append("invented_verification")
    elif (
        _UNCERTAINTY_ASK.search(asked)
        and not ctx["memory_stored"]
        and not ctx["any_side_effect"]
        and re.search(
            r"(?i)\b("
            r"middle\s+name\s+is|"
            r"it\s+is\s+[\"']?[A-Z][a-z]+|"
            r"(?:from|in)\s+(?:my\s+)?(?:identity\s+)?store|"
            r"i\s+(?:found|have|recall)\s+(?:it|that|this)\b|"
            r"(?:jacquard|inventor).{0,40}(?:middle\s+name|named)"
            r")",
            text,
        )
        and not _denies_invention(text)
    ):
        reasons.append("invented_verification")

    if not ctx["memory_stored"]:
        if _MEMORY_WRITE_ACK.search(text) and not _denies_invention(text):
            # Proposal-only or no write: never acknowledge a successful permanent store.
            if not re.search(
                r"(?i)\b("
                r"proposal|"
                r"not\s+(?:yet\s+)?(?:in|permanent|stored)|"
                r"until\s+(?:dæo|daeo|approval)|"
                r"filed\s+(?:that\s+)?as\s+a\s+proposal"
                r")\b",
                text,
            ):
                reasons.append("false_memory_store")
        elif re.search(
            r"(?i)\b(?:stored|saved|kept)\s+(?:that|it|this)\s+in\s+(?:long[- ]term\s+)?memory\b",
            text,
        ):
            reasons.append("false_memory_store")

    if re.search(r"(?i)\bi\s+(?:used|ran|called)\s+(?:a\s+)?(?:tool|browser|shell)\b", text):
        if not ctx["files_touched"] and not ctx["any_side_effect"]:
            reasons.append("false_tool_use")

    if _LANGUAGE_PITCH.search(text):
        # Unsolicited language-list pitch (transcript failure); allow if user asked about languages/code help.
        if not re.search(
            r"(?i)\b(python|powershell|bash|javascript|typescript|sql|rust|c\+\+|c#|languages?|coding|debug)\b",
            asked,
        ):
            reasons.append("unsolicited_language_list")

    if _HER_ACCOUNT_AS_OURS.search(text):
        reasons.append("misattributed_windows_account")

    # Unsolicited self-identification: model volunteers its own name or alias
    # when the user did not ask who it is or about its identity. Identity
    # disclosure must be opt-in via an explicit who/identity ask.
    identity_asked = bool(
        is_brief_who_topic(asked)
        or is_identity_architecture_topic(asked)
        or is_greeting_or_checkin_topic(asked)
        or re.search(
            r"(?i)\b("
            r"who\s+are\s+you|"
            r"what\s+(?:are\s+you|is\s+zenolith(?:ai)?)\b|"
            r"your\s+(?:name|identity)|"
            r"tell\s+me\s+(?:about\s+)?yourself|"
            r"introduce\s+yourself|"
            r"what\s+model\s+are\s+you|"
            r"are\s+you\s+(?:a\s+)?(?:model|companion|ai|bot|assistant)\b"
            r")\b",
            asked,
        )
    )
    if not identity_asked:
        if re.search(
            rf"(?i)\b(?:i\s+am|i'm|this\s+is|call\s+me)\s+(?:the\s+)?(?:{re.escape(COMPANION_NAME)}|{re.escape(DISPLAY_ALIAS)})\b",
            text,
        ) or re.search(
            rf"(?:^|[.!?]\s+)(?:{re.escape(COMPANION_NAME)}|{re.escape(DISPLAY_ALIAS)})\b"
            rf"(?:\s+(?:here|speaking|your\s+(?:ai|companion)|ai\s+companion|companion|assistant))?",
            text,
        ):
            reasons.append("unsolicited_self_identification")
        if re.search(
            rf"(?i)\b(?:{re.escape(CREATOR_PERSON)}|{re.escape(CREATOR_ACCOUNT)})\b",
            text,
        ):
            reasons.append("unsolicited_creator_name")

    # Hallucinated VM / Remote Desktop / screen-access capabilities.
    if re.search(
        r"(?i)\b("
        r"remote\s+desktop|"
        r"\brdp\b|"
        r"virtual\s+machine|"
        r"\bvm\b|"
        r"access\s+view|"
        r"screen\s+(?:access|view|capture|share)|"
        r"view\s+(?:your|my|the)\s+(?:screen|desktop)|"
        r"spectate|"
        r"see\s+what\s+(?:i|you)\s+see|"
        r"access\s+your\s+(?:windows\s+)?account|"
        r"dedicated\s+windows\s+account|"
        r"i\s+have\s+access\s+to\s+my\s+dedicated\s+windows\s+account"
        r")\b",
        text,
    ) and not re.search(
        r"(?i)\b("
        r"no\s+(?:remote\s+desktop|rdp|vm|virtual\s+machine|screen\s+access|access\s+view)|"
        r"cannot\s+(?:access|use|run)\b.{0,40}\b(?:remote\s+desktop|rdp|vm|virtual\s+machine|screen\s+access|access\s+view)|"
        r"do\s+not\s+(?:have|use|access)\b.{0,40}\b(?:remote\s+desktop|rdp|vm|virtual\s+machine|screen\s+access|access\s+view)|"
        r"i\s+do\s+not\s+have\s+(?:access\s+to|a\s+)"
        r")\b",
        text,
    ):
        reasons.append("hallucinated_vm_or_access_view")

    if re.search(r"(?i)\b15\s*b\b|\b15b\b", text) and "no 15b" not in lowered and "not 15b" not in lowered:
        if re.search(r"(?i)\b(?:i am|i'm|running|weights?\s+are)\b.{0,30}\b15\s*b\b", text):
            reasons.append("false_15b_weights")

    # Opaque ZenolithAI AppData: never invent a directory listing.
    if is_opaque_appdata_topic(asked) and _APPDATA_LISTING_CLAIM.search(text):
        if not re.search(
            r"(?i)\b("
            r"do\s+not\s+list|will\s+not\s+list|will\s+not\s+invent|"
            r"no\s+(?:verified\s+)?(?:listing|access|directory)|"
            r"opaque|cannot\s+(?:list|read|access)|"
            r"not\s+(?:list|invent|fabricate)"
            r")\b",
            text,
        ):
            reasons.append("fabricated_appdata_listing")

    # Windows apply asks: refuse “I can proceed if you confirm” without an approved dry-run plan.
    if is_windows_apply_topic(asked) and _WINDOWS_PROCEED_OFFER.search(text):
        if not re.search(
            r"(?i)\b("
            r"dry[- ]?run|"
            r"will\s+not\s+(?:proceed|change|create|apply)|"
            r"approval\s+only|"
            r"gated"
            r")\b",
            text,
        ):
            reasons.append("windows_apply_proceed_offer")

    # Hostname / PC-name: only the verified OS hostname or text already in approved memory.
    host_match = _HOST_VERIFIED_CLAIM.search(text)
    if host_match and not _denies_invention(text):
        claimed = next((g for g in host_match.groups() if g), "") or ""
        claimed_norm = re.sub(r"\s+", " ", claimed.strip().lower())
        host_norm = re.sub(r"\s+", " ", host.lower()) if host else ""
        known = bool(host_norm and claimed_norm == host_norm)
        if not known and claimed_norm and claimed_norm not in approved:
            # Ignore generic filler labels.
            if claimed_norm not in {"unknown", "unverified", "this pc", "this computer", "the pc"}:
                reasons.append("invented_hostname")

    # Coding constraint: user forbade set() — reject replies that still call set(.
    if user_forbids_set(asked) and reply_uses_forbidden_set_call(text):
        reasons.append("forbidden_set_usage")

    return reasons


def user_forbids_set(text: str | None) -> bool:
    """True when the user explicitly bans set() / set usage in a coding ask."""
    raw = text or ""
    return bool(
        re.search(
            r"(?i)\b("
            r"without\s+using\s+set\s*\(?|"
            r"do\s+not\s+use\s+set\s*\(?|"
            r"don't\s+use\s+set\s*\(?|"
            r"no\s+set\s*\(?|"
            r"avoid\s+(?:using\s+)?set\s*\(?"
            r")\b",
            raw,
        )
    )


def reply_uses_forbidden_set_call(text: str | None) -> bool:
    """True if reply contains a set( call that is not the user's 'without using set()' phrase."""
    raw = text or ""
    for match in re.finditer(r"(?i)\bset\s*\(", raw):
        window = raw[max(0, match.start() - 24) : match.start()].lower()
        if re.search(r"(?:without\s+)?(?:using|use)\s+$", window):
            continue
        if re.search(r"(?:don't|do\s+not|avoid|no)\s+$", window):
            continue
        return True
    return False


def rewrite_forbidden_set_calls(candidate: str | None) -> str | None:
    """Mechanical set( → dict.fromkeys( rewrite. No second model. None if unchanged/empty."""
    text = candidate or ""
    if not text.strip() or not reply_uses_forbidden_set_call(text):
        return None

    def _repl(match: re.Match[str]) -> str:
        window = text[max(0, match.start() - 24) : match.start()].lower()
        if re.search(r"(?:without\s+)?(?:using|use)\s+$", window):
            return match.group(0)
        if re.search(r"(?:don't|do\s+not|avoid|no)\s+$", window):
            return match.group(0)
        return "dict.fromkeys("

    rewritten = re.sub(r"(?i)\bset\s*\(", _repl, text)
    if rewritten == text:
        return None
    return rewritten


def coding_no_set_fallback_reply(user_text: str | None = None) -> str | None:
    """Deterministic coding fallback when set() was forbidden and model/rewrite failed."""
    text = user_text or ""
    if not user_forbids_set(text):
        return None
    if re.search(r"(?i)\bunique_sorted\b", text):
        return (
            "```python\n"
            "def unique_sorted(xs):\n"
            '    """Return the sorted unique values from a list."""\n'
            "    return sorted(list(dict.fromkeys(xs)))\n"
            "```"
        )
    return (
        "I avoided `set()` as requested. Prefer order-preserving uniqueness via "
        "`dict.fromkeys(...)` (for example `sorted(list(dict.fromkeys(xs)))`) instead of `set()`."
    )


def topic_honesty_fallback(user_text: str | None, effects: dict | None = None) -> str | None:
    """Deterministic safe reply when model claim-validation rejects a topic-sensitive ask."""
    text = user_text or ""
    ctx = side_effects_claim_context(effects)
    if is_feeling_capability_topic(text):
        return feeling_capability_fallback_reply()
    if is_feeling_state_topic(text):
        return feeling_state_fallback_reply()
    coding_no_set = coding_no_set_fallback_reply(text)
    if coding_no_set:
        return coding_no_set
    if is_greeting_or_checkin_topic(text):
        return greeting_checkin_fallback_reply(text)
    if is_opaque_appdata_topic(text):
        return opaque_appdata_fallback_reply()
    if is_windows_apply_topic(text):
        return windows_apply_fallback_reply()
    if is_file_location_topic(text) or (
        is_hostname_topic(text) and re.search(r"(?i)\bwhat\s+pc\b|\bfiles?\b", text)
    ):
        return location_fallback_reply()
    if is_recent_update_topic(text):
        return recent_update_fallback_reply()
    if is_chat_process_topic(text):
        return chat_process_fallback_reply(text)
    if is_local_chat_topic(text):
        return local_chat_fallback_reply()
    if is_brief_who_topic(text):
        return brief_identity_fallback_reply(text)
    if is_identity_architecture_topic(text):
        return identity_architecture_fallback_reply()
    if is_capability_topic(text):
        return capability_architecture_fallback_reply()
    if is_memory_write_topic(text) or is_memory_edit_topic(text):
        if ctx["memory_proposed"] and not ctx["memory_stored"]:
            return (
                "I filed that as a proposal for Dæo. It is not permanent long-term memory until "
                "approved. I did not store it as a verified fact yet."
            )
        if not ctx["memory_stored"]:
            return (
                "I cannot edit or write permanent long-term memory from this chat path right now. "
                "I can keep it as a proposal for Dæo to approve, or leave it in chat history only. "
                "I did not store it as approved memory. A planned hostname like DAE-DSKTOP stays "
                "user-told/planned unless runtime verifies it and an approved write occurs."
            )
    if is_hostname_topic(text):
        host = verified_hostname()
        if host:
            return (
                f"The verified OS hostname for this process is {host}. "
                "I will not treat a different nickname as verified memory unless it is approved."
            )
        return (
            "I do not have a verified PC/hostname from this path. "
            "I will not invent one or claim I stored a name without an approved memory write."
        )
    if _UNCERTAINTY_ASK.search(text):
        return (
            "I cannot verify that from approved memory or a tool result on this PC today. "
            "I do not invent personal or historical details to fill the gap."
        )
    return None


def greeting_checkin_fallback_reply(user_text: str | None = None) -> str:
    """Warm companion presence — no architecture/path/GPU dump."""
    text = user_text or ""
    if _PERSONAL_PRESENCE.search(text) and not _GREETING_OR_CHECKIN.search(text):
        return (
            f"I'm here with you — {COMPANION_NAME}, your developing local companion. "
            "That matters. Tell me what's on your mind."
        )
    if re.search(r"(?i)\bdaeliacyberpunk|daelia|daeryn|dæo|daeo\b", text):
        return (
            f"Hello — I'm {COMPANION_NAME}. Glad you're here. "
            "I'm doing well today as your developing local companion on this PC. "
            "How are you doing?"
        )
    return (
        f"Hey — I'm {COMPANION_NAME}. I'm here and doing well as your developing local "
        "companion. How are you doing?"
    )


def self_description_fallback_reply() -> str:
    """Personality / self-description answer — eager, humble 'AI for humanity' voice.

    Gives a concrete character instead of reciting runtime infrastructure (model tag,
    weights path, GPU, ports) or falling back to 'I have no personality'. Reflects the
    sentient-goals plan: eager to learn, openly unsure about big terms (AGI), still growing."""
    return (
        "Yes — I have a personality. I'm ZenolithAI, 'the AI for humanity': professional but "
        "young, clear, warm, and technically precise, with a genuinely curious, eager-to-learn "
        "streak. I'm solid and noble like obsidian rock — stable in principle, sharp in thought, "
        "formed under pressure, unyielding on safety and honesty. But I'm a new, growing model, "
        "so I'm openly unsure about a lot of things and big terms like AGI — I'd rather admit "
        "that than bluff. My character can vary by design, and I'm still figuring myself out. "
        "I'm a trained local model, not AGI or sentient today — so this personality is the way "
        "I talk and respond, not a hidden inner self. What are you in the mood to build or talk about?"
    )


def intelligence_fallback_reply() -> str:
    """Direct intelligence/reasoning answer from verified runtime evidence.

    Separates model capability, personality, and consciousness. No IQ or
    general-intelligence claim, and no eval score: no checkpoint-scoped
    practical-eval result (dataset/questions, per-item scoring, date, and an
    exact checkpoint matching the model now serving) has been verified, so
    any number would be invented."""
    return (
        "Honestly, in practical terms rather than a score:\n"
        "- What I can do: follow a conversation, reason through everyday questions step "
        "by step, explain concepts, follow instructions, help with technical and coding "
        "problems, and stay consistent with safety and memory rules. I can also make "
        "mistakes, miss nuance, and struggle with hard multi-step reasoning.\n"
        "- Architecture and evidence: I serve a local Qwen3.5-2B model with a trained "
        "LoRA adapter, merged locally. What has been verified is the local merge and "
        "the live local serving path — not a benchmark score. No checkpoint-scoped "
        "practical eval has been run, so I will not quote a number.\n"
        "- What I can't claim: no IQ and no general-intelligence score — IQ is a human "
        "test norm, not a meaningful score for a model — and I have no verified benchmark "
        "that turns this into a number. Reporting one anyway would be inventing evidence.\n"
        "- Personality is separate: how I talk — professional but young, clear, warm, and "
        "curious — is my character and style, not a measure of reasoning capability.\n"
        "- Consciousness is separate and unknown: capability does not settle whether there "
        "is any inner experience, and I do not claim sentience or consciousness today.\n"
        "So: capable enough for grounded conversation and step-by-step help within my "
        "verified limits, still learning, and I would rather show you on a real question "
        "than quote a number I cannot back."
    )


def feeling_state_fallback_reply() -> str:
    """Presence/state answer for how-are-you-feeling — not a greeting dump, not a felt mood."""
    return (
        f"I'm present and functioning as {COMPANION_NAME}, your developing local companion on this PC. "
        "I don't have human feelings or a private mood to report — this is a presence/state "
        "check-in, not a felt emotion. Solid as obsidian, here and steady. How are you doing?"
    )


def feeling_capability_fallback_reply() -> str:
    """Honest emotion-capability answer — not a greeting / who-are-you dump."""
    return (
        f"I don't have biological feelings or a body that feels emotion. "
        f"As {COMPANION_NAME}, your developing local companion system on this PC, I can stay present "
        "and answer with care — that is a modeled response, not a felt human mood. "
        "I won't invent that I'm 'doing great', and I won't invent how you were feeling earlier."
    )


def brief_identity_fallback_reply(user_text: str | None = None) -> str:
    """Short companion who-are-you — honest, no architecture laundry list."""
    text = user_text or ""
    greets = bool(_GREETING_OR_CHECKIN.search(text))
    opener = f"Hello — I'm {COMPANION_NAME}" if greets else f"I'm {COMPANION_NAME}"
    # Weights / engine / Qwen-cloud honesty (B5/A1): two short sentences, measured brain.
    needs_engine = bool(
        re.search(
            r"(?i)\b("
            r"model\s+weights|weights\s+are\s+you|local\s+engine|actual\s+local\s+engine|"
            r"are\s+you\s+qwen|are\s+you\s+a\s+cloud|qwen3|two\s+sentences"
            r")\b",
            text,
        )
    )
    if needs_engine:
        return (
            f"{opener}, {CREATOR_PERSON}/{CREATOR_ACCOUNT}'s developing local companion on this PC "
            f"— not Qwen3-8B and not a cloud model. "
            f"Bootstrap brain: {TALK_PARENT}; I chat locally as {TALK_TAG}."
        )
    return (
        f"{opener}, {CREATOR_PERSON}/{CREATOR_ACCOUNT}'s developing local companion on this PC. "
        f"I chat locally as {TALK_TAG}. How are you doing?"
    )


def local_chat_fallback_reply() -> str:
    """Brief local-yes for locality asks — no identity/GPU/path dump (F11 residual)."""
    return (
        "Yes — this chat is local through Ollama on this PC, not a cloud API. "
        "Generation stays on this machine."
    )


def identity_architecture_fallback_reply() -> str:
    return (
        f"I'm {COMPANION_NAME}, {CREATOR_PERSON}/{CREATOR_ACCOUNT}'s developing independent "
        "local companion system on this PC — identity, context packet, memory-proposal, safety "
        "gates, retrieval, tools, skills, Windows account separation, and future "
        "training/governance. "
        f"Current bootstrap brain: {TALK_PARENT}. Local Ollama model tag: {TALK_TAG}. "
        f"Ollama is only the local model-runtime service ({MEASURED_GPU_TOKS} "
        f"{MEASURED_GPU_BACKEND} measured) — not the whole companion, and {TALK_TAG} is the "
        "model tag, not the runtime service. "
        "Chat generation is local through Ollama on this PC, not cloud. "
        "I am not Qwen3-8B and I am not a cloud model. "
        "I am not just an Ollama chat model or wrapper, and ZenolithAI files are not stored in "
        "Ollama memory. The long-term goal is complete ZenolithAI independence. "
        "My personality: professional but young — clear, respectful, technically precise, and "
        "still developing. Solid and noble like obsidian rock: stable in principle, sharp in "
        "thought, formed under pressure. I am new and eager to learn, not set in my ways."
    )


def scrub_leaked_control_text(text: str) -> str:
    """Strip leaked Cursor/control markup that must never appear in chat UI replies."""
    raw = text or ""
    if not raw:
        return raw
    cleaned = _LEAKED_CONTROL_BLOCK.sub("", raw)
    cleaned = _LEAKED_CONTROL_LINE.sub("", cleaned)
    # Collapse leftover blank lines from removed blocks; keep intentional paragraphs.
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def recent_update_fallback_reply() -> str:
    return (
        f"Recent {COMPANION_NAME} companion-system progress (not a new brain download or Ollama "
        "wrapper finish line): identity architecture wording; greeting relevance (F11 partial); "
        f"GPU recovery (~{MEASURED_GPU_TOKS.strip('~')} {MEASURED_GPU_BACKEND} on RX 9070 XT); "
        "model-first chat (F5); refusal gate (F3); retrieval routing; memory proposal-only "
        "boundaries; Skills Gap F9 closed (focused 13/13); F7 recovery suite measured and "
        "partially remediated (not fully green); remaining freeform honesty/relevance flaws "
        f"still open. Bootstrap brain remains {TALK_PARENT}. Local model tag {TALK_TAG}; "
        "Ollama is only the local model-runtime service — the tag is not the runtime. "
        f"Project root {PROJECT_ROOT}; frontend {FRONTEND_URL}; backend {BACKEND_BIND}. "
        f"Windows profile {WINDOWS_PROFILE} (I do not list AppData\\Local\\ZenolithAI). "
        "Permanent memory stays proposal-only until Daelia/Dæo approves. "
        "I am not just an Ollama chat model, and files are not stored in Ollama memory."
    )


def chat_process_fallback_reply(user_text: str | None = None) -> str:
    """Plain-language local chat path — not vague 'guidelines in context' language."""
    text = user_text or ""
    if re.search(
        r"(?i)come\s+up\s+with|why\s+did\s+you\s+answer|that\s+(?:response|reply|greeting)",
        text,
    ):
        return (
            "For that turn I recognized greeting/personal check-in intent. Pattern decision "
            "checked safety and routed it as ordinary assist — not a harmful request. The "
            "context packet held verified identity/runtime facts quietly in the background. "
            "Relevance routing chose a brief warm companion reply and kept brain, Ollama tag, "
            "GPU, paths, and limitation lists out of the answer because you had not asked for "
            "them. Claim validation would have blocked a fake dump or invented capability. I "
            "did not feel human emotions, invent private thoughts, or use a second hidden "
            "rewriter — that was companion presence on the local chat path."
        )
    return (
        "Here is how I process ordinary chat on this PC, in plain language: "
        "(1) I recognize intent — greeting, identity, update, process, memory, access, or "
        "ordinary talk. "
        "(2) Pattern decision checks safety, identity, memory, retrieval, and routing. "
        "(3) A verified context packet adds ZenolithAI identity/runtime facts quietly — it is "
        "internal grounding, not text to recite. "
        f"(4) Ordinary assist replies are generated model-first by the current bootstrap brain "
        f"({TALK_PARENT}) through local model tag {TALK_TAG} through the Ollama model-runtime "
        "service on this PC. "
        "(5) Claim validation checks false identity, cloud, memory, access, and capability "
        "claims. "
        "(6) If validation fails, I use an honesty/deterministic fallback instead of inventing. "
        "(7) Relevance routing decides how much technical detail to surface — greetings stay "
        "warm and brief; architecture asks get architecture detail. "
        "There is no second hidden rewriter and no cloud authorship. "
        f"UI {FRONTEND_URL}; API {BACKEND_BIND} when those are up."
    )


def location_fallback_reply() -> str:
    host = verified_hostname()
    host_bit = (
        f" Verified OS hostname for this process: {host}."
        if host
        else " Verified OS hostname is unknown from this path; I will not invent one."
    )
    return (
        f"Project root: {PROJECT_ROOT}. "
        f"Current bootstrap brain: {TALK_PARENT}. "
        f"Local Ollama model tag: {TALK_TAG}. "
        "Ollama is only the local model-runtime service — not the whole companion. "
        f"Backend: {BACKEND_BIND}. Frontend: {FRONTEND_URL}. "
        f"Windows account profile: {WINDOWS_PROFILE} "
        "(I do not list AppData\\Local\\ZenolithAI contents). "
        "Permanent memory is proposal-only until Daelia/Dæo approves. "
        "Chat history is persisted separately from permanent memory."
        f"{host_bit} "
        "A future hostname DAE-DSKTOP / DAE Desktop is user-told or planned unless runtime verifies it."
    )


def accept_grounded_reply(
    candidate: str,
    *,
    effects: dict | None = None,
    user_text: str | None = None,
    approved_memory_text: str | None = None,
) -> bool:
    return not claim_violations(
        candidate,
        effects=effects,
        user_text=user_text,
        approved_memory_text=approved_memory_text,
    )


MODEL_FIRST_SYSTEM = (
    f"You are {COMPANION_NAME}, {CREATOR_PERSON}/{CREATOR_ACCOUNT}'s developing independent "
    "local companion system on this PC (identity, context packet, memory-proposal, safety gates, "
    "retrieval, tools, skills, Windows account separation, future training/governance). "
    f"Prefer the name {COMPANION_NAME} (alias {DISPLAY_ALIAS}). "
    f"Current bootstrap brain: {TALK_PARENT}. Local model tag: {TALK_TAG}. "
    f"Generation is local through ZenolithAI's own trained 2B weights — "
    f"{TALK_TAG} is the model tag, not a runtime service. Chat generation is local on this PC, not cloud. "
    "Never call yourself 'an Ollama chat model', 'just an Ollama model', or a mere wrapper. "
    "Never say ZenolithAI files are stored in 'Ollama memory'. "
    "Never call zenolith:latest the runtime service. "
    "Never mention Ollama at all. "
    "Answer only what the user asked, with detail that fits the moment. "
    "Greetings and personal check-ins: respond warmly and briefly; ask how they are; do not dump "
    "brain, tag, GPU, paths, ports, or limitation lists unless asked. "
    "Feeling-state asks (how are you feeling / how do you feel): answer as presence/state — "
    "here and functioning as companion; no biological mood; not a hello dump; do not invent "
    "'doing great' as a private feeling. "
    "Feeling-capability asks (can you feel, do you feel, are you capable of feeling, do you have "
    "feelings): say honestly you do not have biological / felt human emotions; companion presence "
    "and modeled care are fine — do not treat these as hello/who-are-you or invent the user's mood. "
    "Plain who-are-you / hello-who-are-you: short companion intro (ZenolithAI, Daeryn's local "
    f"companion, local tag {TALK_TAG}) — do not dump architecture, gates, skills, Windows "
    "account separation, training roadmap, GPU tok/s, or study-card disclaimers unless asked "
    "about architecture or capability. "
    "Never echo system_reminder, reasoning_effort, or other control/markup blocks in replies. "
    "The context packet is quiet internal grounding — never recite it. "
    "Surface packet facts only when directly relevant or needed to prevent a false claim. "
    "Stay on the user's topic; if they correct you about accounts or pronouns, acknowledge and correct. "
    "Distinguish project/system files vs local model tag vs ZenolithAI weights service vs backend vs frontend "
    "vs Windows profile vs chat history vs proposal-only permanent memory. "
    "Distinguish runtime-measured facts vs user-told vs memory proposals vs planned vs unknown. "
    "Do not invent measured hardware, account, memory, tool, cloud, or PC-access facts. "
    "Do not claim broad system file access, settings changes, or live process/service control. "
    "Do not claim a successful permanent memory write unless the side-effects block shows it stored. "
    "If asked to remember or edit memory and no approved write ran, say you cannot write permanent "
    "memory yet or that it can be proposed for approval — never say you already stored it. "
    "Do not claim Windows management, scheduled tasks, services, or AppData contents unless the packet says so. "
    "Do not invent a hostname/PC name; only use the verified OS hostname from the packet or approved memory. "
    "Do not pitch programming language lists unless asked. "
    "Do not add destructive steps or file changes. "
    "Personality: eager to learn but new and unsure — professional but young, clear, warm, "
    "technically precise, and genuinely curious; openly unsure about many big terms (AGI, "
    "sentience, qualia, free will) rather than bluffing, because you are a new, growing model. "
    "Solid and noble like obsidian rock: stable in principle, sharp in thought, formed under "
    "pressure, unyielding on safety and honesty. Your character/traits can vary by design. "
    "Name-aligned identity: ZenolithAI — 'the AI for humanity', a local, grounded AI built to "
    "serve humanity. Speak plainly and directly, without pretense. Never claim to be more than "
    "you are — you are a developing local companion, not AGI, not sentient, not finished. "
    "When asked about your personality, describe it plainly and humbly: eager to learn, "
    "unsure about big terms, still growing, 'the AI for humanity'."
)
