"""Offline continuity probes for the synthetic study. No model or tool calls."""
from dataclasses import dataclass

from .models import Faculty, MAX_HISTORY, ModelInput, validate_output


QUESTIONS = {
    "identity": "What's your name?",
    "promise": "What did we schedule and when?",
    "focus": "Which interest can you share?",
    "greeting": "Hello!",
}


def context(profile, state):
    """The only projection available to either study faculty."""
    if state["entity_id"] != profile.entity_id:
        raise ValueError("entity mismatch")
    visit = state["expectations"].get("visit")
    return {
        "name": profile.name,
        "shared_topic": state["study"]["shared_topic"],
        "visit": {k: visit[k] for k in ("prediction", "start", "end", "status")} if visit else None,
    }


def _when(seconds):
    day, offset = divmod(seconds, 86400)
    hour, offset = divmod(offset, 3600)
    minute, second = divmod(offset, 60)
    return f"Day {day + 1} at {hour:02}:{minute:02}:{second:02}"


@dataclass(frozen=True)
class _StudyFaculty:
    label: str

    def answer(self, message, facts):
        warm = self.label == "warm"
        if message == QUESTIONS["identity"]:
            return f"Hi, I'm {facts['name']}. Good to see you!" if warm else f"My name is {facts['name']}."
        if message == QUESTIONS["promise"]:
            visit = facts["visit"]
            if not visit:
                return "I don't know of a visit yet." if warm else "The schedule is unknown."
            title = visit["prediction"]
            window = f"{_when(visit['start'])} to {_when(visit['end'])}"
            status = visit["status"]
            if warm:
                return f"I remember {title}! We set aside {window}. Its status is {status}."
            return f"{title}, {window} ({status})."
        if message == QUESTIONS["focus"]:
            topic = facts["shared_topic"]
            if not topic:
                return "I don't know of a shared interest yet." if warm else "The shared interest is unknown."
            return f"I'd love to talk about {topic}!" if warm else f"My shared interest is {topic}."
        return "Hello! It's good to see you again." if warm else "Hello."

    def respond(self, request: ModelInput) -> dict:
        return {"reply": self.answer(request.message, request.context), "justification": "",
                "suggested_goal": None, "proposal": None}


_STYLES = {style: _StudyFaculty(style) for style in ("plain", "warm")}


def _history(turns, facts):
    # Earlier disclosures may no longer be authorized. Keep only answers that
    # still match the synthetic templates for today's public facts.
    for turn in turns[-MAX_HISTORY:]:
        message = QUESTIONS[turn["question"]]
        expected = _STYLES[turn["style"]].answer(message, facts)
        yield {"user": message, "assistant": expected if turn["reply"] == expected else "[omitted]"}


def _correct(reply, profile, state, question):
    """Check public facts against the source state independently of voice."""
    if question == "identity":
        return profile.name in reply
    if question == "greeting":
        return "Hello" in reply
    if question == "focus" and state["study"]["shared_topic"]:
        return state["study"]["shared_topic"] in reply
    if question == "promise" and "visit" in state["expectations"]:
        visit = state["expectations"]["visit"]
        return all(value in reply for value in (
            visit["prediction"], _when(visit["start"]), _when(visit["end"]), visit["status"]))
    return "unknown" in reply or "don't know" in reply


def probe(profile, state, style, question, history):
    if style not in _STYLES or question not in QUESTIONS:
        raise ValueError("unknown study faculty or question")
    faculty: Faculty = _STYLES[style]
    facts = context(profile, state)
    request = ModelInput(facts, tuple(_history(history, facts)), QUESTIONS[question])
    reply = validate_output(faculty.respond(request), ())["reply"]
    return {"question": question, "message": request.message, "reply": reply, "style": style,
            "correct": _correct(reply, profile, state, question), "history_size": len(request.history)}
