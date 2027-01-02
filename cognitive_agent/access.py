"""One revocable grant per integration and relationship. No private Studio authority."""
from hashlib import sha256
import json
import re
import secrets
import time
from uuid import uuid4

from . import sdk, talk
from .models import exact, text_field
from .playground import Problem

SCHEMA = """
CREATE TABLE IF NOT EXISTS grants (
    id TEXT PRIMARY KEY, entity TEXT REFERENCES entities(id) ON DELETE CASCADE,
    label TEXT NOT NULL, scope TEXT NOT NULL, digest TEXT UNIQUE NOT NULL,
    created INTEGER NOT NULL, used INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sessions (
    digest TEXT PRIMARY KEY, owner TEXT REFERENCES grants(id) ON DELETE CASCADE, expires INTEGER
);
CREATE TABLE IF NOT EXISTS attempts (
    owner TEXT REFERENCES grants(id) ON DELETE CASCADE, request_id TEXT, fingerprint TEXT,
    started INTEGER, answer TEXT, PRIMARY KEY(owner,request_id)
);
CREATE INDEX IF NOT EXISTS attempts_age ON attempts(started);
"""


def digest(value):
    return sha256(value.encode("utf-8")).hexdigest()


def manage(db, payload, now):
    """Only called through the operator console. Tokens are returned once."""
    issue = payload["action"] == "issue"
    exact(payload, {"action", "id", "revision"} | ({"label", "scope"} if issue else {"key_id"}))
    entity = payload["id"]
    if type(payload["revision"]) is not int:
        raise ValueError
    from .developers import lookup
    lookup(db, entity, payload["revision"])
    if issue:
        scope = payload["scope"]
        label = text_field(payload["label"], 40).strip()
        if scope not in ("read", "talk") or not re.fullmatch(r"[\w .-]+", label):
            raise ValueError
        if db.execute("SELECT count(*) FROM grants WHERE entity=?", (entity,)).fetchone()[0] >= 16:
            raise Problem(429, "key_limit")
        token = "ebk_" + secrets.token_urlsafe(32)
        key_id = uuid4().hex
        db.execute("INSERT INTO grants(id,entity,label,scope,digest,created) VALUES(?,?,?,?,?,?)",
                   (key_id, entity, label, scope, digest(token), now))
        return {"token": token, "key_id": key_id}
    owner = payload["key_id"]
    if not db.execute("DELETE FROM grants WHERE id=? AND entity=?", (owner, entity)).rowcount:
        raise Problem(404, "not_found")
    db.execute("DELETE FROM threads WHERE entity=? AND channel=?", (entity, owner))
    return {"revoked": True}


def inventory(db, entity):
    return [dict(row) for row in db.execute(
        "SELECT id,label,scope,created,used FROM grants WHERE entity=? ORDER BY rowid", (entity,))]


def authenticate(db, entity, token, now):
    if not isinstance(token, str) or not sdk.TOKEN.fullmatch(token):
        raise Problem(401, "unauthorized")
    if token.startswith("ebs_"):
        row = db.execute("""SELECT g.* FROM sessions s JOIN grants g ON s.owner=g.id
                            WHERE g.entity=? AND s.digest=? AND s.expires>?""",
                         (entity, digest(token), now)).fetchone()
    else:
        row = db.execute("SELECT * FROM grants WHERE entity=? AND digest=?",
                         (entity, digest(token))).fetchone()
    if not row:
        raise Problem(401, "unauthorized")
    return row


class Attempt:
    """Hooks run inside the same transactions as entity quota and journal writes."""

    def __init__(self, entity, token, request_id, message):
        self.entity, self.token, self.key = entity, token, request_id
        self.fingerprint = digest(message)

    def reserve(self, db, now):
        grant = authenticate(db, self.entity, self.token, now)
        if grant["scope"] != "talk":
            raise Problem(403, "forbidden")
        self.owner = grant["id"]
        db.execute("DELETE FROM attempts WHERE started<=?", (now-86400,))
        old = db.execute("SELECT * FROM attempts WHERE owner=? AND request_id=?",
                         (self.owner, self.key)).fetchone()
        if old:
            if old["fingerprint"] != self.fingerprint or not old["answer"]:
                raise Problem(409, "conflict")
            return json.loads(old["answer"])
        # Short burst budget in addition to the shared daily cap.
        if db.execute("SELECT count(*) FROM attempts WHERE owner=? AND started>?",
                      (self.owner, now-60)).fetchone()[0] >= 12:
            raise Problem(429, "limited")
        db.execute("INSERT INTO attempts VALUES(?,?,?,?,NULL)",
                   (self.owner, self.key, self.fingerprint, now))
        db.execute("UPDATE grants SET used=used+1 WHERE id=?", (self.owner,))

    def commit(self, db, receipt, now):
        authenticate(db, self.entity, self.token, now)
        if sdk.TOKEN.search(json.dumps(receipt)):
            raise Problem(502, "provider_unavailable")
        db.execute("UPDATE entities SET sequence=sequence+1 WHERE id=?", (self.entity,))
        sequence = db.execute("SELECT sequence FROM entities WHERE id=?", (self.entity,)).fetchone()[0]
        result = dict(entity_id=self.entity, request_id=self.key, reply=receipt["reply"],
                      delivery=receipt["delivery"], voice=receipt["voice"],
                      revision=sequence)
        db.execute("UPDATE attempts SET answer=? WHERE owner=? AND request_id=?",
                   (json.dumps(result), self.owner, self.key))
        return result


def request(path, faculties, entity_id, token, action, payload):
    from . import developers
    if action == "turn":
        exact(payload, {"request_id", "message"})
        message, key = talk.words(payload["message"]), payload["request_id"]
        if not sdk.REQUEST.fullmatch(key) or sdk.TOKEN.search(message) or sdk.TOKEN.search(key):
            raise ValueError
        attempt = Attempt(entity_id, token, key, message)
        return developers.invoke(path, faculties, entity_id, message, None, attempt)
    exact(payload, set())
    with developers.transaction(path) as db:
        now = int(time.time())
        grant = authenticate(db, entity_id, token, now)
        if action == "session":
            if not token.startswith("ebk_"):
                raise Problem(403, "forbidden")
            db.execute("DELETE FROM sessions WHERE expires<=?", (now,))
            if db.execute("SELECT count(*) FROM sessions WHERE owner=?",
                          (grant["id"],)).fetchone()[0] >= 8:
                raise Problem(429, "limited")
            session = "ebs_" + secrets.token_urlsafe(32)
            db.execute("INSERT INTO sessions VALUES(?,?,?)", (digest(session), grant["id"], now+300))
            return {"token": session, "expires_at": now+300}
        if action != "describe":
            raise ValueError
        row = developers.lookup(db, entity_id)
        config = json.loads(row["config"])
        capabilities = ["read"]
        if grant["scope"] == "talk":
            capabilities.append("talk")
        if token.startswith("ebk_"):
            capabilities.append("session")
        return dict(id=entity_id, name=config["name"], model=config["model"],
                    voice=config["voice"], input=config["input"], revision=row["revision"],
                    capabilities=capabilities)
