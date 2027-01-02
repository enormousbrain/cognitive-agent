"""Lumen's bounded, per-account speaking preferences.

Each eligible delivery is one ear observation. The browser supplies acoustic
measurements, never a vote, target or requested update. Only the commit path
has the server clock, monotonically increasing exchange ID and private view.
"""
import re

from .core import timestamp
from .rehearsal import valid_measurement

# Timing in words per second, pitch span and statement ending in semitones.
# These are experimental listening targets, not observations of the user.
TARGETS = {
    "neutral": (3.6, 4, -1),
    "warm": (3.2, 4, -2),
    "cautious": (2.9, 3, -3),
    "curious": (4.1, 7, 2),
    "excited": (4.4, 9, 3),
}
RENDERERS = ("Chimera", "Reference")
START = (0, 0, 0)
LIMITS = (2, 1, 1)
HISTORY = 6


def _require(ok):
    if not ok:
        raise ValueError("Invalid voice memory")


def _fields(data, names):
    _require(type(data) is dict and data.keys() == set(names.split()))


def _vector(value, limits):
    _require(type(value) is list and len(value) == 3)
    for x, limit in zip(value, limits):
        _require(type(x) is int and abs(x) <= limit)


def _recipe(style):
    speed, span, contour = style
    return dict(preset="Velvet", rate=(135 + 10 * speed) / 100,
                expression=("calmer", "natural", "livelier")[1 + span],
                ending=("falling", "level", "rising")[1 + contour])


def _reading(data):
    _require(data["renderer"] in RENDERERS and valid_measurement(data["heard"]))
    _require(type(data["words"]) is int and 1 <= data["words"] <= 40)
    _require(type(data["statement"]) is bool)


def _observation(data):
    _fields(data, "version renderer recipe heard words statement")
    _require(type(data["version"]) is int and data["version"] == 1)
    _reading(data)
    recipe = data["recipe"]
    _fields(recipe, "preset rate ending expression")
    _require(recipe["preset"] == "Velvet" and recipe["rate"] in (1.15, 1.25, 1.35, 1.45, 1.55))
    _require(recipe["ending"] in ("falling", "level", "rising"))
    _require(recipe["expression"] in ("calmer", "natural", "livelier"))


def validate(profile):
    """Closed storage shape. In particular, no clips, words or free text."""
    if profile is None:
        return None
    _fields(profile, "version count turn at style votes last history")
    _require(type(profile["version"]) is int and profile["version"] == 1)
    _require(0 < timestamp(profile["count"]) <= timestamp(profile["turn"]))
    timestamp(profile["at"])
    _vector(profile["style"], LIMITS)
    _vector(profile["votes"], (1, 1, 1))
    last = profile["last"]
    _fields(last, "renderer delivery heard words statement style")
    _reading(last)
    _require(last["delivery"] in TARGETS)
    _vector(last["style"], LIMITS)
    history = profile["history"]
    _require(type(history) is list and len(history) <= HISTORY)
    count = at = 0
    for item in history:
        _fields(item, "count at style")
        _require(count + 2 <= timestamp(item["count"]) <= profile["count"])
        _require(at <= timestamp(item["at"]) <= profile["at"])
        _vector(item["style"], LIMITS)
        count, at = item["count"], item["at"]
    _require(profile["style"] == (history[-1]["style"] if history else list(START)))
    return profile


def _pace(last):
    heard = last["heard"]
    # One long thinking pause should not make every future word faster.
    return round(1000 * last["words"] / (heard["durationMs"] - heard["pauseMs"]), 2)


def _votes(last):
    """A dead band and two agreeing takes per axis resist noisy pitch tracks."""
    heard = last["heard"]
    pace = _pace(last)
    target, span, ending = TARGETS[last["delivery"]]

    def direction(error, margin):
        return 1 if error > margin else -1 if error < -margin else 0

    # A question's rise serves a grammatical purpose. Preserve it and avoid
    # inferring a statement contour from it. Tiny fragments give poor timing.
    return (direction(target - pace, .38) if last["words"] >= 3 and 1 <= pace <= 9 else 0,
            direction(span - heard["range"], 1) if last["words"] >= 2 else 0,
            direction(ending - heard["finalChange"], 1) if last["statement"] else 0)


def learn(profile, observation, *, now, turn_id, view):
    validate(profile)
    _observation(observation)
    timestamp(now)
    _require(type(turn_id) is str and re.fullmatch("[1-9][0-9]{0,15}", turn_id))
    turn = timestamp(int(turn_id))
    style = list(profile["style"] if profile else START)
    if (profile and turn <= profile["turn"]) or observation["recipe"] != _recipe(style):
        return profile  # repeated receipt or a new reply started before the previous save
    if profile:
        _require(now >= profile["at"])
    last = {key: observation[key] for key in ("renderer", "words", "statement")}
    last.update(heard=dict(observation["heard"]), delivery=view["delivery"], style=style.copy())
    count = 1 + (profile["count"] if profile else 0)
    # Keep the preference across devices. An unconfirmed vote is less
    # portable, so require fresh confirmation on a different renderer.
    previous = profile["votes"] if profile and profile["last"]["renderer"] == last["renderer"] else START
    votes = list(_votes(last))
    for i, vote in enumerate(votes):
        if abs(style[i] + vote) > LIMITS[i]:
            votes[i] = 0
        elif vote and vote == previous[i]:
            style[i] += vote
            votes[i] = 0
    history = list(profile["history"]) if profile else []
    if style != last["style"]:
        # Re-evaluate all axes against the actual new sound before changing again.
        votes = list(START)
        history.append(dict(count=count, at=now, style=style.copy()))
    return validate(dict(version=1, count=count, at=now, turn=turn, style=style,
                         votes=votes, last=last, history=history[-HISTORY:]))


def inspect(profile):
    """Small, human-observable projection. No write credentials or turn IDs."""
    validate(profile)
    state = dict(count=0, recipe=_recipe(START), last=None, history=[])
    if not profile:
        return state
    last = profile["last"]
    pace, span, ending = TARGETS[last["delivery"]]
    target = dict(pace=pace, span=span, ending=None if not last["statement"] else ending)
    action = ("changed" if last["style"] != profile["style"] else
              "considering" if any(profile["votes"]) else "kept")
    return dict(count=profile["count"], recipe=_recipe(profile["style"]),
                last=dict(renderer=last["renderer"], delivery=last["delivery"],
                          heard=dict(last["heard"]), pace=_pace(last), target=target,
                          recipe=_recipe(last["style"]), action=action, at=profile["at"]),
                history=[dict(count=item["count"], at=item["at"], recipe=_recipe(item["style"]))
                         for item in profile["history"]])
