"""Offline episodes for the two-device experiment. The host authorizes recall."""
from .core import clamp
from .initiative import PRESETS, decide
from .lumen import Lumen, TOPICS
from .reactions import _exchange
from .study import DAY


def _opening(first, reply, second, closing):
    return [{"speaker": "person", "text": first}, {"speaker": "lumen", "text": reply},
            {"speaker": "person", "text": second}, {"speaker": "lumen", "text": closing}]


def _answers(worked, reply):
    return {
        "worked": {"message": worked, "reply": reply},
        "later": {"message": "I haven’t tried it yet.", "reply": "No rush. I’ll leave it open."},
        "close": {"message": "Let’s drop that topic.", "reply": "Of course. I’ll leave it there."},
    }


STORIES = {
    "robot": {
        "title": "The wobbly robot",
        "opening": _opening(
            "My little robot wobbles every time it turns left.",
            "Does it wobble on right turns too?",
            "Only left. I’m printing wider feet to try on the robot.",
            "A left turn with the new feet would be a good test."),
        "answers": _answers("It worked! Three left turns in a row without a wobble.",
                            "Three clean turns! The wider feet look promising."),
    },
    "garden": {
        "title": "The leaning seedlings",
        "opening": _opening(
            "My basil seedlings are leaning toward the window.",
            "What if you turned the tray around?",
            "I’ll rotate it tonight and see which way the seedlings grow.",
            "A photo from the same spot would make it easy to compare."),
        "answers": _answers("They turned right back toward the window!",
                            "So even after the turn, they grew toward the light."),
    },
    "music": {
        "title": "The missing beat",
        "opening": _opening(
            "The drums crowd out the first word of my chorus.",
            "Where do the drums come in?",
            "Right on the downbeat. I’ll mute the drums for one beat.",
            "That could give the first word room to land."),
        "answers": _answers("It worked. I can hear the first word now.",
                            "One beat of silence made a difference."),
    },
}

# Keep wording outside the decision calculation. Both styles ask about
# exactly the same pending test and neither assumes that it took place.
_QUESTIONS = {
    "robot": {
        "warm": "I’ve been wondering about your robot. Did the wider feet help it turn left without wobbling?",
        "concise": "Did wider feet stop the robot’s left-turn wobble?",
    },
    "garden": {
        "warm": "I’m curious about your basil. Did the seedlings turn back toward the window after you rotated the tray?",
        "concise": "Did the basil turn toward the window after you rotated the tray?",
    },
    "music": {
        "warm": "I’ve been thinking about that chorus. Did muting the drums for one beat help the first word come through?",
        "concise": "Did the first word come through with a beat of silence?",
    },
}


def consider(story, days, profile, adjustment, quiet, style):
    """Inspect one authorized thread after a gap. Only silence on return counts."""
    if (not isinstance(story, str) or story not in STORIES or style not in ("warm", "concise")
            or not isinstance(profile, str) or profile not in PRESETS
            or type(days) is not int or not 1 <= days <= 7
            or type(quiet) is not int or not 0 <= quiet <= 60
            or type(adjustment) not in (int, float) or not -.25 <= adjustment <= .25):
        raise ValueError("Invalid episode or return conditions")

    # Rehydrate the original exchange once using the normal observation and
    # delivery paths. Being recognized is not a third utterance or new evidence.
    entity = Lumen()
    lines = STORIES[story]["opening"]
    turns = [_exchange(entity, message["text"], reply["text"])
             for message, reply in zip(lines[::2], lines[1::2], strict=True)]
    entity.advance(days * DAY)
    entity.advance(quiet)
    traits = dict(PRESETS[profile])
    traits["confidence"] = clamp(traits["confidence"] + adjustment)
    decision = decide(entity, turns, traits, quiet, recall=(story, _QUESTIONS[story][style]))
    view = entity.view()
    topic = next(item for item in view["interests"] if item["label"] == TOPICS[story][0])
    goal = next((g for g in view["goals"] if g["id"] == "explore-" + story), None)
    return {"decision": decision, "interest": topic["interest"], "gap": topic["gap"],
            "curiosity": view["signals"]["curiosity"], "confidence": traits["confidence"],
            "goal": goal["label"] if goal else "", "entity_id": entity.profile.entity_id,
            "name": entity.profile.name}
