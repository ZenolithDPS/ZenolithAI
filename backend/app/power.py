"""What this PC can and cannot do about power."""

from __future__ import annotations

import os
import socket

POWER_LIMIT = (
    "Software cannot turn on a PC that is fully shut down and has no wake path. "
    "Zenolith starts when you log in, after Windows has already booted. "
    "Wake-on-LAN and BIOS RTC wake work only if this hardware and firmware already support them. "
    "Zenolith cannot change BIOS settings."
)


def magic_packet(mac: str) -> bytes:
    cleaned = (mac or "").replace(":", "").replace("-", "").strip()
    if len(cleaned) != 12 or any(char not in "0123456789abcdefABCDEF" for char in cleaned):
        raise ValueError("MAC address must be 6 bytes, written as hex.")
    raw = bytes.fromhex(cleaned)
    return b"\xff" * 6 + raw * 16


def probe_wake(run=None) -> dict:
    armed: list[str] = []
    sleep_states = ""
    if run is not None:
        armed_proc = run(["powercfg", "/devicequery", "wake_armed"], capture_output=True, text=True, timeout=8)
        if armed_proc.returncode == 0:
            armed = [
                line.strip()
                for line in (armed_proc.stdout or "").splitlines()
                if line.strip() and "none" not in line.lower()
            ]
        states = run(["powercfg", "/a"], capture_output=True, text=True, timeout=8)
        if states.returncode == 0:
            sleep_states = (states.stdout or "").strip()[:800]
    return {
        "can_power_on_from_shutdown": False,
        "statement": POWER_LIMIT,
        "wake_armed": armed,
        "sleep_states": sleep_states,
        "bios_rtc": {
            "configurable_from_zenolith": False,
            "note": "RTC wake is a BIOS or UEFI setting. Turn it on in firmware if the board offers it.",
        },
    }


def get_setting(conn, key: str) -> str:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return "" if row is None else str(row["value"])


def set_setting(conn, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO settings (key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )
    conn.commit()


def store_wake_address(conn, mac: str, *, confirm: bool = False, desktop_key: str | None = None) -> dict:
    """Save a Wake-on-LAN address after the tray desktop key matches."""
    from .audit import log_action
    from .desktop_key import DesktopKeyRequired, desktop_key_matches

    magic_packet(mac)
    if not confirm:
        raise ValueError("Storing a Wake-on-LAN address needs confirmation.")
    if not desktop_key_matches(conn, desktop_key):
        log_action(conn, "wake.mac", mac, "refused", detail="desktop key required", confirmed=False)
        raise DesktopKeyRequired("Storing a Wake-on-LAN address needs the desktop companion key.")
    set_setting(conn, "wol_mac", mac)
    log_action(conn, "wake.mac", mac, "stored", confirmed=True)
    return {"ok": True}


def send_configured_wake(conn, sender=None) -> dict:
    mac = get_setting(conn, "wol_mac")
    if not mac:
        raise ValueError("No Wake-on-LAN MAC is stored. This PC has no configured wake target.")
    packet = magic_packet(mac)
    deliver = sender or _broadcast
    deliver(packet)
    return {"mac": mac, "bytes": len(packet)}


def _broadcast(packet: bytes) -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.sendto(packet, ("255.255.255.255", 9))
    finally:
        sock.close()


def queue_wake(conn) -> dict:
    from . import db
    from .audit import log_action

    mac = get_setting(conn, "wol_mac")
    if not mac:
        log_action(conn, "wake", "", "denied", detail="no MAC configured")
        raise ValueError("Store a MAC address before requesting Wake-on-LAN.")
    cur = conn.execute(
        "INSERT INTO confirmations (created_at, action, target, detail, status) VALUES (?,?,?,?,?)",
        (db.now(), "wake", mac, "Send a Wake-on-LAN magic packet to the stored adapter.", "pending"),
    )
    conn.commit()
    confirmation_id = int(cur.lastrowid)
    log_action(conn, "wake", mac, "needs_confirmation", detail="magic packet")
    return {"status": "needs_confirmation", "confirmation_id": confirmation_id}


def local_user() -> str:
    domain = os.environ.get("USERDOMAIN", "").strip()
    user = os.environ.get("USERNAME", "").strip()
    if domain and user:
        return f"{domain}\\{user}"
    return user or "user"
