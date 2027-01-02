"""Single-operator loopback console. One SQLite file independent of private Studio."""
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
import time
from uuid import uuid4

from . import access, personal, playground, talk
from .models import exact
from .playground import Problem

DEFAULT = Path.home() / ".cognitive-agent" / "developers.sqlite3"
SCHEMA = """
CREATE TABLE IF NOT EXISTS entities (
    id TEXT PRIMARY KEY, config TEXT NOT NULL, revision INTEGER NOT NULL,
    day INTEGER DEFAULT 0, used INTEGER DEFAULT 0, lease TEXT, until INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS threads (
    entity TEXT REFERENCES entities(id) ON DELETE CASCADE,
    channel TEXT, memory TEXT NOT NULL, receipt TEXT NOT NULL, PRIMARY KEY(entity, channel)
);
"""


@contextmanager
def transaction(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not path.exists():
        path.touch(mode=0o600, exist_ok=True)
    db = sqlite3.connect(path, timeout=3)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(SCHEMA + access.SCHEMA)
        with db:
            db.execute("BEGIN IMMEDIATE")
            if "sequence" not in {row[1] for row in db.execute("PRAGMA table_info(entities)")}:
                db.execute("ALTER TABLE entities ADD COLUMN sequence INTEGER NOT NULL DEFAULT 0")
            yield db
    finally:
        db.close()


def lookup(db, entity_id, revision=None):
    row = db.execute("SELECT * FROM entities WHERE id=?", (entity_id,)).fetchone()
    if not row:
        raise Problem(404, "not_found")
    if revision is not None and (type(revision) is not int or row["revision"] != revision):
        raise Problem(409, "refresh_required")
    return row


def used(row, now):
    return row["used"] if row["day"] == now // 86400 else 0


def thread(db, entity_id, channel):
    row = db.execute("SELECT memory,receipt FROM threads WHERE entity=? AND channel=?",
                     (entity_id, channel)).fetchone()
    return (json.loads(row[0]), json.loads(row[1])) if row else (personal.empty(), None)


def invoke(path, faculties, entity_id, message, revision, attempt=None):
    """Reserve before calling a provider. Never hold a write transaction across I/O."""
    message = talk.words(message).strip()
    channel = "playground"
    lease = uuid4().hex
    with transaction(path) as db:
        now = int(time.time())
        if attempt:
            replay = attempt.reserve(db, now)
            if replay:
                return replay
            channel = attempt.owner
        row = lookup(db, entity_id, revision)
        config = json.loads(row["config"])
        memory, _ = thread(db, entity_id, channel)
        if row["until"] > now:
            raise Problem(409, "busy")
        count = used(row, now)
        if count >= config["daily_limit"]:
            raise Problem(429, "daily_limit")
        db.execute("UPDATE entities SET day=?, used=?, lease=?, until=? WHERE id=?",
                   (now // 86400, count + 1, lease, now + 90, entity_id))
    try:
        receipt, memory = playground.run(entity_id, config, memory, message, now, faculties)
        with transaction(path) as db:
            current = lookup(db, entity_id, row["revision"])
            if current["lease"] != lease or current["until"] <= int(time.time()):
                raise Problem(409, "expired")
            db.execute("INSERT OR REPLACE INTO threads VALUES (?,?,?,?)",
                       (entity_id, channel, json.dumps(memory), json.dumps(receipt)))
            db.execute("UPDATE entities SET until=0, lease=NULL WHERE id=?", (entity_id,))
            return attempt.commit(db, receipt, int(time.time())) if attempt else receipt
    except Exception:
        with transaction(path) as db:
            db.execute("UPDATE entities SET until=0, lease=NULL WHERE id=? AND lease=?", (entity_id, lease))
        raise


def describe(row, now):
    return dict(id=row["id"], config=json.loads(row["config"]), revision=row["revision"],
                used=used(row, now))


def console(path, faculties, payload):
    action = payload["action"]
    now = int(time.time())
    if action == "turn":
        exact(payload, {"action", "id", "revision", "message"})
        if type(payload["revision"]) is not int:
            raise ValueError
        invoke(path, faculties, payload["id"], payload["message"], payload["revision"])
        action = "get"
        payload = {"action": action, "id": payload["id"]}
    with transaction(path) as db:
        if action in ("issue", "revoke"):
            return access.manage(db, payload, now)
        if action == "list":
            exact(payload, {"action"})
            return {"entities": [describe(r, now) for r in db.execute("SELECT * FROM entities ORDER BY rowid")]}
        if action == "create":
            exact(payload, {"action", "config"})
            config = playground.settings(payload["config"], faculties)
            entity_id = uuid4().hex
            db.execute("INSERT INTO entities(id, config, revision) VALUES(?,?,1)",
                       (entity_id, json.dumps(config)))
        else:
            entity_id = payload["id"]
            if action == "get":
                exact(payload, {"action", "id"})
            else:
                keys = {"action", "id", "revision"}
                exact(payload, keys | {"config"} if action == "save" else keys)
                if type(payload["revision"]) is not int:
                    raise ValueError
                row = lookup(db, entity_id, payload["revision"])
                if action == "delete":
                    db.execute("DELETE FROM entities WHERE id=?", (entity_id,))
                    return {"deleted": True}
                if action == "save":
                    config = playground.settings(payload["config"], faculties)
                    if config["name"] != json.loads(row["config"])["name"]:
                        raise Problem(409, "immutable_name")
                    db.execute("UPDATE entities SET config=? WHERE id=?", (json.dumps(config), entity_id))
                elif action == "clear":
                    db.execute("DELETE FROM threads WHERE entity=? AND channel='playground'", (entity_id,))
                else:
                    raise ValueError
                db.execute("UPDATE entities SET revision=revision+1 WHERE id=?", (entity_id,))
        memory, receipt = thread(db, entity_id, "playground")
        return {**describe(lookup(db, entity_id), now), "memory": memory, "receipt": receipt,
                "keys": access.inventory(db, entity_id)}
