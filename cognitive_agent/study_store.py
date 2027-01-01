"""Two versioned local checkpoints for trusted synthetic study snapshots."""
from contextlib import closing
import json
import sqlite3

from .core import canonical
from .store import Conflict


def _check_slot(slot):
    if not isinstance(slot, str) or slot not in ("a", "b"):
        raise ValueError("unknown checkpoint slot")


class StudyStore:
    def __init__(self, path):
        if str(path) in ("", ":memory:"):
            raise ValueError("use a file-backed database")
        self.path = path
        with closing(sqlite3.connect(path)) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS study_checkpoints (
                slot TEXT PRIMARY KEY, version INTEGER NOT NULL, snapshot TEXT
            )""")

    def load(self, slot):
        _check_slot(slot)
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT version, snapshot FROM study_checkpoints WHERE slot=?",
                             (slot,)).fetchone()
        if row is None:
            return 0, None
        version, data = row
        return version, json.loads(data) if data is not None else None

    def save(self, slot, snapshot, expected_version):
        if not isinstance(snapshot, dict):
            raise ValueError("expected a study snapshot object")
        return self._write(slot, canonical(snapshot), expected_version)

    def delete(self, slot, expected_version):
        # Retain the version so a stale client cannot resurrect a deleted run.
        return self._write(slot, None, expected_version)

    def _write(self, slot, data, expected_version):
        _check_slot(slot)
        if type(expected_version) is not int or expected_version < 0:
            raise ValueError("expected a nonnegative integer version")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT version FROM study_checkpoints WHERE slot=?",
                             (slot,)).fetchone()
            version = row[0] if row else 0
            if expected_version != version:
                raise Conflict("stale checkpoint version")
            db.execute("INSERT OR REPLACE INTO study_checkpoints (slot, version, snapshot) VALUES (?, ?, ?)",
                       (slot, version + 1, data))
            return version + 1
