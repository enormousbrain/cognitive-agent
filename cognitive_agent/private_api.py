"""Authenticated conversations. The host owns the clock, journal and dispatch."""
import re
import threading

from . import personal, talk
from .models import ChatCompletionsFaculty, exact, text_field
from .private_store import Fault, Store, configuration


def _unpack(row):
    envelope = row["data"]
    if envelope is None:
        return personal.empty(), None
    exact(envelope, {"version", "memory", "pending"})
    talk.require(type(envelope["version"]) is int and envelope["version"] == 1)
    memory = personal.validate(envelope["memory"])
    pending = envelope["pending"]
    if pending is not None:
        exact(pending, {"at", "device", "topic", "question"})
        talk.require(type(pending["at"]) is int and pending["at"] <= row["now"])
        text_field(pending["topic"], 64)
        text_field(pending["question"])
    return memory, pending


def _state(row, memory):
    now = row["now"]
    return {**personal.inspect(memory, now), "revision": row["revision"],
            "now": now, "expires": row["expires"],
            "canCheck": row["allow"] and personal.can_check(memory, now)}


def _save(store, device, row, memory, pending=None):
    value = {"version": 1, "memory": memory, "pending": pending}
    return store.rpc("save", device, row["revision"], value)


def _turn(handler, data, memory, now, faculties, token):
    message = talk.words(data["message"])
    model = text_field(data["model"], 64)
    faculty = faculties.get(model)
    talk.require(type(data["history"]) is bool)
    talk.require(model == "mock" or isinstance(faculty, ChatCompletionsFaculty))
    lumen = personal.entity(memory, now)
    lumen.hear(message)
    # The request cannot supply a history, another account or an observer cue.
    turns = [{"message": m, "reply": r} for m, r in personal.history(memory)] if data["history"] else []
    request = {"message": message, "history": data["history"], "turns": turns}
    cancelled = threading.Event()
    frames = talk.records(lumen, None if model == "mock" else faculty, request, cancelled, token)
    talk.stream(handler, frames, cancelled)


_AUTH = {"session": set(), "code": {"email"}, "verify": {"email", "code"},
         "verifyLink": {"email", "tokenHash"}, "signout": set()}
_ATTACHED = {"heartbeat": set(), "check": {"quiet"}, "forget": set(),
             "edit": {"id", "text"}, "turn": {"message", "model", "history"},
             "commit": {"message", "reply", "cut"}}


def _handle(handler, data, faculties, token):
    action = data["action"]
    base = {"op", "action"}
    if action in _AUTH:
        exact(data, base | _AUTH[action])
    elif action in ("attach", "leave"):
        exact(data, base | {"account", "device"} | ({"allow"} if action == "attach" else set()))
    else:
        exact(data, base | {"account", "device", "revision"} | _ATTACHED[action])

    config = configuration()
    if not config:
        if action == "session":
            return {"enabled": False, "email": None}
        raise Fault(503, "disabled")
    store = Store(handler, config)
    if action == "session":
        try:
            return {"enabled": True, **store.user()}
        except Fault as exc:
            if exc.status != 401:
                raise
            return {"enabled": True, "email": None, "authOrigin": config[0]}
    if action == "code":
        store.request(data["email"])
        return {"ok": True}
    if action == "verify":
        return store.verify(data["email"], data["code"])
    if action == "verifyLink":
        return store.verify(data["email"], data["tokenHash"], link=True)
    if action == "signout":
        store.sign_out()
        return {"ok": True}

    # A different tab may have signed into a different account since consent.
    # The RPC owner always comes from Auth, never from this consistency check.
    if data["account"] != store.user()["account"]:
        raise Fault(401, "auth")
    device = text_field(data["device"], 36)
    talk.require(re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", device))
    if action == "leave":
        return store.rpc("leave", device)
    if action == "attach":
        talk.require(type(data["allow"]) is bool)
        row = store.rpc("attach_listening" if data["allow"] else "attach", device)
    else:
        revision = data["revision"]
        talk.require(type(revision) is int and 0 <= revision < 2**53 - 1)
        if action == "forget":
            return _state(store.rpc("forget", device, revision), personal.empty())
        row = store.rpc("read", device, revision)
    now = row["now"]
    if action == "heartbeat":
        return {"revision": row["revision"], "now": now, "expires": row["expires"]}

    memory, pending = _unpack(row)
    if pending:
        if action == "attach":
            # A previous device lost its connection after dispatch. Close
            # the opening with no credited speech rather than repeat it.
            memory = personal.record(memory, pending["at"], None, "", True, topic=pending["topic"])
        elif action == "commit" and data["message"] is None and pending["device"] == device:
            reply = talk.words(data["reply"], empty=data["cut"] is True).strip()
            talk.require(pending["question"].startswith(reply) if data["cut"] else reply == pending["question"])
            memory = personal.record(memory, now, None, reply, data["cut"], topic=pending["topic"])
        else:
            raise Fault(409, "stale")
        return _state(_save(store, device, row, memory), memory)

    if action == "attach":
        return _state(row, memory)
    if action == "turn":
        return _turn(handler, data, memory, now, faculties, token)
    if action == "edit":
        memory = personal.edit(memory, data["id"], data["text"])
    elif action == "commit":
        talk.require(data["message"] is not None)
        memory = personal.record(memory, now, data["message"], data["reply"], data["cut"])
    elif action == "check":
        quiet = data["quiet"]
        talk.require(row["allow"] and type(quiet) is int and 6 <= quiet <= 60)
        # Time away cannot count as a conversational pause. Never grant
        # more quiet time than has passed since authenticated attachment.
        decision = personal.decide_return(memory, now, min(quiet, now - row["since"]))
        if decision["action"] == "speak":
            pending = {"at": now, "device": device, "topic": decision["topic"],
                       "question": decision["question"]}
            row = _save(store, device, row, memory, pending)
        return {"decision": decision, "state": _state(row, memory)}
    return _state(_save(store, device, row, memory), memory)


def respond(handler, data, faculties, token):
    try:
        result = _handle(handler, data, faculties, token)
        if result is not None:
            handler.send_json(200, result)
    except Fault as exc:
        handler.send_json(exc.status, {"error": exc.code})
