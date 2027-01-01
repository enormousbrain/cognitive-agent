"""Replayable single-episode handoff between two simulated devices.

A lab operator controls the synthetic credentials. The receiving device gets
only a scoped view. This is not an authentication service.
"""
from copy import deepcopy
from math import isfinite

from .initiative import PRESETS
from .recall import STORIES, consider
from .social import PEOPLE

MAX_EVENTS = 24
DAYS = 7


def _require(condition):
    if not condition:
        raise ValueError("Invalid continuity experiment or stale handoff")


def _integer(value, start, end):
    return type(value) is int and start <= value <= end


def _access(state, owner):
    if state["verification"] != "verified":
        return "unverified"
    if state["person"] != owner:
        return "other"
    if state["privacy"] != "private":
        return "shared"
    return "ready"


def _apply(state, event, revision, journal):
    _require(isinstance(event, list) and event)
    kind, *args = event
    phase = state["phase"]
    # Every change of attendee or audience invalidates the previous timer.
    if kind == "arrive":
        _require(phase in ("opening", "unverified", "other", "shared", "ready",
                           "waiting", "reflect", "deferred") and len(args) == 5)
        day, person, verification, privacy, style = args
        earliest = state["day"] + int(phase in ("deferred", "reflect"))
        _require(_integer(day, max(1, earliest), DAYS))
        _require(verification in ("verified", "familiar", "mismatch"))
        _require(person in PEOPLE if verification == "verified" else person == "unknown")
        _require(privacy in ("private", "shared") and style in ("warm", "concise"))
        state.update(day=day, person=person, verification=verification, privacy=privacy,
                     style=style, delivery=None, answer=None)
    elif kind == "verify":
        _require(phase in ("unverified", "other") and len(args) == 1 and args[0] in PEOPLE)
        state.update(person=args[0], verification="verified")
    elif kind == "private":
        _require(phase == "shared" and not args)
        state["privacy"] = "private"
    elif kind in ("quiet", "revoke"):
        _require(not args and phase not in ("closed", "resolved", "revoked"))
        _require(kind == "revoke" or phase in ("ready", "waiting", "asked"))
        state.update(phase="revoked" if kind == "revoke" else "quiet", lease=None,
                     delivery=None, assessment=None, answer=None)
        return
    elif kind == "check":
        _require(phase in ("ready", "waiting") and len(args) == 2)
        lease, quiet = args
        _require(type(lease) is int and lease == state["lease"])
        _require(_integer(quiet, max(6, state["elapsed"] + 1), 60))
        _require(_access(state, journal["person"]) == "ready")
        # No synthetic greeting or new human turn. Only the pause advances.
        assessment = consider(journal["story"], state["day"], journal["profile"],
                              journal["adjustment"], quiet, state["style"])
        decision = assessment["decision"]
        action = decision["action"]
        state.update(assessment=assessment, elapsed=quiet)
        if action == "speak":
            state.update(phase="asked", delivery=decision["question"], lease=None)
        elif action == "wait" and decision["retry"] and quiet + decision["retry"] <= 60:
            state["phase"] = "waiting"
        else:
            state.update(phase="reflect", lease=None)
        return
    elif kind == "answer":
        _require(phase == "asked" and len(args) == 1 and args[0] in ("worked", "later", "close"))
        state.update(phase={"worked": "resolved", "later": "deferred", "close": "closed"}[args[0]],
                     answer=args[0])
        return
    else:
        raise ValueError("Unknown continuity event")

    phase = _access(state, journal["person"])
    state.update(phase=phase, assessment=None, elapsed=0, lease=revision if phase == "ready" else None)


def _replay(journal):
    _require(isinstance(journal, dict) and set(journal) ==
             {"version", "person", "story", "profile", "adjustment", "events"})
    _require(_integer(journal["version"], 1, 1) and journal["person"] in PEOPLE)
    _require(isinstance(journal["story"], str) and journal["story"] in STORIES)
    _require(isinstance(journal["profile"], str) and journal["profile"] in PRESETS)
    offset = journal["adjustment"]
    _require(type(offset) in (int, float) and -.25 <= offset <= .25 and isfinite(offset))
    _require(isinstance(journal["events"], list) and len(journal["events"]) <= MAX_EVENTS)
    state = dict(phase="opening", day=0, lease=None, elapsed=0, assessment=None,
                 verification=None, privacy=None, person=None, delivery=None, answer=None)
    for revision, event in enumerate(journal["events"], 1):
        _apply(state, event, revision, journal)
    return state


def validate_journal(journal):
    _replay(journal)
    return deepcopy(journal)


def _compare_days(journal, style, pause):
    """Independent first returns. No new journal events or dispatchable text."""
    results = []
    for day in range(1, DAYS + 1):
        report = consider(journal["story"], day, journal["profile"], journal["adjustment"], pause, style)
        decision = report["decision"]
        results.append({"day": day, "ask": decision["action"] == "speak", "score": decision["score"]})
    return results


def scene(journal):
    """Return text only in authorized panels and never return a private candidate."""
    state = _replay(journal)
    phase = state["phase"]
    visible = phase not in ("unverified", "other", "shared", "revoked", "quiet")
    laptop = None
    phone = {"person": state["person"] if state["verification"] == "verified" else None,
             "verification": state["verification"], "privacy": state["privacy"],
             "question": None, "messages": [], "choices": {}}
    inspection = None
    if visible:
        story = STORIES[journal["story"]]
        laptop = {"person": journal["person"], "title": story["title"],
                  "messages": deepcopy(story["opening"])}
        if state["assessment"]:
            report = state["assessment"]
            decision = report["decision"]
            inspection = {key: report[key] for key in
                          ("interest", "gap", "curiosity", "confidence", "goal", "entity_id", "name")}
            inspection.update({key: decision[key] for key in
                               ("score", "threshold", "reason", "delay", "terms", "retry", "action")})
            if phase in ("asked", "reflect"):
                inspection["alternatives"] = _compare_days(journal, state["style"], decision["delay"])
        if state["delivery"]:
            phone["question"] = state["delivery"]
            if state["answer"]:
                answer = story["answers"][state["answer"]]
                phone["messages"] = [{"speaker": "person", "text": answer["message"]},
                                     {"speaker": "lumen", "text": answer["reply"]}]
            else:
                phone["choices"] = {key: a["message"] for key, a in story["answers"].items()}
    return {"phase": phase, "day": state["day"], "elapsed": state["elapsed"],
            "lease": state["lease"], "phone": phone, "laptop": laptop, "inspection": inspection}


def handle(data):
    """Validate every transition from the journal. No model, storage or playback here."""
    _require(isinstance(data, dict) and set(data) == {"op", "journal", "event"}
             and data["op"] == "continuity")
    journal = data["journal"]
    if data["event"] is not None:
        _require(isinstance(journal, dict) and isinstance(journal.get("events"), list))
        journal = {**journal, "events": [*journal["events"], data["event"]]}
    return scene(journal)
