"""Authenticated conversations. The host owns the clock, journal and dispatch."""
import re
import threading

from . import personal, retention, talk, voice_memory
from .models import ChatCompletionsFaculty, exact, text_field
from .private_store import Fault, Store, configuration
from .registry import Registry, Settings


def _state(row, registry):
    now = row["now"]
    entity = registry.current
    return {**personal.inspect(entity.memory, now, profile=entity.profile, retention=entity.retention),
            "studio": registry.inspect(now), "voice": voice_memory.inspect(entity.voice),
            "retention": retention.inspect(entity.retention, now),
            "revision": row["revision"], "now": now, "expires": row["expires"],
            "canCheck": row["allow"] and personal.can_check(
                entity.memory, now, profile=entity.profile, retention=entity.retention)}


def _save(store, device, row, registry):
    saved = store.rpc("save", device, row["revision"], registry.pack())
    return _state(saved, registry)


def _listening(entity, now, message):
    conversation = personal.entity(entity.memory, now, profile=entity.profile)
    conversation.hear(message)
    return conversation


def _turn(handler, data, entity, now, faculties, token):
    message = talk.words(data["message"])
    model = text_field(data["model"], 64)
    faculty = faculties.get(model)
    talk.require(type(data["history"]) is bool)
    talk.require(model == "mock" or isinstance(faculty, ChatCompletionsFaculty))
    if "entity" in data and model != "mock":
        talk.require(model == entity.settings.model)
    conversation = _listening(entity, now, message)
    if conversation.mode == "interests" and entity.retention is not None:
        # talk.records answers this probe locally, before provider dispatch.
        conversation = retention.reflect(entity.retention, now, conversation)
    # Only this participant's selected journal may contribute history.
    history = personal.history(entity.memory, shared=True) if data["history"] else []
    turns = [{"message": m, "reply": r} for m, r in history]
    request = {"message": message, "history": data["history"], "turns": turns}
    cancelled = threading.Event()
    recall = personal.recall_reply(entity.memory, message, fallback=retention.recognition(entity.retention, now))
    frames = talk.records(conversation, None if model == "mock" else faculty, request, cancelled, token,
                          local_reply=recall)
    talk.stream(handler, frames, cancelled)


_STUDIO = {"create": {"name", "curiosity", "energy", "settings"},
           "retain": {"enabled"}, "erase": {"source"},
           "select": {"target"}, "configure": {"settings"}, "remove": set()}
_AUTH = {"session": set(), "code": {"email"}, "verify": {"email", "code"}, "signout": set()}
_ATTACHED = {**_STUDIO, "heartbeat": set(), "check": {"quiet"}, "forget": set(), "reset_voice": set(),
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
        if "entity" in data or action in _STUDIO:
            fields.add("entity")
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
        row = store.rpc("read", device, revision)
    now = row["now"]
    if action == "heartbeat":
        return {"revision": row["revision"], "now": now, "expires": row["expires"]}

    registry = Registry.restore(row)
    entity = registry.current
    # Reject a queued event for the previous entity, even if a client
    # inadvertently paired it with the new revision. Legacy calls are valid
    # only on the original, unconfigured single-Lumen record.
    if action != "attach" and data.get("entity", registry.active if registry.legacy else None) != registry.active:
        raise Fault(409, "stale")
    # A save closes the permission to initiate. Reconstruct consolidation
    # on demand at server time and persist it with the next real write, so
    # a phone can still hear a follow-up on its first authorized attachment.
    if entity.retention is not None:
        entity.retention = retention.consolidate(entity.retention, now)
    pending = registry.pending
    if pending and action != "forget":
        if action == "attach":
            entity.memory = personal.record(entity.memory, pending["at"], None, "", True, topic=pending["topic"])
        elif action == "commit" and data["message"] is None and pending["device"] == device:
            reply = talk.words(data["reply"], empty=data["cut"] is True).strip()
            talk.require(pending["question"].startswith(reply) if data["cut"] else reply == pending["question"])
            entity.memory = personal.record(entity.memory, now, None, reply, data["cut"], topic=pending["topic"])
        else:
            raise Fault(409, "stale")
        registry.pending = None
        return _save(store, device, row, registry)

    if action == "attach":
        return _state(row, registry)
    if action == "turn":
        return _turn(handler, data, entity, now, faculties, token)
    if action == "create":
        registry.create(data, faculties)
    elif action == "select":
        registry.select(data["target"])
        if registry.current.retention is not None:
            registry.current.retention = retention.consolidate(registry.current.retention, now)
    elif action == "configure":
        # A disconnected provider stays bound during a voice-only edit.
        # A new model must be available on this host.
        unchanged = data["settings"]["model"] == entity.settings.model
        entity.settings = Settings.parse(data["settings"], None if unchanged else faculties)
    elif action == "remove":
        registry.remove()
    elif action == "retain":
        talk.require(type(data["enabled"]) is bool)
        if data["enabled"] and entity.retention is None:
            # Only future completed human turns can become durable.
            entity.retention = retention.empty()
        elif not data["enabled"] and entity.retention is not None:
            entity.retention = None
            entity.memory = personal.discard_recalls(entity.memory)
    elif action == "erase":
        source = data["source"]
        talk.require(type(source) is str and entity.retention is not None
                     and retention.has_source(entity.retention, source))
        entity.retention = retention.retract(entity.retention, source)
        entity.memory = personal.erase(entity.memory, source)
        entity.voice = None
    elif action == "forget":
        if registry.legacy:
            return _state(store.rpc("forget", device, revision), Registry())
        registry.pending = entity.voice = None
        entity.memory = personal.empty()
        if entity.retention is not None:
            entity.retention = retention.empty()
    elif action == "edit":
        entity.memory = personal.edit(entity.memory, data["id"], data["text"])
        if entity.retention is not None:
            entity.retention = retention.retract(entity.retention, data["id"])
        # Aggregate preferences can depend on any of the invalidated replies.
        entity.voice = None
    elif action == "reset_voice":
        entity.voice = None
    elif action == "commit":
        talk.require(data["message"] is not None)
        updated = personal.record(entity.memory, now, data["message"], data["reply"], data["cut"])
        entry = updated["entries"][-1]
        train_voice = "voice" in data and entity.settings.voice == "own" and not entry["cut"] and entry["reply"]
        if train_voice or entity.retention is not None:
            view = _listening(entity, now, data["message"]).view()
        if entity.retention is not None:
            entity.retention = retention.learn(entity.retention, entry, view)
        if train_voice:
            entity.voice = voice_memory.learn(entity.voice, data["voice"], now=now, turn_id=entry["id"], view=view)
        entity.memory = updated
    elif action == "check":
        quiet = data["quiet"]
        talk.require(row["allow"] and type(quiet) is int and 6 <= quiet <= 60)
        # Time away cannot count as a conversational pause.
        quiet = min(quiet, now - row["since"])
        decision = personal.decide_return(entity.memory, now, quiet, profile=entity.profile,
                                          retention=entity.retention)
        if decision["action"] == "speak":
            if entity.retention is not None:
                entity.retention = retention.close(entity.retention, decision["topic"])
            registry.pending = {"at": now, "device": device, "topic": decision["topic"],
                                "question": decision["question"]}
            state = _save(store, device, row, registry)
        else:
            state = _state(row, registry)
        return {"decision": decision, "state": state}
    return _save(store, device, row, registry)


def respond(handler, data, faculties, token):
    try:
        result = _handle(handler, data, faculties, token)
        if result is not None:
            handler.send_json(200, result)
    except Fault as exc:
        handler.send_json(exc.status, {"error": exc.code})
