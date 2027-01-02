"""Synthetic voice practice. Shares its acoustic measurement schema with live voice.

A replay sees one fixed spoken line through a finite set of renderings. The
private choice is computed before (and without access to) the listener.
"""
from dataclasses import dataclass, field
import math

from . import studio
from .core import clamp

LINE = "I want to try that again."
START = "Velvet"
FEEDBACK_DAY = 16
ACCOMMODATION = .35
SWITCH_COST = .035
RATES = {"Velvet": 1.30, "Giant": 1.07, "Moth": 1.43}
RECIPES = {
    preset + suffix: dict(preset=preset, rate=rate, ending=ending, expression=expression)
    for preset, rate in RATES.items()
    for suffix, ending, expression in (("", "level", "natural"), ("-up", "rising", "livelier"),
                                        ("-down", "falling", "calmer"))
}

# An offline comparison for hosts without a voice engine. These are readings
# from the reference processor for LINE, never substitutes for missing fields
# in a live take. The browser identifies this mode and disables playback.
FIELDS = ("durationMs", "medianHz", "range", "finalChange", "voiced", "pauseMs", "brightness")
REFERENCE = {key: dict(zip(FIELDS, values, strict=True)) for key, values in {
    "Velvet": (1405, 124.1, 2, -1, 0.629, 0, 0.1701),
    "Velvet-up": (1405, 124.7, 2, 2, 0.629, 0, 0.1681),
    "Velvet-down": (1405, 124, 5, -4, 0.5806, 0, 0.1724),
    "Giant": (1707, 87.7, 2, -1, 0.6184, 0, 0.208),
    "Giant-up": (1707, 88.3, 2, 2, 0.6053, 0, 0.2054),
    "Giant-down": (1707, 87.7, 5, -4, 0.6184, 0, 0.2096),
    "Moth": (1277, 124.1, 2, -1, 0.5536, 0, 0.1816),
    "Moth-up": (1277, 124.7, 1, 1, 0.5536, 0, 0.1792),
    "Moth-down": (1277, 123.9, 5, -4, 0.5179, 0, 0.184),
}.items()}


def valid_measurement(m):
    if (not isinstance(m, dict) or set(m) != set(FIELDS)
            or not all(type(x) in (int, float) and -5000 <= x <= 5000 for x in m.values())
            or not all(type(m[k]) is int for k in ("durationMs", "range", "finalChange", "pauseMs"))):
        return False
    return (200 <= m["durationMs"] <= 5000 and 60 <= m["medianHz"] <= 1100
            and 0 <= m["range"] <= 50 and abs(m["finalChange"]) <= 12
            and .18 <= m["voiced"] <= 1 and 0 <= m["brightness"] <= 1
            and (m["pauseMs"] == 0 or 120 <= m["pauseMs"] < m["durationMs"]))


def intention(temperament, reference):
    """Map Becoming's private expression to acoustic goals relative to day 0."""
    delta = temperament - .5
    shift = delta * (15 if delta < 0 else 3)
    return dict(durationMs=round(reference["durationMs"] / (1 + .54 * delta)),
                medianHz=round(reference["medianHz"] * 2 ** (shift / 12), 1),
                finalChange=round(max(-5, min(5, reference["finalChange"] + 11 * delta)), 1))


def fit(goal, heard):
    """Keep loudness, display name and social approval out of the objective."""
    time_error = abs(math.log2(heard["durationMs"] / goal["durationMs"]))
    pitch_error = abs(math.log2(heard["medianHz"] / goal["medianHz"]))
    ending_error = abs(heard["finalChange"] - goal["finalChange"])
    return round(clamp(1 - 1.25 * time_error - .55 * pitch_error - .062 * ending_error), 4)


@dataclass
class Practice:
    # Calibration covers the unmodified presets. Unheard variations are only
    # forecasts. Trying a variation replaces its forecast with a PCM reading.
    heard: list[str] = field(default_factory=lambda: list(RATES))
    preferred: str = START
    pending: str | None = None
    last: dict | None = None
    reflected: int = 0

    def reflect(self, day, goal, bank):
        if day <= self.reflected:
            return "rest"
        self.reflected = day

        def estimate(key):
            if key in self.heard:
                return fit(goal, bank[key])
            recipe = RECIPES[key]
            base = bank[recipe["preset"]]
            offset = 2.5 if recipe["ending"] == "rising" else -2.5
            return fit(goal, dict(base, finalChange=base["finalChange"] + offset))

        before = self.preferred
        # Explore new contours on the current preset. Another instrument
        # must first earn a place in its unmodified form.
        options = (key for key, recipe in RECIPES.items()
                   if key in self.heard or recipe["preset"] == RECIPES[before]["preset"])
        candidate = max(options, key=estimate)
        expected = estimate(candidate)
        base = estimate(before)
        if expected <= base + SWITCH_COST:
            self.pending = None
            return "keep"
        fresh = candidate not in self.heard
        if fresh:
            self.heard.append(candidate)
        actual = fit(goal, bank[candidate])
        if actual <= base + SWITCH_COST:
            self.pending = None
            action = "reject"
        elif candidate == self.pending:
            self.preferred, self.pending = candidate, None
            action = "adopt"
        else:
            self.pending = candidate
            action = "try"
        self.last = dict(day=day, before=before, candidate=candidate, beforeFit=base,
                         predicted=expected, measured=actual, fresh=fresh, action=action)
        return action

    def step(self, day, entity, bank):
        state = entity["self"]
        goal = intention(state["temperament"], bank[START])
        action = "start" if not day else "rest"
        if day and state["at"] == entity["time"]:
            action = self.reflect(day, goal, bank)
        return dict(goal=goal, temperament=state["temperament"], affinity=state["affinity"],
                    action=action, preferred=self.preferred, pending=self.pending, last=self.last,
                    fits={key: fit(goal, bank[key]) for key in self.heard})


def presentation(personal, listener):
    """A one-off accommodation can never change a rehearsal or a later vote."""
    chosen, fits = personal["preferred"], personal["fits"]
    if listener == "none" or RECIPES[chosen]["preset"] == listener:
        return chosen
    alternative = max((k for k in fits if RECIPES[k]["preset"] == listener), key=fits.get)
    return alternative if fits[chosen] - fits[alternative] <= ACCOMMODATION else chosen


def history_events(history):
    # Keep elapsed days and the restart. Replace *all* social interventions
    # with identical read-only probes. No feedback enters private learning.
    result = []
    social = set(studio.FEEDBACK) | {"original", "open", "interrupted"}
    for left, right in studio.JOURNEY:
        if left in social or right in social:
            left = right = "interests"
        if history == "same":
            right = left
        elif history == "swap":
            left, right = right, left
        result.append(["day", left, right])
    result.insert(-1, ["restart"])
    return result


def evaluate(payload):
    if (not isinstance(payload, dict)
            or payload.keys() != {"op", "version", "history", "listener", "measurements"}
            or payload["op"] != "rehearsal" or type(payload["version"]) is not int
            or payload["version"] != 1 or payload["history"] not in ("different", "same", "swap")
            or payload["listener"] not in ("none", *RATES)):
        raise ValueError("Invalid rehearsal")
    bank = payload["measurements"]
    if (not isinstance(bank, dict) or bank and
            (bank.keys() != RECIPES.keys() or not all(map(valid_measurement, bank.values())))):
        raise ValueError("Incomplete or invalid measurements")
    source = "measured" if bank else "example"
    bank = bank or REFERENCE
    events = history_events(payload["history"])
    data = studio.evaluate(dict(op="studio", version=1, events=events))
    practices = [Practice(), Practice()]
    days = []
    for index, frame in enumerate(data["frames"]):
        if index and events[index - 1][0] == "restart":
            continue  # the host restarted at the same instant, with no new vote
        day = len(days)
        lanes = []
        for e, practice in zip(frame["entities"], practices, strict=True):
            personal = practice.step(day, e, bank)
            public = presentation(personal, payload["listener"] if day >= FEEDBACK_DAY else "none")
            lanes.append(dict(label=e["label"], experience=e["experience"]["event"],
                              personal=personal, public=public))
        days.append(dict(day=day, entities=lanes))
    return dict(version=1, line=LINE, recipes=RECIPES, measurements=bank, source=source, days=days,
                feedbackDay=FEEDBACK_DAY, accommodation=ACCOMMODATION)
