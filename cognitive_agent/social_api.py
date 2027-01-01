"""Stateless synthetic comparisons. The caller owns persistence and revision checks."""
from . import social
from .initiative import PRESETS, durable_feedback


def _fields(data, *extra):
    if data.keys() != {"op", "kind", "memory", *extra}:
        raise ValueError("Invalid social experiment request")


def handle(data, restore):
    """Return a preview or proposed memory. Reading a timeline never writes."""
    kind = data.get("kind")
    memory = social.empty_memory() if data.get("memory") is None else social.validate_memory(data["memory"])
    if kind == "summary":
        _fields(data)
        return {"summary": social.summary(memory)}
    elif kind == "simulate":
        _fields(data, "patterns", "profile", "days")
        days = data["days"]
        if type(days) is not int or not 0 <= days <= 30 or data["profile"] not in PRESETS:
            raise ValueError("Invalid duration or temperament")
        trial = social.simulate(memory, data["patterns"], PRESETS[data["profile"]])
        if not days:
            return {"people": trial["people"], "summary": social.summary(memory),
                    "history": social.confidence_history(memory)}
        for person, frames in trial["people"].items():
            for frame in frames[1:days + 1]:
                outcome = frame["outcome"]
                memory = social.append_session(memory, person, [outcome] if outcome else [])
    elif kind == "learn":
        _fields(data, "person", "turns")
        if data["person"] not in memory["people"]:
            raise ValueError("Unknown synthetic person")
        # Accept actual authorized deliveries, never a client-supplied score.
        restore(data["turns"])
        outcomes = durable_feedback(data["turns"])
        if outcomes:
            memory = social.append_session(memory, data["person"], outcomes)
        return {"memory": memory, "summary": social.summary(memory), "outcomes": outcomes}
    else:
        raise ValueError("Unknown social experiment")
    return {"memory": memory, "summary": social.summary(memory),
            "history": social.confidence_history(memory)}
