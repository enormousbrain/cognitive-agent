"""Revisioned records for a single synthetic Lumen in the local lab."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from .core import canonical
from .social import validate_memory
from .store import Conflict


def handle(data, path):
    """Load, replace or forget a bounded set of outcomes, never dialogue."""
    return versioned_record(data, path, "memory", validate_memory)


def versioned_record(data, path, field, validate, check_update=None):
    """Keep each experiment's validated data and revision independent."""
    # SQL identifiers come only from this fixed mapping, never a request.
    table, column = {"memory": ("social_memory", "outcomes"),
                     "journal": ("continuity_memory", "journal")}[field]
    if not isinstance(data, dict) or data.get("op") not in ("load", "save", "delete"):
        raise ValueError("Unknown memory operation")
    op = data["op"]
    expected = {"op"} if op == "load" else {"op", "revision"}
    if op == "save":
        expected.add(field)
    if data.keys() != expected:
        raise ValueError("Unexpected memory fields")
    if op != "load" and (type(data["revision"]) is not int or not 0 <= data["revision"] < 2**53 - 1):
        raise ValueError("Invalid memory revision")

    if str(path) in ("", ":memory:"):
        raise ValueError("Use a file-backed database")
    Path(path).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(f"""CREATE TABLE IF NOT EXISTS {table} (
            id INTEGER PRIMARY KEY CHECK (id = 1), revision INTEGER NOT NULL, {column} TEXT
        )""")
        if op != "load":
            db.execute("BEGIN IMMEDIATE")
        revision, raw = db.execute(
            f"SELECT revision, {column} FROM {table} WHERE id = 1"
        ).fetchone() or (0, None)
        if op == "load":
            return {"revision": revision, field: validate(json.loads(raw)) if raw is not None else None}
        if data["revision"] != revision:
            raise Conflict("Memory changed in another session. Reload before saving again.")
        value = validate(data[field]) if op == "save" else None
        if op == "save" and check_update:
            previous = validate(json.loads(raw)) if raw is not None else None
            check_update(previous, value)
        # Forget leaves a revision behind, so a stale tab cannot restore deleted data.
        db.execute(f"INSERT OR REPLACE INTO {table} (id, revision, {column}) VALUES (1, ?, ?)",
                   (revision + 1, canonical(value) if value is not None else None))
        return {"revision": revision + 1, field: value}
