"""A matched, offline experiment on the effect of a response to initiative."""
from copy import deepcopy

from .initiative import COOLDOWN, PRESETS, decide, validate_traits
from .lumen import Lumen

MESSAGE = "I built a little robot that’s learning to walk."
OPPORTUNITY = "How are you feeling about the robot?"
REACTIONS = {
    "encouraged": "Great question!",
    "neutral": "Okay.",
    "interrupted": "I was still talking.",
    "quiet": "Please do not interrupt me.",
}
FIRST_PAUSE = 12
DELIVERY = 2


def _exchange(entity, message, reply=None):
    at = entity.state["time"]
    entity.hear(message)
    if reply is None:
        reply = entity.reply()
    entity.advance(DELIVERY)
    entity.delivered(reply, False)
    return {"at": at, "done": entity.state["time"], "message": message, "reply": reply, "cut": False}


def compare_reactions(traits, quiet):
    """Vary only the reaction, then apply the supplied traits at the second pause."""
    traits = validate_traits(traits)
    if type(quiet) is not int or not 0 <= quiet <= 60:
        raise ValueError("Expected an integer pause of 0 to 60 seconds")

    reference = Lumen()
    opening = _exchange(reference, MESSAGE)
    reference.advance(FIRST_PAUSE)
    first = decide(reference, [opening], PRESETS["bold"], FIRST_PAUSE)
    if first["action"] != "speak":
        raise ValueError("The reference profile did not initiate a question")
    at = reference.state["time"]
    reference.begin_initiative()
    reference.advance(DELIVERY)

    results = {}
    for branch, response in REACTIONS.items():
        entity = deepcopy(reference)
        # Interrupt at the audio tail so the same words were heard in all four
        # cases. The cut still affects both kernel caution and social feedback.
        cut = branch == "interrupted"
        entity.delivered(first["question"], cut)
        attempt = {"at": at, "done": entity.state["time"], "initiative": first["topic"],
                   "reply": first["question"], "cut": cut, "traits": PRESETS["bold"], "quiet": FIRST_PAUSE}
        # Match reply effort and avoid another question in response to feedback.
        reaction = _exchange(entity, response, "Understood.")
        entity.advance(COOLDOWN)
        opportunity = _exchange(entity, OPPORTUNITY)
        entity.advance(quiet)
        results[branch] = decide(entity, [opening, attempt, reaction, opportunity], traits, quiet)

    return {"message": MESSAGE, "question": first["question"], "reactions": dict(REACTIONS),
            "opportunity": OPPORTUNITY, "at": entity.state["time"], "quiet": quiet, "results": results}
