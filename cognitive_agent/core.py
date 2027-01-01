"""Deterministic, model-free reference cognition. No I/O or authority grants."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import math

SCHEMA = 1
AFFECT = ("interest", "excitement", "uncertainty", "satisfaction",
          "frustration", "surprise", "caution")


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def unit(value):
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError("expected finite value in [0, 1]")
    return float(value)


def identifier(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 256:
        raise ValueError("expected nonempty identifier (max 256 characters)")
    return value


def timestamp(value):
    if type(value) is not int or not 0 <= value <= 2**53 - 1:
        raise ValueError("expected nonnegative integer logical seconds")
    return value


@dataclass(frozen=True)
class Profile:
    entity_id: str
    name: str
    curiosity: float = 0.45
    energy: float = 0.70
    version: int = 1

    def __post_init__(self):
        identifier(self.entity_id)
        identifier(self.name)
        unit(self.curiosity)
        unit(self.energy)
        if type(self.version) is not int or self.version != 1:
            raise ValueError("unsupported profile version")


@dataclass(frozen=True)
class Goal:
    id: str
    capability: str
    priority: float
    topic: str | None = None
    relevance: float = 1.0
    cost: float = 0.0

    def __post_init__(self):
        identifier(self.id)
        identifier(self.capability)
        unit(self.priority)
        unit(self.relevance)
        unit(self.cost)
        if self.topic is not None:
            identifier(self.topic)


@dataclass(frozen=True)
class Governance:
    """Supplied by an already-authorized host, never by a model/observation."""
    allowed: frozenset[str] = frozenset()
    stop: bool = False
    safety_clear: bool = False
    privacy_clear: bool = False
    wellbeing_clear: bool = False

    def __post_init__(self):
        if not isinstance(self.allowed, frozenset):
            raise ValueError("allowed must be a frozenset of host-granted capabilities")
        for cap in self.allowed:
            identifier(cap)
        for flag in (self.stop, self.safety_clear, self.privacy_clear, self.wellbeing_clear):
            if type(flag) is not bool:
                raise ValueError("governance flags must be booleans")


def initial_state(profile: Profile, now: int, goals=()):
    timestamp(now)
    goals = tuple(goals)
    if len({g.id for g in goals}) != len(goals):
        raise ValueError("duplicate goal")
    return {
        "schema": SCHEMA, "entity_id": profile.entity_id, "revision": 0,
        "time": now, "drives": {"curiosity": profile.curiosity, "energy": profile.energy},
        "affect": dict.fromkeys(AFFECT, 0.0),
        "goals": {g.id: {**asdict(g), "progress": 0.0} for g in goals},
        "beliefs": {}, "expectations": {}, "receipts": {}, "topics": {},
        "stopped": False, "active_goal_id": None, "last_cause": "created",
    }


def clamp(v):
    return max(0.0, min(1.0, v))


def impulse(state, **changes):
    for key, delta in changes.items():
        state["affect"][key] = clamp(state["affect"][key] + delta)


def _advance(profile, s, now):
    timestamp(now)
    dt = now - s["time"]
    if dt < 0:
        raise ValueError("logical time cannot go backwards")
    for key, baseline in (("curiosity", profile.curiosity), ("energy", profile.energy)):
        s["drives"][key] = baseline + (s["drives"][key] - baseline) * 2 ** (-dt / 900)
    for key in AFFECT:
        s["affect"][key] *= 2 ** (-dt / 120)
    # Topic-local salience shares the affect time constant. The count stays
    # durable so repeated observations cannot regain novelty on a restart.
    for topic in s.get("topics", {}).values():
        topic["salience"] *= 2 ** (-dt / 120)
    for e in s["expectations"].values():
        if e["status"] == "pending" and now > e["end"]:
            e.update(status="expired", resolved_at=e["end"] + 1)
    s["time"] = now


def advance(profile, state, now):
    """Pure advance; repeat at the same time is a no-op."""
    timestamp(now)
    if state["entity_id"] != profile.entity_id:
        raise ValueError("entity mismatch")
    if now == state["time"]:
        return deepcopy(state)
    s = deepcopy(state)
    _advance(profile, s, now)
    s["revision"] += 1
    s["last_cause"] = "clock"
    return s


def belief_metrics(belief):
    """Beta(1,1) pseudo-counts. A correlated group has at most one unit of mass."""
    pos = neg = 0.0
    for group in belief["groups"].values():
        p, n = group["support"], group["oppose"]
        scale = max(1.0, p + n)
        pos += p / scale
        neg += n / scale
    a, b = 1 + pos, 1 + neg
    mass = pos + neg
    probability = a / (a + b)
    # A heuristic information gap: posterior spread plus conflicting evidence.
    spread = math.sqrt(a * b / ((a + b)**2 * (a + b + 1)))
    conflict = 2 * min(pos, neg) / mass if mass else 0.0
    return {"probability": probability, "mass": mass, "support": pos, "oppose": neg,
            "spread": spread, "conflict": conflict,
            "gap": clamp(spread / math.sqrt(1/12) * .75 + .25 * conflict)}


def _fields(data, required, optional=()):
    if not isinstance(data, dict) or not set(required) <= data.keys() or data.keys() - set(required) - set(optional):
        raise ValueError("invalid event fields")


def observe(profile, state, event):
    """Pure reducer. Events are trusted, privacy-filtered semantic inputs, not raw prompts."""
    _fields(event, ("id", "entity_id", "at", "kind", "data"))
    eid = identifier(event["id"])
    if event["entity_id"] != profile.entity_id or state["entity_id"] != profile.entity_id:
        raise ValueError("entity mismatch")
    timestamp(event["at"])
    digest = sha256(canonical(event).encode()).hexdigest()
    if eid in state["receipts"]:
        if state["receipts"][eid] != digest:
            raise ValueError("event ID reused with different payload")
        return deepcopy(state)
    s = deepcopy(state)
    _advance(profile, s, event["at"])
    d = event["data"]
    kind = event["kind"]
    if kind == "stimulus":
        _fields(d, ("topic", "novelty", "relevance"))
        topic = identifier(d["topic"])
        novelty, relevance = unit(d["novelty"]), unit(d["relevance"])
        item = s.setdefault("topics", {}).setdefault(topic, {"count": 0, "salience": 0.0})
        # Geometric habituation bounds total reward even with a burst of repeats.
        strength = novelty * relevance * 0.5 ** item["count"]
        item["count"] += 1
        item["salience"] = max(item["salience"], .8 * strength)
        s["drives"]["curiosity"] = clamp(s["drives"]["curiosity"] + .18 * strength)
        impulse(s, interest=.25 * strength, surprise=.12 * strength)
    elif kind == "evidence":
        _fields(d, ("topic", "source", "group", "supports", "quality"))
        topic = identifier(d["topic"])
        source = identifier(d["source"])
        group = identifier(d["group"])
        quality = unit(d["quality"])
        if type(d["supports"]) is not bool:
            raise ValueError("supports must be boolean")
        b = s["beliefs"].setdefault(topic, {"groups": {}, "evidence": []})
        before = belief_metrics(b)
        # Source cannot be relabeled into a new independence group.
        if any(x["source"] == source and x["group"] != group for x in b["evidence"]):
            raise ValueError("source independence group changed")
        g = b["groups"].setdefault(group, {"support": 0.0, "oppose": 0.0})
        polarity = "support" if d["supports"] else "oppose"
        g[polarity] = max(g[polarity], quality)
        b["evidence"].append({"id": eid, "at": event["at"], **d})
        after = belief_metrics(b)
        surprise = (1 - before["probability"] if d["supports"] else before["probability"])
        change = max(abs(after["probability"] - before["probability"]),
                     abs(after["mass"] - before["mass"]),
                     abs(after["conflict"] - before["conflict"]))
        # Correlated repeats have no novelty reward; contradiction may reopen inquiry.
        novelty = min(1.0, change) * quality
        learned = max(0.0, before["gap"] - after["gap"])
        s["drives"]["curiosity"] = clamp(s["drives"]["curiosity"] + .22 * novelty * surprise - .35 * learned)
        impulse(s, surprise=.35 * novelty * surprise, interest=.25 * novelty - .4 * learned,
                uncertainty=.4 * (after["gap"] - before["gap"]),
                satisfaction=.4 * learned)
        if change:
            item = s.setdefault("topics", {}).setdefault(topic, {"count": 0, "salience": 0.0})
            renewed = novelty * surprise if surprise > .65 else 0.0
            item["salience"] = clamp(item["salience"] * (1 - learned) + .6 * renewed)
    elif kind == "expect":
        _fields(d, ("id", "prediction", "start", "end", "confidence", "desirability", "importance"), ("goal_id",))
        key = identifier(d["id"])
        identifier(d["prediction"])
        if key in s["expectations"] or not s["time"] <= timestamp(d["start"]) <= timestamp(d["end"]):
            raise ValueError("duplicate or invalid expectation")
        for field in ("confidence", "desirability", "importance"):
            unit(d[field])
        if d.get("goal_id") is not None and d["goal_id"] not in s["goals"]:
            raise ValueError("unknown goal")
        s["expectations"][key] = {**d, "created": s["time"], "status": "pending"}
    elif kind == "resolve":
        _fields(d, ("id", "outcome"), ("covered",))
        if "covered" in d and type(d["covered"]) is not bool:
            raise ValueError("coverage must be boolean")
        if d["outcome"] == "contradicted" and d.get("covered") is not True:
            raise ValueError("contradiction requires explicit verified coverage")
        e = s["expectations"].get(identifier(d["id"]))
        outcome = d["outcome"]
        if not e or e["status"] != "pending" or outcome not in ("fulfilled", "contradicted", "cancelled"):
            raise ValueError("expectation not pending or invalid outcome")
        if outcome != "cancelled" and not e["start"] <= s["time"] <= e["end"]:
            raise ValueError("resolution outside observation window")
        e.update(status=outcome, resolved_at=s["time"])
        if "covered" in d:
            e["covered"] = d["covered"]
        if outcome != "cancelled":
            actual = float(outcome == "fulfilled")
            error = actual - e["confidence"]
            e["prediction_error"] = error
            valence = e["desirability"] if actual else 1 - e["desirability"]
            importance = e["importance"]
            impulse(s, surprise=.4 * abs(error) * importance,
                    satisfaction=.3 * valence * importance,
                    frustration=.3 * (1-valence) * importance)
    elif kind == "goal_started":
        _fields(d, ("goal_id",))
        key = identifier(d["goal_id"])
        g = s["goals"].get(key)
        # A host-confirmed start is a fact, not permission to dispatch.
        if s.get("stopped", False) or g is None or g["progress"] >= 1:
            raise ValueError("cannot start blocked or completed goal")
        s["active_goal_id"] = key
    elif kind == "stop":
        _fields(d, ())
        s["stopped"] = True
        s["active_goal_id"] = None
    elif kind == "resume":
        _fields(d, ())
        # Only an explicit host-confirmed signal clears the durable latch.
        s["stopped"] = False
    elif kind == "progress":
        _fields(d, ("goal_id", "progress"))
        g = s["goals"].get(identifier(d["goal_id"]))
        if g is None:
            raise ValueError("unknown goal")
        value = unit(d["progress"])
        change = value - g["progress"]
        g["progress"] = value
        if value >= 1 and s.get("active_goal_id") == d["goal_id"]:
            s["active_goal_id"] = None
        s["drives"]["energy"] = clamp(s["drives"]["energy"] - .1 * abs(change) * g["cost"])
        impulse(s, satisfaction=.35 * max(0, change), frustration=.35 * max(0, -change))
    else:
        raise ValueError("unknown observation kind")
    s["receipts"][eid] = digest
    s["revision"] += 1
    s["last_cause"] = eid
    return s


def anticipation(state):
    """Derived from the clock, not a per-tick impulse."""
    result = {}
    for key, e in state["expectations"].items():
        if e["status"] != "pending":
            continue
        proximity = clamp((state["time"] - e["created"]) / max(1, e["start"] - e["created"]))
        if state["time"] >= e["start"]:
            proximity = 1.0
        weight = proximity * e["importance"]
        p, desirability = e["confidence"], e["desirability"]
        result[key] = {"excitement": weight * p * desirability,
                       "caution": weight * p * (1-desirability),
                       "curiosity": weight * 4*p*(1-p)}
    return result


def rank(state, governance: Governance):
    """Return ranked proposals only. No dispatch. Fail closed on missing host grants."""
    pending = anticipation(state)
    rows = []
    for key, g in state["goals"].items():
        reason = []
        if governance.stop or state.get("stopped", False): reason.append("stop")
        if not governance.safety_clear: reason.append("safety")
        if not governance.privacy_clear: reason.append("privacy")
        if not governance.wellbeing_clear: reason.append("wellbeing")
        if g["capability"] not in governance.allowed: reason.append("capability")
        if g["capability"] not in {"investigate", "routine", "prepare"}:
            reason.append("unsupported_capability")
        if g["progress"] >= 1: reason.append("complete")
        topic = g["topic"]
        gap = belief_metrics(state["beliefs"].get(topic, {"groups": {}}))["gap"] if topic else 0.0
        linked = [v for eid, v in pending.items() if state["expectations"][eid].get("goal_id") == key]
        components = {
            "base": g["priority"], "remaining": -.2 * g["progress"],
            "cost": -g["cost"] * (1 + .3 * (1 - state["drives"]["energy"])), "information": .65 * gap * g["relevance"] * state["drives"]["curiosity"],
            "affect": (.25 * state["affect"]["interest"] + .15 * state["affect"]["surprise"]
                       + .12 * state["affect"]["uncertainty"] - .08 * state["affect"]["frustration"])
                      * gap * g["relevance"],
            "novelty": .20 * state.get("topics", {}).get(topic, {}).get("salience", 0.0) * g["relevance"],
            "anticipation": .3 * max((v["excitement"] + .5*v["curiosity"] for v in linked), default=0),
            "caution": -.2 * max((v["caution"] for v in linked), default=0),
        }
        rows.append({"goal_id": key, "capability": g["capability"], "score": sum(components.values()),
                     "components": components, "eligible": not reason, "reasons": reason,
                     "entity_id": state["entity_id"], "revision": state["revision"],
                     "cause": state["last_cause"]})
    active = state.get("active_goal_id")
    incumbent = any(r["goal_id"] == active and r["eligible"] and r["score"] > 0 for r in rows)
    for row in rows:
        row["components"]["switching"] = -.08 if incumbent and row["goal_id"] != active else 0.0
        row["score"] += row["components"]["switching"]
    return sorted(rows, key=lambda r: (not r["eligible"], -r["score"], r["goal_id"]))
