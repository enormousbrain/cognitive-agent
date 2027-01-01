"""A versioned social memory for the single synthetic Lumen in the local lab."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from .core import canonical
from .social import validate_memory
from .store import Conflict


def handle(data, path):
    """Load, replace or forget a bounded set of outcomes, never dialogue."""
    if not isinstance(data, dict) or data.get("op") not in ("load", "save", "delete"):
        raise ValueError("Unknown memory operation")
    op = data["op"]
    expected = {"op"} if op == "load" else {"op", "revision"}
    if op == "save":
        expected.add("memory")
    if data.keys() != expected:
        raise ValueError("Unexpected memory fields")
    if op != "load" and (type(data["revision"]) is not int or not 0 <= data["revision"] < 2**53 - 1):
        raise ValueError("Invalid memory revision")
    memory = validate_memory(data["memory"]) if op == "save" else None

    if str(path) in ("", ":memory:"):
        raise ValueError("Use a file-backed database")
    Path(path).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS social_memory (
            id INTEGER PRIMARY KEY CHECK (id = 1), revision INTEGER NOT NULL, outcomes TEXT
        )""")
        if op != "load":
            db.execute("BEGIN IMMEDIATE")
        revision, raw = db.execute(
            "SELECT revision, outcomes FROM social_memory WHERE id = 1"
        ).fetchone() or (0, None)
        if op == "load":
            return {"revision": revision, "memory": validate_memory(json.loads(raw)) if raw is not None else None}
        if data["revision"] != revision:
            raise Conflict("Memory changed in another session. Reload before saving again.")
        # Forget leaves a revision behind, so a stale tab cannot restore deleted outcomes.
        db.execute("INSERT OR REPLACE INTO social_memory (id, revision, outcomes) VALUES (1, ?, ?)",
                   (revision + 1, canonical(memory) if memory is not None else None))
        return {"revision": revision + 1, "memory": memory}
