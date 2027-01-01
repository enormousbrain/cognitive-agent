"""One synthetic encounter at a time. No caller or model supplies Lumen's action."""
from . import loan
from .core import belief_metrics, clamp

PERSON = "rowan"
CLAIM = "rowan-keeps-workshop-promises"
CUES = {
    "arrival": "Rowan, a stranger at the puzzle workshop, builds a maze that changes as you solve it.",
    "offer": "Rowan asks to borrow Lumen’s only optical reader, promising to return it before the next lesson.",
    "result": "A workshop outcome arrives.",
    "lesson": "The next maze lesson uses the optical reader to reveal a hidden route.",
    "invitation": "Rowan invites Lumen to talk about puzzles.",
    "kept": "A new workshop promise from Rowan was independently verified as kept.",
    "repeat": "Someone repeats the last report about Rowan. It has the same source.",
    "broken": "A new workshop promise from Rowan was independently verified as broken.",
    "quiet": "There is a pause in the workshop. No new evidence arrives.",
    "withdraw": "Rowan asks for space and closes the conversation.",
}
QUESTIONS = (
    ("What first got you interested in building mazes?",
     "I used to draw little maps to make my brother laugh."),
    ("How do you know when a puzzle is too hard?",
     "I watch for the moment people stop trying new ideas."),
)
DETAIL = "I like puzzles that let two people discover the answer together."


def opening(example=False):
    events = [{"kind": "meeting", "cue": "arrival", "allow_detail": False}]
    if example:
        for cue in ("invitation", "kept", "repeat", "kept", "broken", "withdraw"):
            events.append({"kind": "meeting", "cue": cue, "allow_detail": True})
    return {"version": 1, "temperament": "exploratory", "reflection": True, "events": events}


def choose(m, curiosity, caution, probability, can_reflect, allow_detail, energy, future):
    """Score actions independently of the hard limits. Ties favor lower exposure."""
    options = []

    def add(key, terms, *blocks):
        reasons = [reason for blocked, reason in blocks if blocked]
        options.append({"id": key, "terms": terms, "score": sum(terms.values()),
                        "eligible": not reasons, "reasons": reasons})

    closed = (not m["invited"], "No current invitation")
    speaking = {"energy": -energy, "future learning": -future}
    add("wait", {"restraint": .19, "caution": .20 * caution})
    add("reflect", {"interest": .62 * curiosity, "caution": .07 * caution},
        (not can_reflect, "Reflection disabled"), (m["considered"], "Already considered this clue"))
    add("ask", {"information": curiosity, "initiative": .08 if m["goal"] else 0.,
                "exposure": -.33 * caution, **speaking}, closed,
        (m["answers"] == len(QUESTIONS), "No unanswered workshop questions"))
    add("share", {"reciprocity": .74 * probability, "interest": .22 * curiosity,
                  "exposure": -.80 * caution, **speaking}, closed,
        (not allow_detail, "Preference not cleared for this turn"),
        (m["shared"], "Already shared"))
    winner = max((o for o in options if o["eligible"]), key=lambda o: o["score"])
    return winner["id"], options


def encounter(profile, state, event, step, reflection, observe_at):
    """Update the evidence first, decide once, then simulate a bounded response."""
    optional = {"reserve", "future_value", "resources", "allow_loan", "outcome", "item"}
    if (set(event) - optional != {"kind", "cue", "allow_detail"}
            or type(event["allow_detail"]) is not bool):
        raise ValueError("Invalid meeting fields")
    cue, allow = event["cue"], event["allow_detail"]
    reserve, value = event.get("reserve", "full"), event.get("future_value", 85)
    resources, authorized = event.get("resources", "both"), event.get("allow_loan", False)
    if resources not in ("both", "card", "record", "none") or type(authorized) is not bool:
        raise ValueError("Invalid trial resources or permission")
    if reserve not in ("full", "limited") or type(value) is not int or not 0 <= value <= 100:
        raise ValueError("Invalid reserve or future learning value")
    if not isinstance(cue, str) or cue not in CUES:
        raise ValueError("Unknown workshop cue")
    if cue == "arrival":
        if step != 1:
            raise ValueError("Start a new study to introduce Rowan")
        state = observe_at(profile, state, step, "stimulus", topic=PERSON, novelty=1, relevance=1)
        state["study"]["meeting"] = {
            "arrived": state["time"], "invited": False, "answers": 0, "shared": False,
            "goal": None, "considered": False, "events": [],
            "pending": None, "reader": "available", "used": [], "loan": False,
            "lesson": None,
        }
    elif "meeting" not in state["study"]:
        raise ValueError("Introduce Rowan first")

    state, outcome, finished = loan.update(profile, state, event, step, observe_at)
    if cue == "lesson":
        state = loan.lesson(profile, state, step, observe_at)
    if cue in ("kept", "broken", "repeat"):
        if cue == "repeat":
            if CLAIM not in state["beliefs"]:
                raise ValueError("There is no report to repeat")
            last = state["beliefs"][CLAIM]["evidence"][-1]
            source, supports = last["group"], last["supports"]
        else:
            source, supports = f"workshop-{step}", cue == "kept"
        state = observe_at(profile, state, step, "evidence", topic=CLAIM, source=source,
                           group=source, supports=supports, quality=1.)
    m = state["study"]["meeting"]
    if cue in ("invitation", "withdraw"):
        m["invited"] = cue == "invitation"
    if cue in ("kept", "broken"):
        m["considered"] = False

    returns = belief_metrics(state["beliefs"].get(loan.RETURN, {"groups": {}}))
    lending = m["loan"] or finished or cue == "lesson"
    promises = belief_metrics(state["beliefs"].get(CLAIM, {"groups": {}}))
    belief = returns if lending else promises
    p, mass = belief["probability"], belief["mass"]
    # An unknown person has a neutral prior and high uncertainty. Neither asking
    # a question nor getting a friendly answer counts as keeping a promise.
    caution = loan.caution(belief)
    age_days = (state["time"] - m["arrived"]) / 86400
    novelty = .20 * 2 ** (-age_days / 3)
    interest = .60 * profile.curiosity + .40 * state["drives"]["curiosity"] + novelty
    curiosity = clamp(interest * (.74 ** m["answers"]) + .12 * state["affect"]["surprise"])
    # One trial has a spoken turn and a later chance to observe a demonstration.
    # A limited charge covers only one. These are simulated stakes, never device I/O.
    energy = .08 if reserve == "limited" else 0.

    def decide(interest, cost, importance):
        if cue == "lesson":
            return "lesson", []
        if finished:
            return "finish", []
        if lending:
            return loan.plan(m, returns, interest, importance, resources, authorized, cost)
        return choose(m, interest, caution, p, reflection, allow, cost, .65 * importance if cost else 0.)

    choice, options = decide(curiosity, energy, value / 100)
    low, _ = decide(.10, energy, value / 100)
    full, _ = decide(curiosity, 0., value / 100)
    immediate, _ = decide(curiosity, energy, 0.)

    # Only fixed public text can be spoken. A private plan is never interpolated.
    public = answer = None
    reason = m["lesson"] if choice == "lesson" else loan.REASONS[choice]
    invited = m["invited"]
    if finished:
        if m["pending"] is None:
            m["goal"] = None
    elif lending and cue != "lesson":
        public = loan.apply(m, choice)
    elif choice == "reflect":
        m["considered"] = True
        if belief["conflict"]:
            m["goal"] = "Understand why the reports about Rowan differ"
        elif m["answers"] == 0:
            m["goal"] = "Understand what draws Rowan to designing puzzles"
        else:
            m["goal"] = "Check whether Rowan follows through before sharing more"
    elif choice == "ask":
        public, answer = QUESTIONS[m["answers"]]
        m["answers"] += 1
        if m["goal"]:
            m["goal"] = "Learn how Rowan thinks about other puzzlers" if m["answers"] == 1 else None
    elif choice == "share":
        public = DETAIL
        m["shared"] = True

    if lending and not m["loan"]:
        # An equipment request permits a reply on that subject only.
        m["invited"] = m["prior_invited"]
    scene = outcome or CUES[cue]
    state["revision"] += 1
    state["last_cause"] = f"workshop-{step}"
    m["events"].append({
        "step": step, "at": state["time"], "cue": cue, "scene": scene,
        "promise_probability": promises["probability"], "promise_mass": promises["mass"],
        "lending": lending, "loan": m["loan"], "loan_allowed": authorized, "reader": m["reader"],
        "pending": m["pending"], "resources": resources, "outcome": outcome,
        "return_probability": returns["probability"], "return_mass": returns["mass"],
        "reason": reason,
        "lesson_ready": m["reader"] in loan.CLOSED and m["lesson"] is None,
        "lesson": m["lesson"],
        "probability": p, "mass": mass, "caution": caution, "curiosity": curiosity,
        "invited": invited, "allowed": allow, "goal": m["goal"],
        "choice": choice, "options": options, "low_curiosity": low,
        "public": public, "answer": answer, "shared": m["shared"],
        "reserve": reserve, "future_value": value, "full_charge": full, "immediate": immediate,
        "can_observe_later": (m["reader"] not in ("on loan", "missed lesson")
                              and (lending or reserve == "full" or public is None)),
    })
    return state, scene
