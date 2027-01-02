"""Opt-in private memory for one authenticated relationship.

Only the host commits observations. A dry run explains the same selection to
Studio. Aging and recall are projections, never additional evidence.
"""
from copy import deepcopy
import json
import re

from . import initiative, personal
from .core import belief_metrics, clamp, timestamp, unit
from .lumen import TOPICS, interpret
from .models import exact, text_field
from .study import DAY, interest_at

LIMIT = 6
MAX_BYTES = 5300
THRESHOLD = .43
HALF_LIFE = 21 * DAY
KINDS = ("episode", "preference", "note", "name")
TERMS = {"experience", "curiosity", "emotion", "surprise", "interest", "goal",
         "affinity", "relationship", "request", "opportunity"}
PREFERENCE = re.compile(r"^(?:i (?:love|like|enjoy|prefer)|my favou?rite)\b", re.I)
DETAIL = re.compile(r"[\w'’ ,\-]{3,120}")
NEGATIVE = re.compile(r"\b(?:do not|don't|never|stop|no longer) (?:remember|save|keep|store|call|mention)", re.I)
LAST = {
    "skip": "No lasting detail selected.",
    "private": "Privacy or an interruption prevented retention.",
    "weak": "Too little relevance to keep.",
    "full": "Stronger memories filled the available space.",
    "kept": "Selected a detail for this relationship.",
    "repeat": "Already retained. Repetition adds no independent evidence.",
}


def empty():
    return {"version": 1, "items": [], "last": None}


def _check(ok):
    if not ok:
        raise ValueError("Invalid private memory")


def _source(value):
    _check(isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,15}", value))


def _size(book):
    return len(json.dumps(book, ensure_ascii=False, allow_nan=False).encode())


def _safe(text):
    # Permit an introduction only at the start. Reject the whole message
    # on a privacy cue rather than trying to redact an ambiguous clause.
    clean = personal.INTRO.sub(r"\g<name> ", text.replace("’", "'"))
    return not ("?" in text or personal.PRIVATE.search(clean) or NEGATIVE.search(clean)
                or initiative.requests_quiet(clean))


def _topic(text):
    key = interpret(text, None)[1]
    project = personal._project(text)
    if project:
        key = project[0]
    return TOPICS[key][0] if key in TOPICS else ""


def validate(book, now):
    timestamp(now)
    exact(book, {"version", "items", "last"})
    _check(type(book["version"]) is int and book["version"] == 1)
    items = book["items"]
    _check(type(items) is list and len(items) <= LIMIT)
    previous = 0
    seen = set()
    for item in items:
        exact(item, {"source", "at", "kind", "text", "topic", "open", "terms", "muted"})
        _source(item["source"])
        _check(previous <= timestamp(item["at"]) <= now)
        previous = item["at"]
        kind, text = item["kind"], text_field(item["text"], 120)
        _check(kind in KINDS and (item["source"], kind) not in seen)
        seen.add((item["source"], kind))
        _check(_safe(text))
        if kind == "name":
            _check(re.fullmatch(r"[^\W\d_]+(?:[ '’-][^\W\d_]+)*", text) and len(text) <= 40)
        else:
            _check(DETAIL.fullmatch(text))
        _check(item["topic"] == (_topic(text) if kind != "name" else ""))
        terms = item["terms"]
        _check(type(terms) is dict and terms and terms.keys() <= TERMS)
        for value in terms.values():
            unit(value)
        _check(type(item["open"]) is bool and type(item["muted"]) is bool)
        if item["open"]:
            _check(not item["muted"] and kind == "episode" and personal._project(text))
    last = book["last"]
    if last is not None:
        exact(last, {"source", "status"})
        _source(last["source"])
        _check(last["status"] in LAST)
    _check(_size(book) <= MAX_BYTES)
    return deepcopy(book)


def has_source(book, source):
    return bool(book and any(item["source"] == source for item in book["items"]))


def retract(book, source):
    """A source can introduce a name and an experience in one utterance."""
    result = deepcopy(book)
    result["items"] = [item for item in result["items"] if item["source"] != source]
    if result["last"] and result["last"]["source"] == source:
        result["last"] = None
    # Themes and retrieval priorities are reconstructed from surviving sources.
    return result


def close(book, topic):
    result = deepcopy(book)
    for item in result["items"]:
        if item["topic"] == topic:
            item["open"] = False
    return result


def _importance(item):
    return round(clamp(sum(item["terms"].values())), 4)


def _strength(item, now):
    age = max(0, now - item["at"])
    importance = _importance(item)
    return (importance if item["kind"] != "episode"
            else round(importance * 2 ** (-age / HALF_LIFE), 4))


def consolidate(book, now):
    """Elapsed-time consolidation on access, without a job or a model call."""
    result = deepcopy(book)
    result["items"] = [item for item in result["items"] if _strength(item, now) >= .12]
    for item in result["items"]:
        if now - item["at"] > personal.MAX_AWAY:
            item["open"] = False
    if (result["last"] and result["last"]["status"] == "kept"
            and not has_source(result, result["last"]["source"])):
        result["last"] = None
    return result


def _themes(book, now):
    # Daily maxima prevent a burst of turns from looking like weeks of interest.
    groups = {}
    for item in book["items"]:
        if item["muted"] or not item["topic"] or item["kind"] not in ("episode", "preference"):
            continue
        days = groups.setdefault(item["topic"], {})
        day = item["at"] // DAY
        days[day] = max(days.get(day, 0.), _strength(item, now))
    return {topic: {"topic": topic, "days": len(days),
                    "weight": round(clamp(sum(days.values()) / 2), 4)}
            for topic, days in groups.items() if len(days) >= 2}


def _confidence(item):
    # One human report is one source, regardless of the number of rehearsals.
    # Confidence concerns the report, not the importance of the event.
    quality = .35 if item["kind"] in ("note", "episode") else 1.
    group = {"support": quality, "oppose": 0.}
    return round(belief_metrics({"groups": {"speaker": group}})["probability"], 4)


def _reason(item):
    if item["muted"]:
        return "Held back after a privacy request. Use Forget to erase the source."
    if item["kind"] == "name":
        return "You introduced yourself. This is a name for you in this relationship."
    if item["kind"] == "note":
        return "You explicitly asked me to remember this."
    if item["kind"] == "preference":
        return "You described a personal preference."
    terms = item["terms"]
    if terms.get("affinity", 0) >= .1:
        return f"{item['topic']} connects to experiences across several days."
    if terms.get("opportunity"):
        return "An unfinished project could be worth following up."
    if terms.get("surprise", 0) >= .08:
        return "This challenged an expectation."
    if terms.get("goal"):
        return "This connects to a current goal."
    return "This experience caught my attention."


def inspect(book, now):
    if book is None:
        return {"enabled": False, "memories": [], "themes": [], "last": None}
    book = consolidate(book, now)
    memories = [dict(item, importance=_importance(item), strength=_strength(item, now),
                     confidence=_confidence(item), reason=_reason(item))
                for item in reversed(book["items"])]
    last = book["last"]
    if last:
        last = dict(source=last["source"], kept=last["status"] == "kept", reason=LAST[last["status"]])
    return {"enabled": True, "memories": memories, "last": last,
            "themes": sorted(_themes(book, now).values(), key=lambda row: -row["weight"])}


def recognition(book, now):
    items = [item for item in inspect(book, now)["memories"] if not item["muted"]]
    name = next((item["text"] for item in items if item["kind"] == "name"), None)
    # Prefer an explicit note, then a concrete unresolved experience.
    details = (item for item in items if item["kind"] != "name")
    best = max(details, key=lambda x: (x["kind"] == "note", x["open"], x["strength"]), default=None)
    return {"name": name, "experience": best["text"] if best else None}


def _candidates(text):
    """Bounded English cues only. Never promote an assistant utterance."""
    intro = personal.INTRO.match(text)
    if intro:
        name = personal.preferred_name(intro.group("name"))
        if name and _safe(name):
            yield "name", name
        text = text[intro.end():]
    for clause in re.split(r"[.!;] +", text.rstrip(".!;"))[:6]:
        note = personal.NOTE.match(clause)
        if note:
            clause = clause[note.end():]
        if not DETAIL.fullmatch(clause) or not _safe(clause):
            continue
        if note:
            yield "note", clause
        elif PREFERENCE.match(clause):
            yield "preference", clause
        elif personal._project(clause) or personal.EXPERIENCE.match(clause):
            yield "episode", clause


def _score(kind, text, source, now, view, themes):
    topic = _topic(text) if kind != "name" else ""
    project = kind == "episode" and bool(personal._project(text))
    signals = view["signals"]
    interest = next((x for x in view["interests"] if x["label"] == topic), {})
    focus = personal.LABELS.get(topic)
    goal = any(g["eligible"] and g["id"] == "explore-" + str(focus) for g in view["goals"])
    terms = {
        "experience": .28 if topic else .15,
        "curiosity": .16 * signals["curiosity"],
        "interest": .10 * interest.get("interest", 0),
        "emotion": .10 * max(signals[k] for k in ("caution", "excitement", "satisfaction", "interest")),
        "surprise": .12 * max(signals["surprise"], interest.get("conflict", 0)),
        "goal": .06 if goal else 0,
        "opportunity": .18 if project else 0,
        "affinity": .32 * themes.get(topic, {}).get("weight", 0),
        "relationship": .25 if kind == "preference" else 0,
    }
    if kind == "note":
        terms = {"request": .95}
    if kind == "name":
        terms = {"relationship": 1.}
    return dict(source=source, at=now, kind=kind, text=text, topic=topic, open=project, muted=False,
                terms={k: round(v, 4) for k, v in terms.items() if v})


def _insert(book, item, now):
    items = book["items"]
    if item["kind"] == "name":
        items[:] = [old for old in items if old["kind"] != "name"]
    items.append(item)
    # Preserve an introduction when ordinary episodic space fills up.
    while len(items) > LIMIT or _size(book) > MAX_BYTES - 80:
        weakest = min(items, key=lambda m: (not m["muted"], m["kind"] == "name",
                                            _strength(m, now), m["at"]))
        items.remove(weakest)
    return item in items


def consider(book, entry, view):
    """Return a new bounded book and transient, non-persisted decision breakdown."""
    now, source = entry["at"], entry["id"]
    result = consolidate(book, now)
    if entry["message"] is None:
        return result, []
    if result["last"] and int(source) <= int(result["last"]["source"]):
        return result, []
    text = " ".join(entry["message"].replace("’", "'").split())
    if personal.RESOLUTION.search(text) or initiative.requests_quiet(text) or NEGATIVE.search(text):
        for item in result["items"]:
            item["open"] = False
    if personal.WITHDRAW.match(text):
        # Do not guess which source to erase. Suppress old recall and
        # thematic influence even when the privacy request itself rolls off.
        for item in result["items"]:
            item.update(muted=True, open=False)
    if re.search(r"\b(?:don't|do not|stop|never) call(?:ing)? me\b", text, re.I):
        result["items"] = [item for item in result["items"] if item["kind"] != "name"]

    status = "skip"
    if entry["cut"] or not _safe(text):
        return dict(result, last=dict(source=source, status="private")), []
    themes = _themes(result, now)
    candidates = [_score(kind, clause, source, now, view, themes)
                  for kind, clause in _candidates(text)]
    for item in candidates:
        if item["open"]:
            if entry["closed"] or personal.RESOLUTION.search(text):
                item["open"] = False
            for old in result["items"]:
                if old["topic"] == item["topic"] and old["text"].casefold() != item["text"].casefold():
                    old["open"] = False
    choices = []
    # One experience per turn, plus the speaker's introduction when present.
    # Evaluate all clauses against the same pre-turn evidence.
    chosen = False
    for item in sorted(candidates, key=_importance, reverse=True):
        kept = False
        if item["kind"] != "name" and chosen:
            why = "Another detail mattered more in this exchange."
        elif _importance(item) < THRESHOLD:
            status, why = "weak", LAST["weak"]
        elif any(old["text"].casefold() == item["text"].casefold()
                 and old["kind"] == item["kind"] for old in result["items"]):
            status, why = "repeat", LAST["repeat"]
        elif _insert(result, item, now):
            kept, why = True, _reason(item)
            chosen = chosen or item["kind"] != "name"
        else:
            status, why = "full", LAST["full"]
        choices.append(dict(item, importance=_importance(item), kept=kept, reason=why))
    if any(choice["kept"] for choice in choices):
        status = "kept"
    result["last"] = dict(source=source, status=status)
    return result, choices


def learn(book, entry, view):
    return consider(book, entry, view)[0]


def reflect(book, now, lumen):
    """Reconstruct private goals without adding stimuli, belief or new evidence.

    The five-day interest clock runs faster than episodic forgetting. A
    recurring subject can inspire investigation without permission to ask.
    The returned projection is for inspection and local decisions only.
    """
    state = inspect(book, now)
    interests = {t["topic"]: .5 * t["weight"] for t in state["themes"]}
    for item in state["memories"]:
        if item["open"]:
            value = interest_at({"interest": item["importance"], "as_of": item["at"]}, now)
            interests[item["topic"]] = max(value, interests.get(item["topic"], 0.))
    if not interests:
        return lumen
    projected = deepcopy(lumen)
    topics = projected.state["study"]["topics"]
    at = projected.state["time"]
    for label, value in interests.items():
        key = personal.LABELS[label]
        if key in topics and topics[key]["status"] in ("settled", "review"):
            continue
        if key in topics:
            value = max(value, interest_at(topics[key], at))
        if value >= .20:
            topics[key] = {"interest": value, "as_of": at, "status": "open"}
    projected._goals()
    return projected


def decide(book, now, lumen, turns, traits, quiet):
    """Reconsider only eligible human projects under the existing initiative rules."""
    if not book or not turns or "message" not in turns[-1]:
        return None
    proposals = []
    projected = reflect(book, now, lumen)
    for item in inspect(book, now)["memories"]:
        if not item["open"]:
            continue
        project = personal._project(item["text"])
        if not project:
            continue
        decision = initiative.decide(projected, turns[-1:], traits, quiet, recall=project, project=True)
        decision.pop("candidate")
        if decision["action"] == "speak":
            decision["reason"] = "A retained project still matters after time away."
        proposals.append(decision)
    return max(proposals, key=lambda d: d["score"], default=None)
