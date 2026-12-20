"""Database backups (presentation slide 37).

Copies the SQLite file safely while the app is running and keeps the most
recent ones. The app makes one a day on its own, admins can make one any time,
and `python backup.py` does the same from the command line.
"""
import os
import sqlite3
from datetime import datetime

from flask import current_app

from app.extensions import db

KEEP = 14


def folder():
    path = current_app.config["BACKUP_FOLDER"]
    os.makedirs(path, exist_ok=True)
    return path


def _database_path():
    """The SQLite file, or None for MySQL (use mysqldump) and in-memory."""
    url = db.engine.url
    if url.get_backend_name() != "sqlite" or url.database in (None, "", ":memory:"):
        return None
    return url.database


def is_supported():
    return _database_path() is not None


def existing():
    """Newest first."""
    names = sorted((f for f in os.listdir(folder())
                    if f.startswith("nearcart-") and f.endswith(".db")), reverse=True)
    out = []
    for name in names:
        info = os.stat(os.path.join(folder(), name))
        out.append({"name": name, "size_kb": round(info.st_size / 1024),
                    "made": datetime.fromtimestamp(info.st_mtime)})
    return out


def create():
    path = _database_path()
    if not path:
        return None
    target = os.path.join(folder(), f"nearcart-{datetime.now():%Y%m%d-%H%M%S}.db")
    source, copy = sqlite3.connect(path), sqlite3.connect(target)
    try:
        source.backup(copy)
    finally:
        copy.close()
        source.close()
    for old in existing()[KEEP:]:
        os.remove(os.path.join(folder(), old["name"]))
    return os.path.basename(target)


def create_if_due():
    """At most one automatic backup per day."""
    if not is_supported():
        return None
    made = existing()
    if made and made[0]["made"].date() == datetime.now().date():
        return None
    return create()
