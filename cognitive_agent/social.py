"""Bounded relationship memory and matched, offline initiative trials."""
from .core import clamp
from .initiative import PRESETS, decide, validate_traits
from .lumen import Lumen
from .reactions import DELIVERY, FIRST_PAUSE, MESSAGE, REACTIONS, _exchange


PEOPLE = ("mira", "rowan", "theo")
MAX_SESSIONS = 90
MAX_OUTCOMES = 40
# Social evidence concerns the reception of initiative, never the truth of a
# report. A quiet request is a boundary, not evidence of disapproval.
WEIGHTS = {"encouraged": 1., "engaged": .35, "neutral": 0.,
           "interrupted": -.5, "discouraged": -1., "quiet": 0.}
RETENTION = .9
PRIOR = 3.
LIMIT = .25

DAYS = 30
PAUSES = (16, 12, 13, 17, 16, 15)
PATTERNS = {
    "warm": ("encouraged", "encouraged", "engaged"),
    "mixed": ("neutral", "engaged", "encouraged", "interrupted", "neutral", "discouraged"),
    "brusque": ("interrupted", "interrupted", "discouraged"),
}
RESPONSES = {**REACTIONS, "engaged": "The robot uses a balance sensor.",
             "discouraged": "That wasn't helpful."}


def empty_memory():
    return {"version": 1, "people": {person: [] for person in PEOPLE}}


def _validate_session(outcomes):
    if (not isinstance(outcomes, list) or len(outcomes) > MAX_OUTCOMES
            or not all(isinstance(item, str) and item in WEIGHTS for item in outcomes)):
        raise ValueError("Expected a bounded list of initiative outcomes")
    return outcomes.copy()


def validate_memory(memory):
    """Only the synthetic participants and outcome codes can cross this boundary."""
    if (not isinstance(memory, dict) or set(memory) != {"version", "people"}
            or type(memory["version"]) is not int or memory["version"] != 1
            or not isinstance(memory["people"], dict) or set(memory["people"]) != set(PEOPLE)):
        raise ValueError("Invalid social memory")
    result = empty_memory()
    for person, sessions in memory["people"].items():
        if not isinstance(sessions, list) or len(sessions) > MAX_SESSIONS:
            raise ValueError("Invalid session history")
        result["people"][person] = [_validate_session(s) for s in sessions]
    return result


def _append(sessions, outcomes):
    sessions.append(outcomes)
    del sessions[:-MAX_SESSIONS]


def append_session(memory, person, outcomes):
    """Append one completed encounter, retaining the latest 90 for this person."""
    result = validate_memory(memory)
    if person not in PEOPLE:
        raise ValueError("Unknown participant")
    _append(result["people"][person], _validate_session(outcomes))
    return result


def _estimate(sessions, baseline):
    # Average informative reactions within each session to avoid treating a
    # long conversation as independent visits. Age evidence by encounters
    # with this partner only. A missed opportunity adds no signed signal.
    signed = evidence = 0.
    for session in sessions:
        signed *= RETENTION
        evidence *= RETENTION
        weights = [WEIGHTS[label] for label in session if WEIGHTS[label]]
        if weights:
            signed += sum(weights) / len(weights)
            evidence += sum(abs(w) for w in weights) / len(weights)
    adjustment = round(LIMIT * signed / (PRIOR + evidence), 5)
    return {"sessions": len(sessions), "adjustment": adjustment, "evidence": round(evidence, 5),
            "confidence": round(clamp(baseline + adjustment), 5)}


def summary(memory):
    people = validate_memory(memory)["people"]
    return {person: _estimate(sessions, PRESETS["balanced"]["confidence"])
            for person, sessions in people.items()}


def confidence_history(memory):
    """Reconstruct the Balanced trajectory from retained labels only."""
    people = validate_memory(memory)["people"]
    return {person: [_estimate(sessions[:end], PRESETS["balanced"]["confidence"])["confidence"]
                     for end in range(1, len(sessions) + 1)] for person, sessions in people.items()}


def _opportunity(traits, pause):
    """Start a fresh session as in Compare profiles. Only the learned prior crosses days."""
    entity = Lumen()
    opening = _exchange(entity, MESSAGE)
    entity.advance(pause)
    return entity, decide(entity, [opening], traits, pause)


def _trial(sessions, pattern, traits):
    estimate = _estimate(sessions, traits["confidence"])
    frames = []
    asked = 0
    for day in range(DAYS + 1):
        before = estimate["confidence"]
        outcome = None
        pause = 0
        decision = {}
        if day == 0:
            entity = Lumen()
        else:
            pause = PAUSES[(day - 1) % len(PAUSES)]
            entity, decision = _opportunity(dict(traits, confidence=before), pause)
            if decision["action"] == "speak":
                if pattern == "warming":
                    style = "brusque" if day <= DAYS // 2 else "warm"
                else:
                    style = pattern
                cycle = PATTERNS[style]
                outcome = cycle[asked % len(cycle)]
                asked += 1
                entity.begin_initiative()
                entity.advance(DELIVERY)
                # As in the Feedback trial, interruptions happen at the audio tail.
                entity.delivered(decision["question"], outcome == "interrupted")
                _exchange(entity, RESPONSES[outcome], "Understood.")
            _append(sessions, [outcome] if outcome else [])
            estimate = _estimate(sessions, traits["confidence"])

        signals = entity.view()["signals"]
        # A matched probe never feeds its result into the learning history.
        _, probe = _opportunity(dict(traits, confidence=estimate["confidence"]), FIRST_PAUSE)
        frames.append({**estimate, "day": day, "before": before, "pause": pause,
                       "curiosity": signals["curiosity"], "caution": signals["caution"],
                       "asked": asked, "outcome": outcome, "decision": decision.get("action"),
                       "question": decision.get("question", ""), "response": RESPONSES.get(outcome, ""),
                       "score": decision.get("score"),
                       "delay": decision.get("delay"), "probe": probe})
    return frames


def simulate(memory, patterns, traits):
    """Preview a month without mutating the starting memory or saving any outcome."""
    people = validate_memory(memory)["people"]
    traits = validate_traits(traits)
    if (not isinstance(patterns, dict) or set(patterns) != set(PEOPLE)
            or any(style not in (*PATTERNS, "warming") for style in patterns.values())):
        raise ValueError("Expected a response pattern for each participant")
    return {"people": {person: _trial(people[person], patterns[person], traits) for person in PEOPLE}}
