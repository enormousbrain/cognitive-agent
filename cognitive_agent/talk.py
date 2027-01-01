"""Stateless, bounded talk sessions. Only the browser retains a turn journal."""
import json
import threading

from .lumen import Lumen
from .lumen_stream import stream_reply
from .models import ChatCompletionsFaculty, ModelError, text_field

MAX_TURNS = 80
MAX_TIME = 7 * 86400
# Only the dependencies of the duplex player may be mounted from another project.
MODULES = frozenset("""
chimera-abi.mjs conversation-mic.mjs conversation-policy.mjs conversation-voice.mjs
dsp.mjs expression.mjs formant-warp.mjs gestures.mjs libritts-examples.mjs listening.mjs
load-chimera.mjs lyrics.mjs performance.mjs phoneme-timing.mjs phonemes.mjs phrase.mjs
physical-worklet.mjs project.mjs prosody.mjs recorded-prosody.mjs register.mjs
roll-edit.mjs score-plan.mjs speech-examples.mjs voice-lab.mjs word-expression.mjs
worklet.mjs
""".split())
PHYSICAL = {"chimera/chimera.wasm": "application/wasm", "chimera/cmudict.txt": "text/plain"}
ASSETS = {**dict.fromkeys(MODULES, "application/javascript"), **PHYSICAL}


def asset(root, name):
    if root is None or name not in ASSETS:
        return None
    root = root.resolve()
    path = (root / name).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        return None
    return path, ASSETS[name]


def metadata(faculties, organism=False, physical=False, hosted=False):
    models = [{"label": "mock", "name": "Offline", "remote": False}]
    for key, faculty in faculties.items():
        if isinstance(faculty, ChatCompletionsFaculty):
            models.append({"label": key, "name": faculty.model, "remote": True})
    return {"view": Lumen().view(), "models": models, "organism": organism,
            "physical": physical, "hosted": hosted, "limit": MAX_TURNS}


def require(ok):
    if not ok:
        raise ValueError("Invalid conversation journal")


def clock(value, previous):
    require(type(value) is int and previous <= value <= MAX_TIME)
    return value


def words(value, *, empty=False):
    text_field(value, empty=empty)
    require(not any(ord(c) < 32 and c not in "\n\t\r" for c in value))
    value.encode("utf-8")
    return value


def replay(data):
    require(isinstance(data, dict) and data.get("op") in ("view", "turn"))
    keys = {"op", "now", "turns"}
    if data["op"] == "turn":
        keys.update(("model", "message", "history"))
        require(type(data.get("history")) is bool)
    require(set(data) == keys)
    turns = data["turns"]
    require(isinstance(turns, list) and len(turns) + (data["op"] == "turn") <= MAX_TURNS)
    entity, last = Lumen(), 0
    for turn in turns:
        require(isinstance(turn, dict) and set(turn) == {"at", "message", "done", "reply", "cut"})
        require(type(turn["cut"]) is bool)
        at = clock(turn["at"], last)
        entity.advance(at - last)
        entity.hear(words(turn["message"]))
        last = clock(turn["done"], at)
        entity.advance(last - at)
        entity.delivered(words(turn["reply"], empty=turn["cut"]), turn["cut"])
    entity.advance(clock(data["now"], last) - last)
    return entity


def prepare(data, faculties):
    """Resolve and validate all inputs before sending streaming headers."""
    entity = replay(data)
    if data["op"] == "view":
        return entity, None
    key = text_field(data["model"], 64)
    faculty = faculties.get(key)
    if key != "mock" and not isinstance(faculty, ChatCompletionsFaculty):
        raise ValueError("Unknown conversation model")
    entity.hear(words(data["message"]))
    return entity, None if key == "mock" else faculty


def records(entity, faculty, data, cancelled, token=None):
    # First frame drives the live observer, before any network wait.
    yield {"view": entity.view()}
    if cancelled.is_set():
        return
    if faculty is None:
        yield {"text": entity.reply()}
    else:
        history = [(t["message"], t["reply"]) for t in data["turns"][-6:]] if data["history"] else []
        try:
            for delta in stream_reply(faculty, entity.context(), history, data["message"], cancelled,
                                      token=token):
                if cancelled.is_set():
                    return
                yield {"text": delta}
        except ModelError as exc:
            yield {"error": str(exc)}
            return
    if not cancelled.is_set():
        yield {"done": True}


def respond(handler, data, faculties, token=None):
    entity, faculty = prepare(data, faculties)
    if data["op"] == "view":
        handler.send_json(200, {"view": entity.view()})
        return
    # HTTP/1.0 connection-close framing locally. The serverless runtime frames its own stream.
    handler.send_response(200)
    handler.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
    handler.send_header("Cache-Control", "no-store, no-transform")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.end_headers()
    handler.close_connection = True
    cancelled = threading.Event()
    try:
        for record in records(entity, faculty, data, cancelled, token):
            handler.wfile.write((json.dumps(record, allow_nan=False) + "\n").encode())
            handler.wfile.flush()
    except (BrokenPipeError, ConnectionResetError, TimeoutError):
        cancelled.set()
