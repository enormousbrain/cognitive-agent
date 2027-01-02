"""Stateless, bounded talk sessions. Only the browser retains a turn journal."""
import json
import threading

from . import continuity, social_api
from .lumen import Lumen
from .initiative import PRESETS, decide, requests_quiet, validate_traits
from .lumen_stream import propose_question, stream_reply
from .reactions import compare_reactions
from .models import ChatCompletionsFaculty, ModelError, text_field

MAX_TURNS = 80
MAX_TIME = 7 * 86400
# Required by the duplex player when mounting a separate Organism checkout.
MODULES = frozenset("""
chimera-abi.mjs conversation-mic.mjs conversation-policy.mjs conversation-voice.mjs
dsp.mjs expression.mjs formant-warp.mjs gestures.mjs libritts-examples.mjs listening.mjs
load-chimera.mjs lyrics.mjs performance.mjs phoneme-timing.mjs phonemes.mjs phrase.mjs
physical-worklet.mjs project.mjs prosody.mjs recorded-prosody.mjs register.mjs
roll-edit.mjs score-plan.mjs speech-examples.mjs voice-lab.mjs word-expression.mjs
worklet.mjs
""".split())
# Studio rehearsal and private speech analysis use these. Older voice-only checkouts still work.
REHEARSAL_MODULES = frozenset({"melody.mjs", "performance-score.mjs"})
PHYSICAL = {"chimera/chimera.wasm": "application/wasm", "chimera/cmudict.txt": "text/plain"}
ASSETS = {**dict.fromkeys(MODULES | REHEARSAL_MODULES, "application/javascript"), **PHYSICAL}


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
            "physical": physical, "hosted": hosted, "limit": MAX_TURNS, "profiles": PRESETS}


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


def pause(quiet, elapsed):
    require(type(quiet) is int and 0 <= quiet <= min(elapsed, 60))
    return quiet


def restore(turns, *, reserve=False):
    require(isinstance(turns, list) and len(turns) + reserve <= MAX_TURNS)
    entity, last = Lumen(), 0
    for index, turn in enumerate(turns):
        require(isinstance(turn, dict))
        keys = {"at", "done", "reply", "cut"}
        automatic = "initiative" in turn
        keys.update(("initiative", "traits", "quiet") if automatic else ("message",))
        if "cancelled" in turn:
            require(automatic and turn["cancelled"] is True and turn["cut"] is True)
            keys.add("cancelled")
        require(set(turn) == keys and type(turn["cut"]) is bool)
        at = clock(turn["at"], last)
        entity.advance(at - last)
        if automatic:
            # Recompute authority at the original time, regardless of today's
            # settings. Replay never dispatches a question or calls a model.
            decision = decide(entity, turns[:index], validate_traits(turn["traits"]),
                              pause(turn["quiet"], at - last))
            require(decision["action"] == "speak" and decision["topic"] == turn["initiative"])
            entity.begin_initiative()
        else:
            entity.hear(words(turn["message"]))
        last = clock(turn["done"], at)
        entity.advance(last - at)
        entity.delivered(words(turn["reply"], empty=turn["cut"]), turn["cut"])
    return entity, last


def replay(data):
    require(isinstance(data, dict) and data.get("op") in ("view", "turn", "initiative"))
    keys = {"op", "now", "turns"}
    if data["op"] != "view":
        keys.update(("model", "history"))
        require(type(data.get("history")) is bool)
    if data["op"] == "turn":
        keys.add("message")
    if data["op"] == "initiative":
        keys.update(("traits", "quiet", "enabled", "generate"))
        require(data.get("enabled") is True and type(data.get("generate")) is bool)
    require(set(data) == keys)
    entity, last = restore(data["turns"], reserve=data["op"] != "view")
    entity.advance(clock(data["now"], last) - last)
    return entity


def compare(data):
    """Run isolated counterfactuals at a fixed time after the same exchange."""
    require(set(data) == {"op", "turns", "profiles", "quiet", "sample"})
    profiles = data["profiles"]
    require(isinstance(profiles, dict) and profiles.keys() == PRESETS.keys())
    require(type(data["sample"]) is bool)
    quiet = pause(data["quiet"], 60)
    turns = data["turns"]
    if data["sample"]:
        require(turns == [])
        message = "I built a little robot that’s learning to walk."
        robot = Lumen()
        robot.hear(message)
        turns = [{"at": 0, "message": message, "done": 2, "reply": robot.reply(), "cut": False}]
    entity, last = restore(turns)
    clock(last + quiet, last)
    entity.advance(quiet)
    return {"at": last + quiet, "decisions": {
        name: decide(entity, turns, validate_traits(profiles[name]), quiet) for name in PRESETS
    }}


def dialogue(data):
    return [(t.get("message"), t["reply"]) for t in data["turns"][-6:]] if data["history"] else []


def initiative(entity, faculty, data, token=None):
    turns = data["turns"]
    quiet = pause(data["quiet"], data["now"] - (turns[-1]["done"] if turns else 0))
    traits = validate_traits(data["traits"])
    decision = decide(entity, turns, traits, quiet)
    result = {"decision": decision, "view": entity.view(), "source": None}
    if decision["action"] != "speak":
        return result
    result["source"] = "Offline"
    if data["generate"] and faculty is not None:
        # Only an already approved topic can be sent. Never send scores,
        # traits, private reflections or hidden candidate questions.
        try:
            question = propose_question(faculty, decision["topic"], dialogue(data),
                                        threading.Event(), token=token)
            if any(question.casefold() in t["reply"].casefold() for t in turns):
                raise ModelError("Repeated question")
            result["source"] = "Model"
            decision["question"] = question
        except ModelError as error:
            result["source"] = "Offline fallback"
            # Give the observer a useful diagnostic without exposing upstream
            # output, provider details, rejected content or credentials.
            result["fallback"] = {
                "Expected a single short question": "Question format rejected",
                "Question outside conversation scope": "Question outside scope",
                "Provider reply too long": "Question too long",
                "Repeated question": "Already asked",
                "Question already heard": "Already asked",
                "Invalid provider speech response": "Invalid or incomplete response",
                "Provider returned no spoken reply": "Empty response",
            }.get(str(error), "Model unavailable")
    return result


def prepare(data, faculties):
    """Resolve and validate all inputs before sending streaming headers."""
    entity = replay(data)
    if data["op"] == "view":
        return entity, None
    key = text_field(data["model"], 64)
    faculty = faculties.get(key)
    if key != "mock" and not isinstance(faculty, ChatCompletionsFaculty):
        raise ValueError("Unknown conversation model")
    if data["op"] == "turn":
        entity.hear(words(data["message"]))
    return entity, None if key == "mock" else faculty


def records(entity, faculty, data, cancelled, token=None, *, local_reply=None):
    # First frame drives the live observer, before any network wait.
    yield {"view": entity.view()}
    if cancelled.is_set():
        return
    if requests_quiet(data["message"]):
        # A generic reply might immediately ask another question. Acknowledge
        # this boundary locally, even when an external model is selected.
        yield {"text": "Understood. I’ll wait for you to continue."}
    elif entity.mode in ("identity", "interests"):
        # Identity and current interests are kernel facts. Keep these probes
        # local even when the speaker selected a remote language faculty.
        yield {"text": entity.reply()}
    elif local_reply is not None:
        yield {"text": words(local_reply)}
    elif faculty is None:
        yield {"text": entity.reply()}
    else:
        history = dialogue(data)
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
    if isinstance(data, dict) and data.get("op") == "continuity":
        handler.send_json(200, continuity.handle(data))
        return
    if isinstance(data, dict) and data.get("op") == "social":
        handler.send_json(200, social_api.handle(data, restore))
        return
    if isinstance(data, dict) and data.get("op") == "reactions":
        require(set(data) == {"op", "traits", "quiet"})
        handler.send_json(200, compare_reactions(data["traits"], data["quiet"]))
        return
    if isinstance(data, dict) and data.get("op") == "compare":
        handler.send_json(200, compare(data))
        return
    entity, faculty = prepare(data, faculties)
    if data["op"] == "initiative":
        handler.send_json(200, initiative(entity, faculty, data, token))
        return
    if data["op"] == "view":
        handler.send_json(200, {"view": entity.view()})
        return
    cancelled = threading.Event()
    stream(handler, records(entity, faculty, data, cancelled, token), cancelled)


def stream(handler, frames, cancelled):
    """Write accepted speech and observer frames after all access checks."""
    # HTTP/1.0 connection-close framing locally. The serverless runtime frames its own stream.
    handler.send_response(200)
    handler.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
    handler.send_header("Cache-Control", "no-store, no-transform")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.end_headers()
    handler.close_connection = True
    try:
        for record in frames:
            handler.wfile.write((json.dumps(record, allow_nan=False) + "\n").encode())
            handler.wfile.flush()
    except (BrokenPipeError, ConnectionResetError, TimeoutError):
        cancelled.set()
