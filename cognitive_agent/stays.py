"""What Stays With Me. A synthetic, stateless comparison using the private policy."""
from dataclasses import replace
import json

from . import personal, retention
from .core import Profile
from .models import exact
from .registry import Member, Registry, Settings
from .study import DAY

STORIES = {
    "stage": (
        "I’m testing wider feet on my robot. I’m recording a new rhythm on guitar.",
        ("I like walking robots.", "I built a robot with tiny feet.", "I designed a new servo mount."),
        ("I like guitar music.", "I recorded a song for two guitars.", "I wrote a rhythm for the drums."),
    ),
    "garden": (
        "I’m planting a garden of blue flowers. I’m building a telescope to watch the moon.",
        ("I like wild flowers.", "I designed a garden of seedlings.", "I love growing new plants."),
        ("I like astronomy.", "I found a bright planet.", "I built a map of the moon."),
    ),
}
UNRELATED = ("I like making paper models.", "I built a small kite.", "I designed a paper lantern.")
CHAT = ("Hello again.", "Good morning.", "That sounds good.", "Thanks for listening.")
MODELS = {"gemini": "Gemini Flash Lite", "openai": "GPT-4.1 mini"}


def _encounter(member, now, message, conversation=None):
    if conversation is None:
        conversation = personal.entity(member.memory, now, profile=member.profile)
    conversation.hear(message)
    # The models are bindings only. An identical receipt removes wording
    # and network latency as confounds. No synthesized text counts as evidence.
    member.memory = personal.record(member.memory, now, message, "Thanks.", False)
    row = member.memory["entries"][-1]
    member.retention, choices = retention.consider(member.retention, row, conversation.view())
    conversation.delivered(row["reply"], False)
    member.trim()
    return choices


def _stage(member, now):
    return dict(retention.inspect(member.retention, now), count=len(member.memory["entries"]))


def _run(index, history, story, days, quiet):
    name = ("Sol", "Nova")[index]
    registry = Registry()
    profile = Profile(f"{index+1:032x}", name)
    member = Member(profile, Settings(model=("gemini", "openai")[index]), retention=retention.empty())
    registry.members[profile.entity_id] = member
    registry.select(profile.entity_id)
    for n, message in enumerate(history, 1):
        _encounter(member, n * DAY, message)
    stages = [_stage(member, 3 * DAY)]
    now = 4 * DAY
    choices = _encounter(member, now, story)
    stages.append(_stage(member, now))

    # These ordinary turns carry no candidate material. Advance one live
    # conversation for them, then rebuild from only the surviving journal.
    conversation = personal.entity(member.memory, now, profile=profile)
    for i in range(40):
        now += 15
        conversation.advance(15)
        message = "Stay quiet." if quiet and i == 39 else CHAT[i % len(CHAT)]
        _encounter(member, now, message, conversation)
    stages.append(_stage(member, now))
    previous = member.settings.model
    member.settings = replace(member.settings, model=("openai", "gemini")[index])
    handoff = json.dumps(registry.pack(), allow_nan=False)
    now += days * DAY
    restored = Registry.restore({"data": json.loads(handoff), "now": now}).current
    restored.retention = retention.consolidate(restored.retention, now)
    stages.append(_stage(restored, now))
    decision = personal.decide_return(restored.memory, now, 20, profile=restored.profile,
                                      retention=restored.retention)
    recall = personal.recall_reply(restored.memory, "What do you remember about me?",
                                   fallback=retention.recognition(restored.retention, now))
    return dict(name=restored.profile.name, history=list(history), before=MODELS[previous],
                after=MODELS[restored.settings.model], stages=stages,
                choices=choices, decision=decision, recall=recall)


def evaluate(data):
    exact(data, {"op", "paths", "days", "quiet", "story"})
    paths, days, quiet = data["paths"], data["days"], data["quiet"]
    if (data["op"] != "stays" or paths not in ("different", "same", "swap", "unrelated")
            or type(days) is not int or not 1 <= days <= 8 or type(quiet) is not bool
            or data["story"] not in STORIES):
        raise ValueError("Unknown retention experiment")
    story, first, second = STORIES[data["story"]]
    histories = {"same": (first, first), "swap": (second, first),
                 "different": (first, second), "unrelated": (first, UNRELATED)}
    return dict(story=story, paths=paths, days=days, quiet=quiet,
                entities=[_run(i, h, story, days, quiet) for i, h in enumerate(histories[paths])])
