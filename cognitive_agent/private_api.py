"""Authenticated conversations. The host owns the clock, journal and dispatch."""
import re
import threading

from . import personal, talk, voice_memory
from .models import ChatCompletionsFaculty, exact, text_field
from .private_store import Fault, Store, configuration


def _unpack(row):
    envelope = row["data"]
    if envelope is None:
        return personal.empty(), None, None
    fields = {"version", "memory", "pending"}
    if "voice" in envelope:
        fields.add("voice")
    exact(envelope, fields)
    talk.require(type(envelope["version"]) is int and envelope["version"] == 1)
    memory = personal.validate(envelope["memory"])
    pending = envelope["pending"]
    if pending is not None:
        exact(pending, {"at", "device", "topic", "question"})
        talk.require(type(pending["at"]) is int and pending["at"] <= row["now"])
        text_field(pending["topic"], 64)
        text_field(pending["question"])
    return memory, pending, voice_memory.validate(envelope.get("voice"))


def _state(row, memory, voice):
    now = row["now"]
    return {**personal.inspect(memory, now), "revision": row["revision"],
            "voice": voice_memory.inspect(voice),
            "now": now, "expires": row["expires"],
            "canCheck": row["allow"] and personal.can_check(memory, now)}


def _save(store, device, row, memory, voice, pending=None):
    value = {"version": 1, "memory": memory, "pending": pending}
    if voice is not None:
        value["voice"] = voice
    saved = store.rpc("save", device, row["revision"], value)
    return _state(saved, memory, voice)


def _listening(memory, now, message):
    lumen = personal.entity(memory, now)
    lumen.hear(message)
    return lumen


def _turn(handler, data, memory, now, faculties, token):
    message = talk.words(data["message"])
    model = text_field(data["model"], 64)
    faculty = faculties.get(model)
    talk.require(type(data["history"]) is bool)
    talk.require(model == "mock" or isinstance(faculty, ChatCompletionsFaculty))
    lumen = _listening(memory, now, message)
    # The request cannot supply a history, another account or an observer cue.
    turns = [{"message": m, "reply": r} for m, r in personal.history(memory)] if data["history"] else []
    request = {"message": message, "history": data["history"], "turns": turns}
    cancelled = threading.Event()
    frames = talk.records(lumen, None if model == "mock" else faculty, request, cancelled, token)
    talk.stream(handler, frames, cancelled)


_AUTH = {"session": set(), "code": {"email"}, "verify": {"email", "code"}, "signout": set()}
_ATTACHED = {"heartbeat": set(), "check": {"quiet"}, "forget": set(), "reset_voice": set(),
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
        fields = base | {"account", "device", "revision"} | _ATTACHED[action]
        if action == "commit" and "voice" in data:
            fields.add("voice")
        exact(data, fields)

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
            return {"enabled": True, "email": None}
    if action == "code":
        store.request(data["email"])
        return {"ok": True}
    if action == "verify":
        return store.verify(data["email"], data["code"])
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
            return _state(store.rpc("forget", device, revision), personal.empty(), None)
        row = store.rpc("read", device, revision)
    now = row["now"]
    if action == "heartbeat":
        return {"revision": row["revision"], "now": now, "expires": row["expires"]}

    memory, pending, voice = _unpack(row)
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
        return _save(store, device, row, memory, voice)

    if action == "attach":
        return _state(row, memory, voice)
    if action == "turn":
        return _turn(handler, data, memory, now, faculties, token)
    if action == "edit":
        memory = personal.edit(memory, data["id"], data["text"])
        # Aggregate preferences can depend on any of the invalidated replies.
        voice = None
    elif action == "reset_voice":
        voice = None
    elif action == "commit":
        talk.require(data["message"] is not None)
        previous = memory
        memory = personal.record(memory, now, data["message"], data["reply"], data["cut"])
        entry = memory["entries"][-1]
        if "voice" in data and not entry["cut"] and entry["reply"]:
            # Reconstruct the pre-delivery state on the server. The receipt
            # supplies an observation, never an affect, turn ID or preference.
            view = _listening(previous, now, data["message"]).view()
            voice = voice_memory.learn(voice, data["voice"], now=now, turn_id=entry["id"], view=view)
    elif action == "check":
        quiet = data["quiet"]
        talk.require(row["allow"] and type(quiet) is int and 6 <= quiet <= 60)
        # Time away cannot count as a conversational pause. Never grant
        # more quiet time than has passed since authenticated attachment.
        decision = personal.decide_return(memory, now, min(quiet, now - row["since"]))
        if decision["action"] == "speak":
            pending = {"at": now, "device": device, "topic": decision["topic"],
                       "question": decision["question"]}
            state = _save(store, device, row, memory, voice, pending)
        else:
            state = _state(row, memory, voice)
        return {"decision": decision, "state": state}
    return _save(store, device, row, memory, voice)


def respond(handler, data, faculties, token):
    try:
        result = _handle(handler, data, faculties, token)
        if result is not None:
            handler.send_json(200, result)
    except Fault as exc:
        handler.send_json(exc.status, {"error": exc.code})
