"""Hosted operator grants and per-relationship sessions.

Only digests cross the storage boundary. The caller supplies the authenticated
console actor separately from the user-controlled request body.
"""
from hashlib import sha256
import re
import secrets
from uuid import uuid4

from .playground import Problem

ID = re.compile(r"[0-9a-f]{32}")
TOKEN = re.compile(r"eb[ks]_[A-Za-z0-9_-]{43}")
SECRET = re.compile(r"eb[ksci]_[A-Za-z0-9_-]{43}")
SUBJECT = re.compile(r"[A-Za-z0-9_-]{1,64}")
ACTIONS = ("issue", "rotate", "revoke", "forget")


def _digest(value):
    return sha256(value.encode("ascii")).hexdigest()


def _id(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise Problem(400, "invalid_id")
    return value


def token_digest(raw):
    if not isinstance(raw, str) or not TOKEN.fullmatch(raw):
        raise Problem(401, "unauthorized")
    return _digest(raw)


def manage(body, rpc, who, account):
    """Return the new credential once, only after a successful database write."""
    action = body.get("action") if isinstance(body, dict) else None
    expected = {"action", "id", "revision"} | ({"label", "scope"} if action == "issue" else {"key_id"})
    if (action not in ACTIONS or set(body) != expected or type(body["revision"]) is not int
            or not 1 <= body["revision"] <= 2**31-1):
        raise Problem(400, "invalid_request")
    if (not isinstance(who, str) or not re.fullmatch("[0-9a-f]{64}", who)
            or not isinstance(account, str) or not account):
        raise Problem(401, "unauthorized")
    args = dict(who=who, account=account, id=_id(body["id"]), revision=body["revision"])
    if action == "issue":
        label = body["label"]
        if (body["scope"] not in ("read", "talk") or not isinstance(label, str)
                or not re.fullmatch(r"[\w .-]{1,40}", label.strip())):
            raise Problem(400, "invalid_grant")
        args.update(label=label.strip(), scope=body["scope"], key_id=uuid4().hex)
    else:
        args["key_id"] = _id(body["key_id"])
    token = None
    if action in ("issue", "rotate"):
        token = "ebk_" + secrets.token_urlsafe(32)
        args["digest"] = _digest(token)
    result = rpc("key_" + action, args)
    if not isinstance(result, dict) or result.get("ok") is not True:
        raise Problem(503, "storage_unavailable")
    if token is not None:
        return {"key_id": args["key_id"], "token": token}
    return {"ok": True}


def describe(rpc, entity_id, token):
    """An omitted ID is reserved for MCP discovery of the bearer-bound entity."""
    args = {"token": token_digest(token)}
    if entity_id is not None:
        args["id"] = _id(entity_id)
    data = rpc("key_describe", args)
    fields = ("id", "name", "model", "voice", "input")
    if (not isinstance(data, dict) or type(data.get("revision")) is not int
            or not all(isinstance(data.get(k), str) and not SECRET.search(data[k]) for k in fields)
            or not ID.fullmatch(data["id"]) or (entity_id is not None and data["id"] != entity_id)
            or not isinstance(data.get("capabilities"), list) or "read" not in data["capabilities"]
            or any(cap not in ("read", "talk", "session") for cap in data["capabilities"])):
        raise Problem(503, "invalid_description")
    return {k: data[k] for k in (*fields, "revision", "capabilities")}


def session(rpc, entity_id, token, payload):
    """Only an explicit empty object selects the default relationship."""
    args = dict(id=_id(entity_id), token=token_digest(token))
    if not token.startswith("ebk_"):
        raise Problem(403, "forbidden")
    if not isinstance(payload, dict) or set(payload) - {"subject"}:
        raise Problem(400, "invalid_request")
    if "subject" in payload:
        subject = payload["subject"]
        if not isinstance(subject, str) or not SUBJECT.fullmatch(subject) or SECRET.search(subject):
            raise Problem(400, "invalid_subject")
        args["subject"] = _digest(subject)
    child = "ebs_" + secrets.token_urlsafe(32)
    args["session"] = _digest(child)
    result = rpc("key_session", args)
    if not isinstance(result, dict) or type(result.get("expires_at")) is not int:
        raise Problem(503, "storage_unavailable")
    return {"token": child, "expires_at": result["expires_at"]}
