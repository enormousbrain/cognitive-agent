"""Conversation-driven Lumen. The host owns time, transcripts, models and I/O."""
from dataclasses import asdict
import re

from .core import Goal, advance, anticipation, clamp, impulse, initial_state, rank
from .models import text_field
from .study import DAY, GOV, INTERVAL, interest_at, metrics, new_study, observe_at, reflect

# The offline recognizer keeps only bounded categories, never arbitrary names or
# phrases. The question is for the observer. Public replies use separate text.
TOPICS = {
    "robot": ("Robotics", r"robots?|robotics|servos?|motors?|walking|wheels?",
              "How does the robot learn to balance?", "How does it know when it's about to fall?"),
    "music": ("Music", r"music|beats?|songs?|rhythms?|melod(?:y|ies)|guitar|piano|drums?",
              "What makes a rhythm memorable?", "What surprised you most about the sound?"),
    "sky": ("Astronomy", r"stars?|sky|planets?|moon|telescope|astronomy",
            "Which changes in the sky repeat?", "What did you notice in the sky?"),
    "garden": ("Nature", r"trees?|plants?|garden|seedlings?|flowers?|growing",
               "What conditions help living things grow?", "What changed as it grew?"),
    "making": ("Making", r"built|building|made|making|designed|invented|prototype",
               "What makes a design work?", "What did you have to figure out first?"),
    "ideas": ("New ideas", r"new|discovered|surprising|discovery|idea|noticed|found",
              "What could explain the observation?", "What part caught you by surprise?"),
}

# Only explicit first-person plans can create a short-lived expectation.
PLAN = re.compile(
    r"\b(?:i'll|i will|i'm going to) (?:be back|come back|return|show you|tell you|"
    r"check in|follow up|update you)\b[^.!?]{0,60}?\bin (a|one|two|five|ten|\d{1,3}) "
    r"(seconds?|minutes?|hours?)\b")
CHALLENGE = r"\b(?:fell over|didn't work|did not work|failed|disproved|contradict(?:s|ed)|was wrong|not true)\b"
SUPPORT = r"\b(?:took (?:its |the )?first steps?|it worked|it succeeded|it walks|it walked|confirmed|supports? it)\b"


def interpret(text, previous):
    """Return a small semantic event. Ambiguous conversation is not evidence."""
    s = " ".join(text.lower().replace("’", "'").split())
    if re.search(r"\b(?:your name|who are you|call you|rename you|you're called)\b", s):
        return "identity", None
    if re.search(r"\b(?:how (?:are|do) you feel|how are you|your mood|what are you feeling)\b", s):
        return "mood", None
    if re.search(r"\b(?:cancel|forget) (?:our |the |that )?(?:follow[ -]?up|plan|update|visit)\b", s):
        return "cancel", None
    if re.search(r"\b(?:when|what) (?:did (?:we|i) (?:plan|promise|schedule)|is (?:the |our )?follow[ -]?up)", s):
        return "recall", None
    if re.match(r"(?:i'm back|i am back|as promised|here's (?:my |the )?update)\b", s):
        return "return", None
    plan = PLAN.search(s)
    if plan and "?" not in s and not re.search(r"\b(?:if|might|maybe)\b", s):
        amount, unit = plan.groups()
        n = int(amount) if amount.isdigit() else {"a": 1, "one": 1, "two": 2, "five": 5, "ten": 10}[amount]
        delay = n * {"s": 1, "m": 60, "h": 3600}[unit[0]]
        if 0 < delay <= 7 * DAY:
            return "plan", delay

    key = next((k for k, (_, pattern, _, _) in TOPICS.items()
                if re.search(r"\b(?:" + pattern + r")\b", s)), None)
    if (key or previous) and "?" not in s:
        if re.search(CHALLENGE, s):
            return "challenge", key or previous
        if re.search(SUPPORT, s) and not re.search(r"\b(?:not|never|\w+n't)\b", s):
            return "support", key or previous
    if key:
        return "notice", key
    if re.match(r"(?:hi|hello|hey|good morning)\b", s):
        return "greeting", None
    return "listen", None


class Lumen:
    """One session. Each committed turn has at most one input and one delivery."""

    def __init__(self, *, classify=interpret):
        self._classify = classify
        self.profile, _ = new_study("balanced")
        self.state = initial_state(self.profile, 0)
        self.state["study"] = {"topics": {}, "reflections": []}
        self.turn = 0
        self.mode = "listen"
        self.focus = None
        self.focus_at = 0
        self.awaiting = False
        self.cause = "Ready for a conversation"
        self._goals()

    def _goals(self):
        s = self.state
        goals = [Goal("listen", "routine", .38)]
        if s["expectations"].get("follow-up", {}).get("status") == "pending":
            goals.append(Goal("prepare", "prepare", .31))
        for key, item in s["study"]["topics"].items():
            value = interest_at(item, s["time"])
            if item["status"] == "open":
                goals.append(Goal("explore-" + key, "investigate", .17 + .31 * value,
                                  key, relevance=min(1., 1.4 * value), cost=.025))
            elif item["status"] == "interested" and key == self.focus:
                goals.append(Goal("clarify", "investigate", .16, key, relevance=.78, cost=.025))
        s["goals"] = {g.id: {**asdict(g), "progress": 0.} for g in goals}

    def _reflect(self):
        self._goals()
        reflect(self.profile, self.state)
        self._goals()

    def advance(self, seconds):
        if type(seconds) is not int or not 0 <= seconds <= 7 * DAY:
            raise ValueError("Expected up to seven days of logical seconds")
        if not seconds:
            return
        end = self.state["time"] + seconds
        previous = self._follow_up()
        count = len(self.state["study"]["reflections"])
        # Same midnight/noon attention budget as the longitudinal study.
        boundary = (self.state["time"] // INTERVAL + 1) * INTERVAL
        while boundary <= end:
            self.state = advance(self.profile, self.state, boundary)
            self._reflect()
            boundary += INTERVAL
        self.state = advance(self.profile, self.state, end)
        self._goals()
        if len(self.state["study"]["reflections"]) > count:
            self.cause = "Quiet time changed an interest"
        if previous and previous["status"] == "pending":
            if self._follow_up()["status"] == "expired":
                self.cause = "The follow-up window passed without an observation"
            elif end - seconds < previous["start"] <= end:
                self.cause = "The follow-up window opened"

    def _follow_up(self):
        e = self.state["expectations"].get("follow-up")
        return {key: e[key] for key in ("status", "start", "end")} if e else None

    def _observe(self, kind, **data):
        self.state = observe_at(self.profile, self.state, self.turn, kind, **data)

    def hear(self, text):
        """Consume one final transcript only. Partial text and playback are not inputs."""
        text_field(text)
        if self.state["stopped"]:
            raise ValueError("Expected a conversation turn in an active session")
        self.turn += 1
        self.awaiting = True
        # Pronouns in a report may refer to the recent topic, never an old one.
        recent = self.focus if self.state["time"] - self.focus_at <= 1800 else None
        self.mode, value = self._classify(text, recent)
        mode = self.mode
        e, now = self._follow_up(), self.state["time"]
        pending = e and e["status"] == "pending"
        if mode == "plan" and not pending:
            # Keep one commitment in the lab. A later commitment can replace a closed one.
            self.state["expectations"].pop("follow-up", None)
            self.state["goals"]["prepare"] = {**asdict(Goal("prepare", "prepare", .31)), "progress": 0.}
            self._observe("expect", id="follow-up", goal_id="prepare", prediction="A possible update",
                          start=now + value, end=now + value + 120,
                          confidence=.8, desirability=.9, importance=1.)
            self.cause = "Heard a possible follow-up time"
        elif pending and (mode == "cancel" or (mode == "return" and e["start"] <= now <= e["end"])):
            self._observe("resolve", id="follow-up", outcome="cancelled" if mode == "cancel" else "fulfilled")
            self.cause = "Follow-up cancelled" if mode == "cancel" else "Heard a return during the expected window"
        elif mode in ("support", "challenge", "notice"):
            self.focus, self.focus_at = value, now
            label = TOPICS[value][0]
            before = metrics(self.state, value)
            if mode == "notice":
                self._observe("stimulus", topic=value, novelty=1., relevance=1.)
                self.cause = label + " came up in conversation"
            else:
                # All statements come from one unverified source, even across repeats.
                self._observe("evidence", topic=value, group="speaker", source="speaker",
                              quality=.35, supports=mode == "support")
                self.cause = label + (" · contrary report" if mode == "challenge" else " · supporting report")
            if mode == "notice" or before != metrics(self.state, value):
                if mode == "challenge":
                    impulse(self.state, caution=.18)
                item = self.state["study"]["topics"].setdefault(value, {
                    "interest": 0., "as_of": now, "last_credit": None, "status": "noticed",
                    "sources": [], "origin": [], "follow_up": None,
                })
                item["pending"] = self.turn
                # One bounded consolidation per relevant turn, no new evidence.
                self._reflect()
            else:
                self.cause = "Repeated report from the same speaker"
        else:
            self._observe("stimulus", topic="conversation", novelty=.25, relevance=.5)
            self.cause = "Heard a conversational turn"
        self._goals()

    def begin_initiative(self):
        """Open an authorized delivery without fabricating a speaker observation."""
        if self.awaiting or self.state["stopped"]:
            raise ValueError("Cannot initiate during another delivery")
        self.awaiting = True
        self.cause = "Lumen chose to ask a follow-up during a pause"

    def delivered(self, text, interrupted):
        """A delivery is an observation about the interaction, never evidence about the world."""
        if not isinstance(text, str) or type(interrupted) is not bool:
            raise ValueError("Invalid delivery")
        if not self.awaiting:
            return
        self.awaiting = False
        # Count only delivered words. No raw output is saved in cognitive state.
        effort = .0005 * min(40, len(text.split()))
        self.state["drives"]["energy"] = clamp(self.state["drives"]["energy"] - effort)
        if interrupted:
            impulse(self.state, caution=.20)
            self.cause = "Interrupted during delivery" if text.strip() else "Reply cancelled before delivery"
        elif text.strip():
            impulse(self.state, satisfaction=.035)
        self.state["revision"] += 1
        self.state["last_cause"] = "interrupted" if interrupted else "delivery"

    def _policy(self):
        rows = rank(self.state, GOV)
        selected = next((r["goal_id"] for r in rows if r["eligible"] and r["score"] > 0), None)
        anticipation_now = anticipation(self.state).get("follow-up", {})
        signals = {**self.state["drives"], **self.state["affect"]}
        for key in ("excitement", "caution"):
            signals[key] = clamp(signals[key] + anticipation_now.get(key, 0.))
        if signals["caution"] >= .15:
            delivery = "cautious"
        elif signals["excitement"] > .45:
            delivery = "excited"
        elif signals["curiosity"] > .57:
            delivery = "curious"
        elif signals["satisfaction"] > .025 or self.mode in ("identity", "greeting", "return"):
            delivery = "warm"
        else:
            delivery = "neutral"
        intent = {
            "identity": "Introduce myself", "mood": "Describe my mood", "greeting": "Greet the speaker",
            "plan": "Acknowledge a possible follow-up", "cancel": "Check for a cancellation",
            "return": "Welcome the speaker back", "recall": "Recall a follow-up",
            "challenge": "Check the reported setback", "support": "Ask about the reported result",
        }.get(self.mode)
        if not intent:
            if selected == "prepare":
                intent = "Check on the upcoming follow-up"
            elif selected and selected.startswith(("explore-", "clarify")):
                intent = "Ask a relevant follow-up question"
            else:
                intent = "Listen and respond"
        return rows, selected, signals, intent, delivery

    def context(self):
        """Explicit speech projection. No introspection, raw text or private topics."""
        _, _, _, intent, delivery = self._policy()
        return {"name": self.profile.name, "time": self.state["time"], "intent": intent,
                "delivery": delivery, "follow_up": self._follow_up()}

    def view(self):
        rows, selected, signals, intent, delivery = self._policy()
        goals = []
        for r in rows:
            key = r["goal_id"]
            label = {"listen": "Listen and respond", "prepare": "Prepare for the update",
                     "clarify": "Ask about the discovery"}.get(key)
            if not label:
                label = "Explore " + TOPICS[self.state["goals"][key]["topic"]][0].lower()
            goals.append({"id": key, "label": label, "eligible": r["eligible"], "score": r["score"],
                          "terms": dict(r["components"])})
        interests = []
        for key, topic in self.state["study"]["topics"].items():
            belief = metrics(self.state, key)
            interests.append({"label": TOPICS[key][0], "question": TOPICS[key][2],
                              "interest": interest_at(topic, self.state["time"]), "status": topic["status"],
                              "mass": belief["mass"], "belief": belief["probability"],
                              "gap": belief["gap"], "conflict": belief["conflict"]})
        actions = {"consider": "Considered", "formed": "Formed a goal", "revisited": "Revisited",
                   "settled": "Settled", "faded": "Let go", "reopened": "Reopened", "review": "Planned a follow-up"}
        reflections = [{"at": r["at"], "label": actions[r["action"]] + " · " + TOPICS[r["topic"]][0] +
                        (" · " + r["plan"] if r["plan"] else "")} for r in self.state["study"]["reflections"][-12:]]
        e = self._follow_up()
        return {**self.context(), "revision": self.state["revision"], "signals": signals,
                "goals": goals, "selected": selected,
                "interests": sorted(interests, key=lambda i: -i["interest"]),
                "expectations": [{"label": "Possible follow-up", **e}] if e else [],
                "reflections": reflections, "cause": self.cause}

    def reply(self):
        """A small offline faculty for experiments without a configured model."""
        view = self.context()
        e, now = view["follow_up"], view["time"]
        if self.mode == "identity":
            return "I'm Lumen. You can change my voice and I'll still be Lumen."
        if self.mode == "mood":
            return {"neutral": "I'm feeling calm and ready to listen.",
                    "warm": "I'm feeling content. I like hearing how things turn out.",
                    "curious": "I'm curious. I have more questions than answers right now.",
                    "excited": "I'm excited about the update you mentioned!",
                    "cautious": "I'm feeling cautious. I'd like to check my assumptions."}[view["delivery"]]
        if self.mode == "return":
            return ("Welcome back! Just in time. What happened?" if e and e["status"] == "fulfilled"
                    else "Welcome back! How did it go?")
        if self.mode in ("plan", "recall", "cancel") or view["intent"] == "Check on the upcoming follow-up":
            if not e:
                return "I don't have a follow-up scheduled."
            if e["status"] != "pending":
                return {"expired": "The time passed, and I don't know what happened.",
                        "cancelled": "The follow-up is cancelled.",
                        "fulfilled": "You came back during the time we discussed."}[e["status"]]
            delta = e["start"] - now
            if delta <= 0:
                return "It's about time for that update. How did it go?"
            amount, unit = (delta // 60, "minute") if delta % 60 == 0 else (delta, "second")
            return f"I'll look forward to an update in {amount} {unit}{'' if amount == 1 else 's'}."
        if self.mode == "challenge":
            return "That changes the picture. What happened just before it went wrong?"
        if self.mode == "support":
            return "That sounds promising. Does it happen again under the same conditions?"
        if self.mode == "notice" and view["intent"] == "Ask a relevant follow-up question":
            return TOPICS[self.focus][3]
        if self.mode == "greeting":
            return "Hi, I'm Lumen. What have you been exploring?"
        if view["delivery"] == "cautious":
            return "Let's slow down. What would you like me to focus on?"
        if view["delivery"] == "curious":
            return "I'm curious about that. What changed your mind?"
        return "I'm listening. What would you like to explore together?"
