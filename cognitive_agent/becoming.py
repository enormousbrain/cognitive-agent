"""Bounded, model-free reflection at a conversation boundary.

Only the approved preset can cross relationships. A new timbre is tried
against an internal target before it can become a durable preference.
Neither trial nor adoption requires a real audio device or a model call.
"""
from dataclasses import asdict, dataclass, field
from math import isfinite

from .core import clamp, timestamp, unit
from .lumen import TOPICS
from .study import DAY


# Anchors on an experimental expression scale, not objective acoustic ratings.
# Each available rendering is scored against the same target in every run.
VOICES = {"Velvet": (.50, 1.30), "Giant": (.16, 1.08), "Moth": (.84, 1.48)}
DEFAULT = "Velvet"
REQUIRED = 3
MEMORY_DAYS = 14
LABELS = {topic[0] for topic in TOPICS.values()}


def preset(value):
    if not isinstance(value, str) or value not in VOICES:
        raise ValueError("Unknown voice")
    return value


def style(value):
    return "measured" if value < .34 else "animated" if value > .66 else "balanced"


@dataclass
class Trace:
    at: int
    topic: str
    strength: float

    def salience(self, now):
        return self.strength * 2 ** (-(now - self.at) / (7 * DAY))


@dataclass
class Development:
    """Private to one relationship. No transcript or device configuration."""
    at: int | None = None
    temperament: float = .50
    prior: float = .50
    terms: dict = field(default_factory=dict)
    memories: list[Trace] = field(default_factory=list)
    retained: str | None = None
    listener: str | None = None
    candidate: str | None = None
    count: int = 0
    decision: str = "start"

    def snapshot(self):
        return {"version": 1, **asdict(self)}

    @classmethod
    def restore(cls, record, now):
        if record is None:
            return cls()
        if (not isinstance(record, dict) or set(record) != set(cls().snapshot())
                or type(record["version"]) is not int or record["version"] != 1):
            raise ValueError("Invalid development checkpoint")
        try:
            state = cls(**{k: v for k, v in record.items() if k != "version"})
            if not isinstance(state.memories, list) or len(state.memories) > MEMORY_DAYS:
                raise ValueError("Invalid trace count")
            state.memories = [Trace(**t) for t in state.memories]
            if state.at is not None and timestamp(state.at) > now:
                raise ValueError("Future reflection")
            for trace in state.memories:
                unit(trace.strength)
                if (state.at is None or timestamp(trace.at) > state.at or trace.topic not in LABELS):
                    raise ValueError("Invalid memory")
            unit(state.temperament)
            unit(state.prior)
            for name in (state.listener, state.candidate):
                if name is not None:
                    preset(name)
            if (type(state.count) is not int or not 0 <= state.count < REQUIRED
                    or (state.candidate is None) != (state.count == 0)
                    or state.retained not in LABELS | {None}
                    or state.decision not in ("start", "keep", "try", "adopt", "release", "observe")
                    or not isinstance(state.terms, dict)
                    or not state.terms.keys() <= {"curiosity", "interest", "caution", "conflict", "excitement"}
                    or not all(type(v) in (int, float) and isfinite(v) and abs(v) <= 1
                               for v in state.terms.values())):
                raise ValueError("Invalid self assessment")
        except (TypeError, OverflowError) as error:
            raise ValueError("Invalid development checkpoint") from error
        return state

    def expire(self, now):
        self.memories = [m for m in self.memories if now - m.at < MEMORY_DAYS * DAY]
        if self.at is not None and now - self.at >= 7 * DAY:
            self.candidate, self.count, self.retained = None, 0, None
            self.decision = "observe"
            self.terms = {}

    def _scores(self):
        # Weak accommodation can break a close call. A listener cannot veto
        # the preferred voice or provide evidence about an unrelated topic.
        return {name: round(1 - abs(self.temperament - anchor) +
                            (.045 if self.listener == name else 0), 4)
                for name, (anchor, _) in VOICES.items()}

    def reflect(self, conversation, preferred, capabilities):
        """At most one sample per elapsed day, after a complete topical turn."""
        now = conversation.state["time"]
        if self.at is not None and now - self.at < DAY:
            return preferred
        if conversation.mode not in ("notice", "support", "challenge"):
            return preferred
        view = conversation.view()
        topic = TOPICS[conversation.focus][0]
        item = next(i for i in view["interests"] if i["label"] == topic)
        s = view["signals"]
        self.expire(now)
        self.at = now
        # Retain significant categories, never the conversation or its author.
        # Repetition can develop a taste, but cannot corroborate a factual claim.
        relevance = .55 * item["interest"] + s["surprise"] + s["caution"] + .2 * item["conflict"]
        self.retained = topic if relevance >= .29 else None
        if self.retained:
            self.memories.append(Trace(now, topic, round(clamp(relevance), 5)))

        # Two competing motives: enthusiasm for open questions and a wish
        # to slow down in the face of uncertainty. No topic-to-voice mapping.
        self.terms = {
            "curiosity": round(.6 * (s["curiosity"] - conversation.profile.curiosity), 5),
            "interest": round(.44 * item["interest"] * item["gap"], 5),
            "excitement": round(.16 * s["excitement"], 5),
            "caution": round(-s["caution"], 5),
            "conflict": round(-.67 * item["conflict"], 5),
        }
        target = clamp(.50 + sum(self.terms.values()))
        self.prior = self.temperament
        self.temperament = round(.65 * self.prior + .35 * target, 5)
        if "try-voice" not in capabilities:
            self.candidate, self.count, self.decision = None, 0, "observe"
            return preferred

        scores = self._scores()
        best = max(scores, key=scores.get)
        # Switching has a cost. Do not chase tiny variations or reward replay.
        if scores[best] - scores[preferred] < .065:
            self.decision = "release" if self.candidate else "keep"
            self.candidate, self.count = None, 0
            return preferred
        wins = self.count + 1 if self.candidate == best else 1
        if wins >= REQUIRED and "adopt-voice" in capabilities:
            self.candidate, self.count, self.decision = None, 0, "adopt"
            return best
        self.candidate, self.count, self.decision = best, min(wins, REQUIRED - 1), "try"
        return preferred

    def voice(self, preferred, capabilities):
        """The entire projection for an audio adapter. No observer or memory."""
        if "try-voice" not in capabilities:
            chosen = DEFAULT
            rate = VOICES[DEFAULT][1]
        else:
            chosen = self.candidate or preferred
            anchor, rate = VOICES[chosen]
            if self.at is not None:
                # Pace can drift a little before the more costly timbre change.
                rate += max(-.08, min(.08, .38 * (self.temperament - anchor)))
        return {"preset": chosen, "rate": round(rate, 2), "delivery": "neutral"}

    def sense(self, view, preferred, capabilities):
        """Detached private inspection. Nothing here enters the speaking prompt."""
        now = view["time"]
        themes = {}
        for trace in self.memories:
            topic = themes.setdefault(trace.topic, {"topic": trace.topic, "days": 0, "weight": 0.})
            topic["days"] += 1
            topic["weight"] = round(topic["weight"] + trace.salience(now), 5)
        ranked = sorted(themes.values(), key=lambda t: (-t["weight"], t["topic"]))
        affinity = next((t["topic"] for t in ranked if t["days"] >= 3 and t["weight"] >= .55), None)
        focus = next((i for i in view["interests"] if i["label"] == affinity), None)
        perceived = style(self.temperament)
        target = clamp(.50 + sum(self.terms.values())) if self.terms else self.temperament
        aim = {"measured": "I want to take my time and check what I know.",
               "animated": "I want to follow new ideas and share the excitement.",
               "balanced": "I want to leave room to listen as well as ask."}[style(target)]
        disposition = {"measured": "I like to think things through.",
                       "animated": "I like to think out loud.",
                       "balanced": "I’m still finding my voice."}[perceived]
        portrait = disposition + (" I keep coming back to " + affinity.lower() + "." if affinity else "")
        if focus and focus["status"] == "open":
            portrait += " " + focus["question"]
        else:
            portrait += " " + aim
        return {"at": self.at, "signals": dict(view["signals"]), "confidence": view["confidence"],
                "style": perceived, "prior": self.prior, "temperament": self.temperament,
                "target": round(target, 5), "aspiration": aim, "portrait": portrait, "affinity": affinity,
                "memories": ranked, "retained": self.retained, "terms": self.terms.copy(),
                "voice": self.voice(preferred, capabilities), "preferred": preferred,
                "listener": self.listener, "scores": self._scores(), "trial": self.candidate,
                "count": self.count, "required": REQUIRED, "decision": self.decision}
