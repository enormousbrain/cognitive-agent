"""Pure, local initiative policy. Reading a pause never dispatches or learns twice."""
import re

from .core import clamp, unit
from .lumen import TOPICS

PRESETS = {
    "bold": {"curiosity": .95, "caution": .15, "confidence": .90},
    "balanced": {"curiosity": .60, "caution": .45, "confidence": .55},
    "reserved": {"curiosity": .45, "caution": .85, "confidence": .20},
}
THRESHOLD = .56
COOLDOWN = 60

# Public wording is independent of both the private study and the reply faculty.
# Each topic has an alternative in case the faculty already asked the question.
QUESTIONS = {
    "Robotics": ("Does the robot change its next step after a wobble?",
                 "How does the robot tell whether one attempt went better than the last?"),
    "Music": ("Which part of the rhythm would you tap back first?",
              "What happens if you leave out a beat?"),
    "Nature": ("Would you expect the same change in a shadier spot?",
               "What would you look for tomorrow to tell if it's still changing?"),
    "Astronomy": ("Would it be in the same spot at this time tomorrow?",
                  "What could you use as a reference point in the sky?"),
    "Making": ("Which part of the design would you test separately?",
               "What would you change in a second prototype?"),
    "New ideas": ("How could we tell whether that was a coincidence?",
                  "What would you expect to notice if it happened again?"),
    "Follow-up": ("Is now a good time for the update you mentioned?",
                  "Would you like to share how it went?"),
}


def validate_traits(raw):
    if not isinstance(raw, dict) or raw.keys() != PRESETS["balanced"].keys():
        raise ValueError("Expected curiosity, caution and confidence")
    try:
        return {k: unit(v) for k, v in raw.items()}
    except OverflowError:
        raise ValueError("Trait outside the unit interval") from None


def _words(text):
    return " ".join(re.findall(r"[a-z0-9']+", text.lower().replace("’", "'")))


# Negative requests take precedence within a turn. A later explicit invitation
# can lift the boundary. Ordinary engagement and a high score cannot.
QUIET = re.compile(
    r"\b(?:(?:don'?t|do not|never|stop|quit) (?:(?:keep|ever) )?(?:interrupt\w*|ask\w*|talk\w*|"
    r"speak\w*|disturb\w*|butt\w* in|jump\w* in|cut\w* me off)|"
    r"no (?:more )?(?:interruptions?|questions?|follow ups?)|"
    r"(?:be|stay|keep) (?:quiet|silent)|let me (?:think|finish|speak)|"
    r"leave me alone|give me (?:a (?:moment|minute)|some space)|quiet please|"
    r"hold on|hold that thought|just listen|wait (?:for me|a (?:moment|second))|ask me later|not now|"
    r"(?:don'?t|do not) (?:want|like) (?:to be |being )?interrupted)\b|"
    r"^(?:please )?(?:stop|quiet|wait|no thanks|i'd rather not)(?: please)?$")
RESUME = re.compile(
    r"^(?:okay |ok |please )*(?:(?:you (?:can|may) |feel free to )?(?:ask (?:me|again|questions|now)|"
    r"jump in|speak (?:up|again|now)|keep asking)|go ahead|resume)\b")


def requests_quiet(message):
    return bool(QUIET.search(_words(message)))


def _history(turns):
    """Infer a bounded social adjustment from the response to each attempt only."""
    feedback, cooldown, quiet, pending = 0., 0, False, None
    for turn in turns:
        if "initiative" in turn:
            cooldown = turn["done"] + COOLDOWN
            pending = turn["initiative"]
            if turn["cut"]:
                feedback = max(-.10, .5 * feedback - .07)
                pending = None
            continue
        text = _words(turn["message"])
        if requests_quiet(turn["message"]):
            quiet = True
        elif RESUME.search(text):
            quiet = False
        if pending is None:
            continue
        if quiet or re.search(r"\b(?:bad question|too soon|not helpful|you interrupted|"
                              r"didn't like that|wasn't helpful|too many questions)\b", text):
            change = -.08
        elif RESUME.search(text) or re.search(r"\b(?:(?:good|great|nice) question|"
                                               r"that (?:was helpful|helped)|i liked that)\b", text):
            change = .06
        else:
            # A topically related reply is a weak signal. A topic switch, an
            # unrelated greeting or no answer at all isn't approval.
            related = any(label == pending and re.search(r"\b(?:" + pattern + r")\b", text)
                          for label, pattern, *_ in TOPICS.values())
            answered = re.match(r"(?:yes|no|it (?:does|did|can|tries|uses)|here's the update)\b", text)
            change = .03 if related or answered else 0.
        feedback = max(-.10, min(.10, .5 * feedback + change))
        pending = None
    return quiet, cooldown, round(feedback, 5)


def _choices(topic, correction):
    robot = topic["label"] == "Robotics"
    if topic["conflict"]:
        yield ("Did the robot start on the same surface both times?" if robot else
               "Which condition differed between the two results?")
        yield "How could we check which result holds up?"
    elif topic["belief"] < .5:
        yield ("Could a slower first step help isolate the problem?" if robot else
               "What might we change to narrow down the cause?")
    elif correction:
        # A correction cue can prompt a clarification without manufacturing evidence.
        yield ("What can the robot do so far without help?" if robot else
               "Which part of the first account should I set aside?")
    elif topic["belief"] > .5:
        yield ("Does the robot keep its balance on a different surface?" if robot else
               "What would be a different way to check that result?")
    yield from QUESTIONS[topic["label"]]


def _candidate(entity, view, turns):
    """Rank only live, eligible questions. A promised update reserves its window."""
    scores = {g["id"]: clamp(g["score"]) for g in view["goals"] if g["eligible"]}
    follow = view["follow_up"]
    options = []
    if follow and follow["status"] == "pending":
        label = "Follow-up"
        if "prepare" in scores and not any(t.get("initiative") == label and t["at"] >= follow["start"]
                                           for t in turns):
            terms = {"goal": .08 * scores["prepare"], "follow-up": .11,
                     "anticipation": .03 * view["signals"]["excitement"]}
            options.append((label, terms, QUESTIONS[label]))
    elif entity.mode not in ("plan", "cancel") and view["time"] - entity.focus_at <= 1800:
        labels = {item[0]: key for key, item in TOPICS.items()}
        correction = re.match(r"(?:correction|actually|i meant|i was mistaken)\b", _words(turns[-1]["message"]))
        for item in view["interests"]:
            key = labels[item["label"]]
            goal = "explore-" + key
            if item["status"] == "interested" and key == entity.focus:
                goal = "clarify"
            if item["status"] not in ("open", "interested") or goal not in scores:
                continue
            terms = {"goal": .08 * scores[goal], "gap": .06 * item["gap"],
                     "interest": .05 * item["interest"], "conflict": .03 * item["conflict"]}
            options.append((item["label"], terms, _choices(item, correction and key == entity.focus)))

    delivered = [" " + _words(t[key]) + " " for t in turns for key in ("message", "reply") if key in t]
    for label, terms, questions in sorted(options, key=lambda row: -sum(row[1].values())):
        for question in questions:
            phrase = " " + _words(question) + " "
            if not any(phrase in reply for reply in delivered):
                return label, terms, question
    return "", {}, ""


def decide(entity, turns, traits, quiet):
    """Inspect a replayed session at its current logical time. No state changes.

    Only 'speak' carries a dispatchable question. A candidate is a local preview.
    A retry is a relative delay for re-evaluation, never permission to speak.
    """
    traits = validate_traits(traits)
    view = entity.view()
    now = view["time"]
    if type(quiet) is not int or not 0 <= quiet <= now - (turns[-1]["done"] if turns else 0):
        raise ValueError("Quiet seconds must fit the pause after the last delivery")
    paused, cooldown, feedback = _history(turns)
    delay = max(6, round(4 + 8 * traits["caution"] + 8 * (1 - traits["confidence"])
                         + 6 * (1 - traits["curiosity"]) - 40 * feedback))
    result = {"action": "hold", "reason": "", "topic": "", "question": "", "candidate": "",
              "score": 0., "threshold": THRESHOLD, "terms": {}, "retry": None,
              "delay": delay, "feedback": feedback}
    if entity.state["stopped"] or entity.awaiting:
        return dict(result, reason="The conversation is stopped or a reply is in progress.")
    if not turns:
        return dict(result, reason="Let the speaker begin.")
    if paused:
        return dict(result, reason="The speaker requested quiet. Wait for an explicit invitation.")
    if turns[-1]["cut"] or not turns[-1]["reply"].strip():
        return dict(result, reason="The last reply was interrupted or cancelled.")
    if "initiative" in turns[-1]:
        return dict(result, reason="Already asked once. Leave room for an answer.")
    if entity.mode != "plan" and re.search(r"\b(?:be (?:right )?back|i have to go|goodbye|bye|brb)\b",
                                           _words(turns[-1]["message"])):
        return dict(result, reason="The speaker is stepping away.")

    topic, terms, candidate = _candidate(entity, view, turns)
    if not candidate:
        return dict(result, reason="No fresh question about an open topic or due update.")

    # Bounded signed contributions, including at most .22 from the chosen issue.
    # Social confidence affects willingness to speak, never belief in a report.
    signals = view["signals"]
    terms.update({"base": .27, "curiosity": .16 * traits["curiosity"],
                  "confidence": .16 * traits["confidence"], "caution": -.10 * traits["caution"],
                  "drive": .06 * signals["curiosity"], "felt caution": -.07 * signals["caution"],
                  "silence": .03 * min(1., quiet / delay), "feedback": feedback})
    terms = {key: round(value, 5) for key, value in terms.items()}
    score = round(sum(terms.values()), 5)
    result.update(topic=topic, candidate=candidate, score=score, terms=terms)

    follow = view["follow_up"] if topic == "Follow-up" else None
    wait = max(0, delay - quiet, cooldown - now, follow["start"] - now if follow else 0)
    if follow and now + wait > follow["end"]:
        return dict(result, reason="There isn't time to ask within the follow-up window.")
    if follow and now < follow["start"]:
        return dict(result, action="wait", retry=wait, reason="Respect the promised time away.")
    if now < cooldown:
        return dict(result, action="wait", retry=wait, reason="Allow a minute between unsolicited questions.")
    if round(score + .03 - terms["silence"], 5) < THRESHOLD:
        return dict(result, action="reflect", reason="Keep the question private. A longer pause adds too little.")
    if wait:
        return dict(result, action="wait", retry=wait, reason="Leave more time for the speaker to continue.")
    reason = ("The promised update window is open." if follow else
              "Conflicting reports make a comparison useful." if terms["conflict"] else
              "The open question is worth asking after this pause.")
    return dict(result, action="speak", question=candidate, reason=reason)
