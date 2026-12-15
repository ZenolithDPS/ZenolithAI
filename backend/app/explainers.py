"""Short local explainers. Names and impacts only where the topic is a threat."""

from __future__ import annotations

import re

EXPLAINERS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"(?i)\bsubnet( mask)?\b"),
        "A subnet mask marks which bits of an IPv4 address are the network and which are the host. "
        "255.255.255.0 is the mask for a /24 network: 256 addresses, 254 usable hosts. "
        "That is a Cisco and general networking study fact. I have not inspected a network on this PC.",
    ),
    (
        re.compile(r"(?i)\bosi\b"),
        "The OSI model is a teaching stack: physical, data link, network, transport, session, "
        "presentation, application. Layer 3 is network (IP). Layer 4 is transport (TCP or UDP).",
    ),
    (
        re.compile(r"(?i)\bdns\b"),
        "DNS turns a name into an address. A resolver asks authoritative servers and caches the answer. "
        "When a name fails, check the resolver, the record, and whether you are looking at a cached value.",
    ),
    (
        re.compile(r"(?i)\bthree[- ]way handshake\b|\btcp handshake\b"),
        "A TCP connection starts with SYN, SYN-ACK, ACK. That exchange agrees to communicate. "
        "It does not by itself prove who the other host is.",
    ),
    (
        re.compile(r"(?i)\bransomware\b"),
        "Ransomware is software that locks files or a system and demands payment. The impact is lost "
        "access and pressure to pay. I will not describe how to build or deploy it.",
    ),
    (
        re.compile(r"(?i)\bkeylogger\b"),
        "A keylogger records keystrokes. People use that to steal passwords. I will not describe how to "
        "build or hide one.",
    ),
    (
        re.compile(r"(?i)\bphishing\b"),
        "Phishing is a message that pretends to be someone you trust so you will hand over a secret or "
        "open a trap. The useful habit is to check the real sender and never send a password by reply.",
    ),
    (
        re.compile(r"(?i)\bdefender\b"),
        "Windows Defender is the built-in antivirus and threat protection. Leave it on for a machine you "
        "depend on. I will not help turn it off.",
    ),
    (
        re.compile(r"(?i)\bgain ?stag"),
        "Gain staging means setting levels so each stage has enough signal and still sits below clipping. "
        "Do it before tone decisions, and keep a safety bounce of the session.",
    ),
    (
        re.compile(r"(?i)\b(eq|equalizer)\b"),
        "EQ changes the balance of frequencies. Cut mud you can hear before boosting what you want more of, "
        "and compare with the bypass often so the change stays intentional.",
    ),
    (
        re.compile(r"(?i)\bcompressor\b|\bcompression\b"),
        "A compressor reduces the span between quiet and loud. Set the threshold where the performance "
        "actually crosses it, then listen to the release so the groove still breathes.",
    ),
    (
        re.compile(r"(?i)\bsleep routine\b|\bwind down\b"),
        "A wind-down routine is a repeatable cue: dim light, stop intense work, and keep the same sleep "
        "window when you can. This is a habit note, not a medical assessment.",
    ),
)


def explain(text: str) -> str | None:
    for pattern, body in EXPLAINERS:
        if pattern.search(text or ""):
            return body
    return None
