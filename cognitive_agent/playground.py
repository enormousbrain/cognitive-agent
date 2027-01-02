"""Portable, credential-free entity settings and shared turn execution."""
import re
from threading import Event
import time
from uuid import uuid4

from . import personal, registry, talk
from .core import Profile
from .models import ChatCompletionsFaculty, exact, text_field

FIELDS = {"version", "name", "curiosity", "energy", "model", "explore", "fallback",
          "voice", "rate", "input", "daily_limit", "history"}


class Problem(Exception):
    def __init__(self, status, code):
        super().__init__(code)
        self.status, self.code = status, code


def settings(raw, faculties):
    exact(raw, FIELDS)
    profile = Profile("candidate", registry._name(raw["name"]), raw["curiosity"],
                      raw["energy"], raw["version"])
    if (raw["input"] not in ("text", "browser", "local")
            or raw["voice"] not in ("Text", "System", *registry.VOICES[1:])
            or type(raw["history"]) is not bool or raw["fallback"] not in ("mock", "stop")
            or type(raw["daily_limit"]) is not int or not 1 <= raw["daily_limit"] <= 1000):
        raise ValueError("Invalid profile")
    registry.Settings(rate=raw["rate"])
    for route in ("model", "explore"):
        key = text_field(raw[route], 64)
        if key != "mock" and not isinstance(faculties.get(key), ChatCompletionsFaculty):
            raise ValueError("Unavailable faculty")
    return dict(raw, name=profile.name)


def run(entity_id, config, memory, message, now, faculties, token=None):
    message = talk.words(message).strip()
    profile = Profile(entity_id, config["name"], config["curiosity"], config["energy"])
    agent = personal.entity(memory, now, profile=profile)
    agent.hear(message)
    view = agent.view()
    route = "explore" if agent.mode in ("notice", "challenge", "support") else "model"
    label = config[route]
    faculty = faculties.get(label)
    recall = personal.recall_reply(memory, message)
    local = (recall is not None or agent.mode in ("identity", "interests")
             or talk.requests_quiet(message))
    if local:
        label = "kernel"
    elif label != "mock" and not isinstance(faculty, ChatCompletionsFaculty):
        if config["fallback"] == "stop":
            raise Problem(502, "provider_unavailable")
        label = "fallback"
    payload = dict(message=message, history=config["history"],
                   turns=[dict(message=m, reply=r) for m, r in personal.history(memory, shared=True)])
    start = time.monotonic()
    for attempt in range(2):
        stream = talk.records(agent, faculty if isinstance(faculty, ChatCompletionsFaculty) else None,
                              payload, Event(), token, local_reply=recall)
        frames = list(stream)
        if frames[-1].get("done"):
            reply = "".join(frame.get("text", "") for frame in frames).strip()
            if reply:
                break
        if attempt or config["fallback"] != "mock":
            raise Problem(502, "provider_unavailable")
        faculty, label = None, "fallback"
    receipt = dict(reply=talk.words(reply), delivery=view["delivery"], voice=config["voice"],
                   route=route, source=label, intent=view["intent"],
                   elapsed_ms=round((time.monotonic() - start) * 1000))
    return receipt, personal.record(memory, now, message, reply, False)


def sandbox(data, faculties, token):
    """Protected hosted demo. The tab holds its journal and cannot open host storage."""
    if data.get("action") == "validate":
        exact(data, {"op", "action", "config"})
        return {"config": settings(data["config"], faculties), "id": uuid4().hex}
    exact(data, {"op", "config", "message", "memory", "id"})
    config = settings(data["config"], faculties)
    if not isinstance(data["id"], str) or not re.fullmatch("[a-f0-9]{32}", data["id"]):
        raise ValueError
    saved = personal.validate(data["memory"])
    now = int(time.time())
    if any(entry["at"] > now or entry["message"] is None for entry in saved["entries"]):
        raise ValueError
    receipt, memory = run(data["id"], config, saved, data["message"], now, faculties, token)
    return {"receipt": receipt, "memory": memory}
