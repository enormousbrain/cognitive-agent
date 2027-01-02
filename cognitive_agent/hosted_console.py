"""Authenticated entity management and model execution shared with the public API."""
from hashlib import sha256
import re

from . import personal, playground, talk
from .models import exact
from .playground import Problem

ACTIONS = {"list": set(), "usage": set(), "models": set(), "create": {"config"}, "get": {"id"},
           "save": {"id", "revision", "config"}, "clear": {"id", "revision"},
           "delete": {"id", "revision"}, "turn": {"id", "revision", "message", "request_id"}}
SECRET = re.compile(r"eb[ksci]_[a-zA-Z0-9_-]{43}")


def digest(value):
    return sha256(value.encode("utf-8")).hexdigest()


def execute(rpc, context, message, key, faculties, token):
    talk.words(message)
    if (not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", key)
            or SECRET.search(message) or SECRET.search(key)):
        raise ValueError
    context = dict(context, request_id=key, fingerprint=digest(message))
    start = rpc("turn_reserve", context)
    if "replay" in start:
        return start["replay"]
    context["lease"] = start["lease"]
    try:
        receipt, memory = playground.run(context["id"], start["config"], start["memory"] or personal.empty(),
                                         message, start["now"], faculties, token)
        if SECRET.search(receipt["reply"]):
            raise Problem(502, "provider_unavailable")
    except Exception:
        rpc("turn_cancel", context)
        raise
    return rpc("turn_commit", dict(context, receipt=receipt, memory=memory))["receipt"]


def manage(body, rpc, who, account, faculties, token=None):
    action = body["action"]
    exact(body, ACTIONS[action] | {"action"})
    if not who or not isinstance(account, str):
        raise Problem(401, "session_changed")
    if "id" in body and not re.fullmatch("[a-f0-9]{32}", body["id"]):
        raise ValueError
    if "revision" in body and (type(body["revision"]) is not int or not 0 < body["revision"] < 2**31):
        raise ValueError
    if action == "models":
        check = rpc("auth_session", {"who": who})
        if not check.get("user") or check["user"]["id"] != account:
            raise Problem(401, "session_changed")
        return {"models": talk.metadata(faculties)["models"], "cloud": True,
                "organism": True, "physical": True, "hosted": False}
    args = {**body, "who": who, "account": account}
    del args["action"]
    if "config" in args:
        args["config"] = playground.settings(args["config"], faculties)
    if action == "turn":
        execute(rpc, dict(id=body["id"], who=who, account=account, revision=body["revision"]),
                body["message"], body["request_id"], faculties, token)
        return rpc("console_get", dict(who=who, account=account, id=body["id"]))
    return rpc("console_" + action, args)


def api_turn(rpc, entity_id, bearer, payload, faculties, token=None):
    exact(payload, {"message", "request_id"})
    result = execute(rpc, {"id": entity_id, "token": digest(bearer)}, payload["message"],
                     payload["request_id"], faculties, token)
    return {"entity_id": entity_id, "request_id": payload["request_id"],
            **{key: result[key] for key in ("reply", "delivery", "voice", "revision")}}
