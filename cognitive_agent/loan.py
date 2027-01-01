"""Finite, one-observation lookahead for a synthetic lending decision."""
from .core import clamp

RETURN = "rowan-returns-workshop-items-on-time"
LESSON = "rotating-the-first-tile-reverses-the-route"
CLOSED = ("retained", "returned", "missed lesson")
ITEMS = {"record": "Shared return record", "card": "Practice card", "reader": "Optical reader"}


def caution(belief):
    return clamp(.5 * (1 - belief["probability"]) + .5 / (1 + belief["mass"])
                 + .4 * belief["conflict"])


def loan_terms(belief, value):
    p = belief["probability"]
    return {"cooperation": .55 * p, "missed lesson": -(1 - p) * value,
            "uncertainty": -.2 * caution(belief)}


def forecast(belief, positive):
    """One hypothetical independent outcome. Never write it to the evidence store."""
    pos = belief["support"] + int(positive)
    neg = belief["oppose"] + int(not positive)
    mass = pos + neg
    return {"probability": (1 + pos) / (2 + mass), "mass": mass,
            "conflict": 2 * min(pos, neg) / mass}


def plan(m, belief, curiosity, value, resources, allow, energy):
    """Compare acting now with reducing uncertainty first. No scripted test order."""
    p = belief["probability"]
    keep = .04
    immediate = loan_terms(belief, value)

    # The value of a test includes the option to decline after a bad result.
    def best_after(positive):
        terms = loan_terms(forecast(belief, positive), value)
        return max(keep, sum(terms.values())) if allow else keep

    after = p * best_after(True) + (1 - p) * best_after(False)
    # Expected reduction in Beta variance from one independent observation.
    learning = 4 * curiosity * belief["spread"] ** 2 / (belief["mass"] + 3)
    options = []

    def add(key, terms, *limits):
        reasons = [reason for blocked, reason in limits if blocked]
        options.append({"id": key, "terms": terms, "score": sum(terms.values()),
                        "eligible": not reasons, "reasons": reasons})

    add("decline", {"retain access": keep})
    for key, costs in (("record", {"effort": -.02}),
                       ("card", {"effort": -.025, "risk to card": -.075 * (1 - p), "energy": -energy})):
        add(key, {"next decision": after, "learning": learning, **costs},
            (resources not in ("both", key), "Resource unavailable"),
            (key in m["used"], "Already tried"),
            (not m["invited"], "No current invitation"))
    add("reader", {**immediate, "energy": -energy},
        (not allow, "Loan not authorized this turn"),
        (not m["invited"], "No current invitation"),
        (m["reader"] != "available", "Reader unavailable"))
    winner = max((o for o in options if o["eligible"]), key=lambda o: o["score"])
    return winner["id"], options


def update(profile, state, event, step, observe_at):
    """Only a later, explicit observation can resolve an earlier choice."""
    m = state["study"]["meeting"]
    cue, pending = event["cue"], m["pending"]
    if cue == "result":
        outcome = event.get("outcome")
        if not pending or event.get("item") != pending or outcome not in ("returned", "late", "unknown"):
            raise ValueError("Expected a pending item and an observed outcome")
        m["pending"] = None
        if outcome != "unknown":
            source = "return-" + pending
            state = observe_at(profile, state, step, "evidence", topic=RETURN, source=source,
                               group=source, supports=outcome == "returned", quality=1.)
            m = state["study"]["meeting"]
        if pending == "reader":
            if outcome == "unknown":
                m["pending"] = pending
            else:
                m["reader"] = "returned" if outcome == "returned" else "missed lesson"
                m["loan"] = False
        return state, ITEMS[pending] + " · " + {
            "unknown": "No verified outcome", "returned": "Returned on time", "late": "Returned late"
        }[outcome], pending == "reader"
    if pending or "outcome" in event or "item" in event:
        raise ValueError("Resolve the pending check separately from other cues")
    if cue == "offer":
        if m["loan"] or m["reader"] != "available":
            raise ValueError("Only one reader request per study")
        m.update(loan=True, prior_invited=m["invited"], invited=True)
    return state, None, False


def lesson(profile, state, step, observe_at):
    """Only an accessible, explicitly presented lesson supplies a new observation."""
    m = state["study"]["meeting"]
    if m["reader"] not in CLOSED or m["lesson"] is not None:
        raise ValueError("Expected one lesson after the reader decision is resolved")
    if m["reader"] == "missed lesson":
        m["lesson"] = "The reader arrived too late. Lumen has no evidence about the hidden route."
    else:
        state = observe_at(profile, state, step, "evidence", topic=LESSON, source="lesson",
                           group="lesson", supports=True, quality=1.)
        state["study"]["meeting"]["lesson"] = (
            "Lumen observed that rotating the first tile reversed the hidden route. "
            "One observation supports this idea.")
    return state


def apply(m, choice):
    """The only effects are fields and fixed dialogue inside this toy world."""
    if choice == "decline":
        m.update(loan=False, reader="retained", goal=None)
        return "I’ll keep the reader for the lesson." if m["invited"] else None
    m["pending"] = choice
    if choice == "reader":
        m["reader"] = "on loan"
        m["goal"] = "Check whether the reader is back in time for the lesson"
        return "You can use the reader. Please bring it back before the lesson."
    m["used"].append(choice)
    m["goal"] = "Find out whether Rowan returns borrowed equipment on time"
    if choice == "card":
        return "Could we try a practice card first and check it back in before the lesson?"
    return None


REASONS = {
    "record": "A shared return record can reduce uncertainty without putting an item at risk.",
    "card": "A replaceable card can test follow-through while the reader stays available.",
    "decline": "Keeping the reader scored highest among the allowed choices.",
    "reader": "The expected benefit of cooperation outweighed the risk to the lesson and the remaining checks.",
    "finish": "The observation closes the trial. An unknown result leaves the reader unaccounted for.",
    "reflect": "A private question offers a way to learn without speaking.",
    "ask": "An open invitation makes a low-exposure question worthwhile.",
    "share": "A reciprocal exchange is worthwhile and this preference was cleared for this turn.",
    "wait": "Waiting preserves the opportunity to learn later.",
}
