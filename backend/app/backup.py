"""SQLite backup and restore. The restored file must pass an integrity check."""

from __future__ import annotations

import sqlite3
from pathlib import Path


def backup_database(source: Path, dest: Path) -> dict:
    if not source.is_file():
        raise FileNotFoundError(str(source))
    dest.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(source)
    dst = sqlite3.connect(dest)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return {"dest": str(dest), "integrity": integrity(dest)}


def restore_database(backup: Path, target: Path) -> dict:
    if integrity(backup) != "ok":
        raise sqlite3.DatabaseError("The backup failed its integrity check.")
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".restore")
    src = sqlite3.connect(backup)
    dst = sqlite3.connect(temporary)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    data = temporary.read_bytes()
    temporary.unlink()
    target.write_bytes(data)
    return {"target": str(target), "integrity": integrity(target)}


def integrity(path: Path) -> str:
    conn = sqlite3.connect(path)
    try:
        row = conn.execute("PRAGMA integrity_check").fetchone()
    finally:
        conn.close()
    return "" if row is None else str(row[0])
