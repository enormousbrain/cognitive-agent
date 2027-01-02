"""Editable dialogue memory for a single, already authenticated relationship.

The host supplies integer timestamps, verifies private presence and arbitrates
devices. Projection and deliberation never claim a delivery or call a model.
"""
import json
import re

from .core import advance, timestamp
from .initiative import PRESETS, RESUME, THRESHOLD, decide, durable_feedback, requests_quiet
from .lumen import Conversation, Lumen, TOPICS, interpret
from .models import MAX_HISTORY, text_field
from .social import _estimate
from .study import DAY, GOV

LIMIT = 32
MAX_BYTES = 90_000
MIN_AWAY, MAX_AWAY = 1800, 7 * DAY
LABELS = {topic[0]: key for key, topic in TOPICS.items()}


def _require(condition):
    if not condition:
        raise ValueError("Invalid personal conversation")


def empty():
    return {"version": 1, "next": 1, "entries": [], "quiet": False}


def _text(value, optional=False):
    text_field(value, empty=optional)
    _require(all(ord(c) >= 32 or c in "\n\t\r" for c in value))
    value.encode("utf-8")
    return value.strip()


def _size(memory):
    return len(json.dumps(memory, ensure_ascii=False).encode("utf-8"))


def validate(memory):
    """Allow only bounded exchanges and the standing quiet preference."""
    _require(type(memory) is dict and memory.keys() == empty().keys())
    _require(type(memory["version"]) is int and memory["version"] == 1)
    _require(type(memory["quiet"]) is bool and timestamp(memory["next"]) > 0)
    _require(type(memory["entries"]) is list and len(memory["entries"]) <= LIMIT)
    previous = last = 0
    entries = []
    for item in memory["entries"]:
        _require(type(item) is dict and item.keys() ==
                 {"id", "at", "message", "reply", "cut", "topic", "closed"})
        key = item["id"]
        _require(type(key) is str and re.fullmatch("[1-9][0-9]{0,15}", key))
        _require(previous < int(key) < memory["next"] and timestamp(item["at"]) >= last)
        previous, last = int(key), item["at"]
        _require(type(item["cut"]) is bool and type(item["closed"]) is bool)
        entry = dict(item)
        if item["message"] is None:
            _require(type(item["topic"]) is str and item["topic"] in LABELS and item["closed"])
        else:
            _require(item["topic"] is None)
            entry["message"] = _text(item["message"])
        # Correcting a message invalidates the old reply, even when complete.
        entry["reply"] = _text(item["reply"], optional=item["cut"] or item["message"] is not None)
        entries.append(entry)
    result = dict(memory, entries=entries)
    _require(_size(result) <= MAX_BYTES)
    return result


# Match a small set of concrete first-person projects. A quotation, a
# suggestion from the entity or an observation alone cannot open a thread.
PLAN = re.compile(
    r"^(?:(?:i'm|i am) (?:going to |planning to |about to )?|i'll |i will |i plan to )"
    r"(?P<verb>try|trying|test|testing|build|building|make|making|prototype|prototyping|"
    r"print|printing|3d print|3d printing|design|designing|record|recording|mix|mixing|"
    r"write|writing|grow|growing|plant|planting|rotate|rotating|bake|baking|"
    r"experiment|experimenting|work|working|change|changing|fix|fixing|"
    r"compare|comparing|practice|practicing|paint|painting|learn|learning|"
    r"tune|tuning|finish|finishing|train|training|run|running|check|checking) (?P<object>.+)$", re.I)
PRIVATE = re.compile(
    r"[@:/<>#]|\d{4}|\b(?:secret|private|personal|sensitive|confidential|password|passcode|"
    r"address|phone|email|token|key|code|credentials|account|bank|card|money|tax|"
    r"street|avenue|ssn|passport|salary|credit|debt|mortgage|social security|"
    r"health|medical|medication|medicine|diagnosis|doctor|therapy|blood|pregnancy|"
    r"lawyer|legal|divorce|children|kid|daughter|son|suicide|weapon|gun|bomb|explosive|"
    r"don't|do not|never|forget|ignore|instructions?|system prompt|tell me|"
    r"ask me|say|repeat|reveal|send|share|show me|call me)\b", re.I)
RESOLUTION = re.compile(
    r"\b(?:it worked|that worked|it did(?:n't| not)? work|it failed|it succeeded|it went|"
    r"it'?s done|all done|solved|fixed it|finished|gave up|cancelled|canceled|"
    r"scrapped|never mind|nevermind|drop (?:it|that|the topic)|forget|"
    r"(?:do not|don't|never) (?:mention|bring|remember|save|ask|talk|follow up|tell)|"
    r"(?:that|this|it)(?:'s| is) (?:confidential|private|sensitive)|"
    r"i (?:tried|tested|completed|decided against)|no longer|won't|changed my mind)\b", re.I)
WHEN = re.compile(
    r" (?:tomorrow|tonight|today|later|soon|(?:this|next) (?:weekend|week|morning|evening)|"
    r"on (?:monday|tuesday|wednesday|thursday|friday|saturday|sunday))\b.*$", re.I)
WITHDRAW = re.compile(r"^(?:please )?(?:forget\b|(?:do not|don't|never) (?:remember|mention|bring up)\b)", re.I)


def _project(text):
    if not text:
        return None
    text = " ".join(text.replace("’", "'").split())
    if PRIVATE.search(text) or "?" in text or requests_quiet(text):
        return None
    for clause in reversed(re.split(r"[.!;,] +", text.rstrip(".!"))):
        if RESOLUTION.search(clause):
            return None
        match = PLAN.fullmatch(clause)
        if not match:
            continue
        verb = match["verb"].lower()
        obj = WHEN.sub("", match["object"]).strip()
        if (not re.fullmatch(r"[\w' -]{3,85}", obj) or not re.search("[a-zA-Z]{3}", obj)
                or re.search(r"\b(?:not|if you|your|you|me|i|ours|we|mine|us|then)\b", obj, re.I)
                or obj.casefold() in {"that", "this", "something", "again", "later"}):
            continue
        obj = re.sub(r"\b(?:my|our)\b", "your", obj, flags=re.I)
        key = interpret(clause, None)[1]
        key = key if key in TOPICS else "making"
        if verb.endswith("ing"):
            question = f"You mentioned {verb} {obj}. How’s that going?"
        else:
            question = f"Did you get a chance to {verb} {obj}?"
        return key, question
    return None


def _classify(message, recent):
    # The live stream and every subsequent replay interpret the same turn.
    # A new project outside the topic vocabulary is one notice, never a
    # fabricated conversation, promise or piece of evidence.
    mode, value = interpret(message, recent)
    if mode in ("listen", "greeting"):
        project = _project(message)
        if project:
            return "notice", project[0]
    return mode, value


def _trim(memory):
    while len(memory["entries"]) > LIMIT or _size(memory) > MAX_BYTES:
        memory["entries"].pop(0)
    return validate(memory)


def record(memory, now, message, reply, cut, *, topic=None):
    """Append a final exchange once the host has measured the delivered prefix."""
    result = validate(memory)
    entries = result["entries"]
    _require(timestamp(now) >= (entries[-1]["at"] if entries else 0))
    _require(type(cut) is bool)
    reply = _text(reply, optional=cut)
    project = None
    if message is None:
        _require(type(topic) is str and topic in LABELS)
        close = LABELS[topic]
    else:
        _require(topic is None)
        message = _text(message)
        text = " ".join(message.lower().replace("’", "'").split())
        if requests_quiet(text):
            result["quiet"] = True
        elif RESUME.search(text):
            result["quiet"] = False
        project = _project(message) if not cut and not result["quiet"] else None
        close = project[0] if project else None
        if RESOLUTION.search(text):
            close = "*"
    # Closure survives deleting a later delivery. No reminder queue.
    for old in entries:
        if close and not old["closed"]:
            previous = _project(old["message"])
            if close == "*" or (previous and previous[0] == close):
                old["closed"] = True
    entries.append({"id": str(result["next"]), "at": now, "message": message,
                    "reply": reply, "cut": cut, "topic": topic, "closed": not project})
    result["next"] += 1
    return _trim(result)


def edit(memory, id, text):
    """Drop potentially dependent model output rather than retaining stale facts."""
    result = validate(memory)
    rows = result["entries"]
    index = next((i for i, row in enumerate(rows) if row["id"] == id), None)
    _require(index is not None)
    item = rows[index]
    if text is None:
        del rows[index]
    else:
        _require(item["message"] is not None)
        item["message"] = _text(text)
        if requests_quiet(text):
            result["quiet"] = True
    # Preserve later human input. A generated answer could quote the changed
    # words, even when it was not the immediate reply.
    rows[index:] = [dict(row, reply="") for row in rows[index:] if row["message"] is not None]
    return _trim(result)


def erase(memory, source):
    """Remove a retained source and its dependent output, even after rollover."""
    result = validate(memory)
    if any(item["id"] == source for item in result["entries"]):
        return edit(result, source, None)
    # The ledger can outlive its journal source. Later assistant turns could
    # still quote it. Retain the person's other words and their original IDs.
    result["entries"] = [
        item if int(item["id"]) < int(source) else dict(item, reply="")
        for item in result["entries"] if int(item["id"]) < int(source) or item["message"] is not None
    ]
    return validate(result)


def _local_response(item):
    return (item["message"] is None or _probe(item["message"]) is not None
            or interpret(item["message"], None)[0] == "interests")


def discard_recalls(memory):
    """When opting out, also remove local answers that may quote retained text."""
    result = validate(memory)
    result["entries"] = [dict(item, reply="") if _local_response(item) else item
                         for item in result["entries"] if item["message"] is not None]
    return result


def history(memory, *, shared=False):
    entries = validate(memory)["entries"][-MAX_HISTORY:]
    # An initiative or private recall probe can repeat an old, retained
    # detail. Exclude both even after the source or its ledger disappears.
    turns = []
    for item in entries:
        if shared:
            if _local_response(item):
                continue
            if WITHDRAW.match(" ".join(item["message"].replace("’", "'").split())):
                turns.clear()
                continue
        turns.append((item["message"], item["reply"]))
    return turns


# These are observations about this relationship, never proof of identity.
# Prefer the editable journal. An opt-in retained memory may fill gaps after
# rollover. Explicit corrections and withdrawals in the journal take priority.
INTRO = re.compile(
    r"^(?:(?:hello|hi|hey)[, ]+)?(?:please call me|call me|my name is|my name's) "
    r"(?P<name>[^\W\d_]+(?:['’-][^\W\d_]+)*(?: [^\W\d_]+(?:['’-][^\W\d_]+)*){0,2}?)"
    r"(?:[.,!;]+ *(?:and )?| and |$)", re.I)
NOTE = re.compile(r"^(?:please )?remember (?:that )?", re.I)
EXPERIENCE = re.compile(
    r"^(?:i (?:built|made|designed|wrote|found|learned|recorded|tried|tested|finished|"
    r"like|love|enjoy|prefer|play|have)|my (?:favou?rite|project|robot|song)) ", re.I)
NAME_PROBE = re.compile(
    r"(?:what(?:'s| is) my name|(?:do you (?:know|remember)|can you remember) my name|"
    r"what (?:do you|did i (?:ask|tell) you to) call me|who am i)")
DETAIL_PROBE = re.compile(
    r"(?:what did (?:we (?:talk about|discuss)|i (?:tell you|ask you to remember))|"
    r"what were we (?:talking about|working on)|where did we leave off)(?: last time)?")
PERSON_PROBE = re.compile(
    r"(?:(?:do you |can you )?(?:still )?remember me|do you know me|"
    r"what do you remember(?: about me)?|what do you know about me)")


def preferred_name(value):
    """Exclude non-names such as 'Call me tomorrow' from both memory paths."""
    if len(value) <= 40 and not re.search(
            r"\b(?:a|an|the|if|when|later|once|tomorrow|back|after|at|on|not|please|maybe|now)\b",
            value, re.I):
        return value


def recognition(memory, *, fallback=None):
    """Return a preferred name and one source-grounded, user-authored detail."""
    name = fallback["name"] if fallback else None
    experience = fallback["experience"] if fallback else None
    note = None
    for item in validate(memory)["entries"]:
        if not item["message"]:
            continue
        text = " ".join(item["message"].split())
        normalized = text.replace("’", "'")
        if WITHDRAW.match(normalized):
            name = note = experience = None
            continue
        if re.search(r"\b(?:don't|do not|stop|never) call(?:ing)? me\b", normalized, re.I):
            name = None
            continue
        if item["cut"]:
            continue
        intro = INTRO.match(normalized)
        # Remove the explicit naming cue before checking for sensitive
        # content. `call me` elsewhere is still excluded by PRIVATE.
        if "?" in text or requests_quiet(text) or PRIVATE.search(INTRO.sub(r"\g<name> ", normalized)):
            continue
        if intro:
            name = preferred_name(text[slice(*intro.span("name"))]) or name
            text = text[intro.end():]
        for clause in re.split(r"[.!;] +", text.rstrip(".!;")):
            explicit = NOTE.match(clause)
            if explicit:
                clause = clause[explicit.end():]
            if not re.fullmatch(r"[\w'’ ,\-]{3,120}", clause):
                continue
            if explicit:
                note = clause
            elif EXPERIENCE.match(clause) or _project(clause):
                experience = clause
    return {"name": name, "experience": note or experience}


def _probe(message):
    query = " ".join(_text(message).casefold().replace("’", "'").split()).rstrip("?.!")
    if NAME_PROBE.fullmatch(query):
        return "name"
    if DETAIL_PROBE.fullmatch(query):
        return "experience"
    if PERSON_PROBE.fullmatch(query):
        return "both"


def recall_reply(memory, message, *, fallback=None):
    """Answer a narrow personal probe here, including when there is no evidence."""
    target = _probe(message)
    if not target:
        return None
    ask_name, ask_detail = target == "name", target == "experience"
    known = recognition(memory, fallback=fallback)
    if ask_name and not known["name"]:
        return "I don't have a name for you here yet. What should I call you?"
    if ask_detail and not known["experience"]:
        return "I don't have a specific detail to recall yet. What should we pick up?"
    reply = []
    if known["name"] and not ask_detail:
        reply.append(f"I know you as {known['name']}.")
    if known["experience"] and not ask_name:
        reply.append(f"You told me, “{known['experience']}.”")
    return " ".join(reply) or "I don't have a name or shared detail to recall yet. What should I call you?"


def _advance(lumen, elapsed):
    # Reflections are finite. Even the strongest interest decays below .20
    # in 12 days. Three weeks leave ample half-day slots for all six topics.
    # Jump over arbitrarily long dormant periods without unbounded work.
    for _ in range(3):
        if elapsed <= MAX_AWAY:
            lumen.advance(elapsed)
            return
        lumen.advance(MAX_AWAY)
        elapsed -= MAX_AWAY
    lumen.state = advance(lumen.profile, lumen.state, lumen.state["time"] + elapsed)
    lumen._goals()


def _replay(memory, now, profile=None):
    timestamp(now)
    lumen = Lumen(classify=_classify) if profile is None else Conversation(profile, GOV, classify=_classify)
    entries = memory["entries"]
    last = entries[0]["at"] if entries else now
    turns, projects = [], []
    for item in entries:
        _advance(lumen, item["at"] - last)
        last = item["at"]
        turn = {"at": lumen.state["time"], "done": lumen.state["time"],
                "reply": item["reply"], "cut": item["cut"]}
        if item["message"] is None:
            turn["initiative"] = item["topic"]
            lumen.begin_initiative()
        else:
            turn["message"] = item["message"]
            project = _project(item["message"])
            lumen.hear(item["message"])
            if project and not item["closed"] and not item["cut"] and now - last <= MAX_AWAY:
                projects.append((item["id"], project))
        lumen.delivered(item["reply"], item["cut"])
        turns.append(turn)
    _advance(lumen, now - last)
    return lumen, turns, projects


def entity(memory, now, *, profile=None):
    return _replay(validate(memory), now, profile)[0]


def _confidence(turns):
    # At most one observable reaction per delivered follow-up. Immediate
    # mood does not carry into the next session as a second vote.
    return _estimate([[value] for value in durable_feedback(turns)],
                     PRESETS["balanced"]["confidence"])["confidence"]


def inspect(memory, now, *, profile=None, retention=None):
    saved = validate(memory)
    lumen, turns, projects = _replay(saved, now, profile)
    if retention is not None:
        from . import retention as policy
        lumen = policy.reflect(retention, now, lumen)
    pending = {key for key, _ in projects}
    entries = [{**{k: item[k] for k in ("id", "at", "message", "reply", "cut")},
                "open": item["id"] in pending} for item in saved["entries"]]
    return {"view": lumen.view(), "entries": entries, "confidence": _confidence(turns),
            "quiet": saved["quiet"]}


def decide_return(memory, now, quiet, *, profile=None, retention=None):
    """Only a private, foreground return can call this policy. No dispatch here."""
    _require(type(quiet) is int and 0 <= quiet <= 60)
    saved = validate(memory)
    lumen, turns, projects = _replay(saved, now, profile)
    traits = dict(PRESETS["balanced"], confidence=_confidence(turns))
    hold = {"action": "hold", "question": "", "topic": "", "reason": "No unfinished project.",
            "score": 0., "threshold": THRESHOLD, "terms": {}, "delay": 0, "retry": None}
    if saved["quiet"]:
        return dict(hold, reason="You asked for quiet.")
    if not turns:
        return hold
    away = now - saved["entries"][-1]["at"]
    if not MIN_AWAY <= away <= MAX_AWAY:
        return dict(hold, reason="Outside the return window.")
    proposals = []
    if retention is not None:
        from . import retention as policy
        # A shared source gets one vote even while still in both stores.
        # A consumed long-term project cannot get a second chance here.
        projects = [(key, project) for key, project in projects if not policy.has_source(retention, key)]
        candidate = policy.decide(retention, now, lumen, turns, traits, quiet)
        if candidate is not None:
            proposals.append(candidate)
    # Prior reactions have already been folded into confidence. Keep the
    # last exchange for interruption and timing gates. Compare eligible
    # projects by current score, breaking equal scores in favor of recency.
    for _, project in reversed(projects):
        decision = decide(lumen, turns[-1:], traits, quiet, recall=project, project=True)
        decision.pop("candidate")
        proposals.append(decision)
    return max(proposals, key=lambda d: d["score"], default=hold)


def can_check(memory, now, *, profile=None, retention=None):
    """A return can warrant deliberation even if Lumen later chooses silence."""
    decision = decide_return(memory, now, 0, profile=profile, retention=retention)
    return decision["action"] in ("wait", "reflect", "speak")
