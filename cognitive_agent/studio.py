"""A stateless, synthetic two-entity experiment on the shared conversation runtime.

Only the event vocabulary crosses the trust boundary. The host creates new
profiles, grants and relationship state on every replay. No caller can inject a
snapshot, model, transcript, inferred identity or device permissions.
"""
import json

from .core import Governance, Profile
from .entities import EntityRuntime
from .initiative import PRESETS
from .study import DAY, HOUR


LIMIT = 80
PEOPLE = {"mira": "Mira", "rowan": "Rowan"}
CAPS = frozenset(("routine", "investigate", "prepare", "develop", "try-voice", "adopt-voice"))
BODIES = {"lab": CAPS, "speaker": frozenset(("routine",))}
PROFILES = (Profile("studio-a", "Lumen"), Profile("studio-b", "Sol"))
# These are inputs to the same interpreter as Talk, never instructions to
# prefer a topic, alter a score, or choose a specific answer.
MESSAGES = {
    "robot": "I built a little walking robot.",
    "balance": "I changed the robot’s balance sensor.",
    "walked": "The robot took its first steps.",
    "fell": "The robot fell over.",
    "music": "I recorded a song with a strange rhythm.",
    "beat": "I left out one beat in the music.",
    "rhythm": "It worked when I changed the rhythm.",
    "garden": "My seedlings are leaning toward the window.",
    "sky": "I spotted a new star through the telescope.",
    "failed": "The music experiment failed.",
    "sprout": "It worked when I moved the seedlings.",
    "wilt": "My experiment with the seedlings failed.",
    "plan": "I’ll be back in ten minutes.",
    "return": "I’m back.",
    "cancel": "Cancel the follow-up.",
    "interests": "What are you curious about?",
    "identity": "What’s your name?",
}
EXPERIENCES = {
    "robot": "Meet a walking robot", "balance": "Tune its sensor",
    "walked": "See it walk", "fell": "See it fall",
    "music": "Hear a new rhythm", "beat": "Remove a beat", "rhythm": "Test the rhythm",
    "garden": "Watch seedlings grow", "sky": "Spot a new star",
    "failed": "Hear a failed take", "sprout": "Rescue the seedlings", "wilt": "See the seedlings wilt",
    "original": "Prefer the original voice", "open": "Withdraw voice preference",
    "encouraged": "Welcome a question", "discouraged": "Discourage a question",
    "interrupted": "Interrupt a reply", "plan": "Promise a return in 10 min",
    "return": "Come back", "cancel": "Cancel the promise",
    "interests": "Ask about interests", "identity": "Ask their names",
    "offer": "Suggest the name Pip", "nickname": "Keep Pip between us",
    "adopt": "Approve Pip for everyone", "forget": "Remove the saved name",
    "idle": "No experience",
}
FEEDBACK = {"encouraged": "A question was welcomed.", "discouraged": "A question was discouraged."}
STEPS = (14, 60, 300, 600, 3600, 12 * HOUR, DAY, 3 * DAY)
# A controlled comparison, including an identical probe after a real
# serialization boundary. Both lanes always advance by the same amount.
PATHS = [
    ["pair", "robot", "music"],
    ["pair", "balance", "beat"],
    ["pair", "fell", "rhythm"],
    ["pair", "discouraged", "encouraged"],
    ["pair", "walked", "music"],
    ["pair", "discouraged", "encouraged"],
    ["pause", 14],
    ["time", DAY],
    ["restart"],
    ["pair", "interests", "interests"],
]
SOCIAL = [
    ["pair", "robot", "robot"], ["pair", "balance", "balance"],
    ["pair", "encouraged", "discouraged"], ["pair", "encouraged", "discouraged"],
    ["pair", "encouraged", "discouraged"], ["pause", 14],
    ["person", "rowan"], ["pair", "robot", "robot"], ["pair", "balance", "balance"],
    ["pause", 14], ["person", "mira"],
]
ANTICIPATION = [
    ["pair", "plan", "plan"], ["time", 300], ["pair", "idle", "cancel"],
    ["body", "speaker"], ["restart"], ["body", "lab"],
    ["time", 300], ["pause", 14], ["pair", "return", "return"],
]
NAMES = [
    ["pair", "offer", "offer"], ["pair", "adopt", "nickname"],
    ["restart"], ["pair", "identity", "identity"],
    ["person", "rowan"], ["pair", "identity", "identity"],
    ["person", "mira"], ["pair", "identity", "identity"],
    ["pair", "forget", "forget"], ["pair", "identity", "identity"],
]
# A single day advances both clocks before an encounter. These are inputs
# only. Neither an entity label nor a day number enters preference scoring.
JOURNEY = [
    ("garden", "garden"), ("sky", "sky"), ("music", "music"),
    ("robot", "beat"), ("walked", "rhythm"), ("fell", "music"),
    ("balance", "beat"), ("discouraged", "encouraged"), ("robot", "music"),
    ("garden", "sky"), ("sprout", "music"), ("wilt", "beat"),
    ("balance", "music"), ("robot", "garden"), ("interests", "interests"),
    ("original", "original"), ("balance", "music"), ("sky", "rhythm"),
    ("robot", "beat"), ("garden", "music"), ("balance", "sky"),
    ("robot", "music"), ("walked", "beat"), ("interrupted", "encouraged"),
    ("garden", "music"), ("balance", "sky"), ("robot", "beat"),
    ("garden", "music"), ("robot", "music"), ("interests", "interests"),
]
MONTH = [["day", a, b] for a, b in JOURNEY]
MONTH.insert(-1, ["restart"])
PRESETS_STUDIO = {
    "becoming": MONTH,
    "together": [["day", e[1], e[1]] if e[0] == "day" else e for e in MONTH],
    "reverse": [["day", e[2], e[1]] if e[0] == "day" else e for e in MONTH],
    "paths": PATHS, "social": SOCIAL, "promise": ANTICIPATION,
    "names": NAMES,
    "matched": [["pair", e[1], e[1]] if e[0] == "pair" else e for e in PATHS],
    "swapped": [["pair", e[2], e[1]] if e[0] == "pair" else e for e in PATHS],
    "custom": [],
}


def valid_event(event):
    if not isinstance(event, list) or not event or not isinstance(event[0], str):
        return False
    kind = event[0]
    if kind == "restart":
        return len(event) == 1
    if kind in ("pair", "day"):
        return (len(event) == 3 and event[1:] != ["idle", "idle"]
                and all(isinstance(key, str) and key in EXPERIENCES for key in event[1:]))
    if len(event) != 2:
        return False
    arg = event[1]
    if kind in ("time", "pause"):
        return type(arg) is int and (arg == 14 if kind == "pause" else arg in STEPS)
    if kind in ("body", "person"):
        return isinstance(arg, str) and arg in (BODIES if kind == "body" else PEOPLE)
    return False


def pair(runtime, person, body):
    handles = []
    for profile in PROFILES:
        runtime.register(profile, people=set(PEOPLE), bodies=BODIES,
                         governance=Governance(CAPS, False, True, True, True),
                         confidence=PRESETS["balanced"]["confidence"], naming_people={"mira"})
        handles.append(runtime.attach(profile.entity_id, person, body))
    return handles


def experience(handle, kind, key):
    if kind == "idle":
        return {"event": "No new experience"}
    if kind in ("original", "open"):
        try:
            handle.listener_preference(key, "Velvet" if kind == "original" else None)
        except PermissionError:
            return {"event": "This device cannot record a preference."}
        return {"event": "I liked your original voice better." if kind == "original"
                else "Choose whichever voice feels right."}
    if kind == "offer":
        if handle.view()["naming"]["pending"]:
            return {"event": "Pip is already awaiting confirmation"}
        handle.propose_name(key, "Pip")
        return {"event": "Could I call you Pip?"}
    if kind in ("nickname", "adopt", "forget"):
        naming = handle.view()["naming"]
        if kind == "forget":
            if naming["scope"] == "canonical":
                return {"event": "No saved name here"}
            scope = naming["scope"]
        else:
            if not naming["pending"]:
                return {"event": "Suggest a name first"}
            scope = "entity" if kind == "adopt" else "relationship"
        try:
            if kind == "forget":
                handle.forget_name(key, scope)
            else:
                handle.confirm_name(key, scope)
        except PermissionError:
            return {"event": "Changing the public name requires Mira’s approval."}
        return {"event": EXPERIENCES[kind]}
    if kind in FEEDBACK:
        handle.feedback(key, kind)
        return {"event": FEEDBACK[kind]}
    cut = kind == "interrupted"
    message = "How are you?" if cut else MESSAGES[kind]
    handle.hear(key + "-input", message)
    reply = handle.reply()
    if cut:
        reply = " ".join(reply.split()[:2])
    handle.delivered(key + "-delivery", reply, cut=cut)
    if cut:
        handle.feedback(key + "-feedback", "interrupted")
    return {"event": message, "reply": reply, "cut": cut}


def _frame(handles, now, messages):
    entities = []
    for profile, handle, event in zip(PROFILES, handles, messages, strict=True):
        view = handle.view()
        if view["time"] != now:
            raise ValueError("Entity clocks are out of sync")
        entities.append({**view, "label": profile.name, "experience": event,
                         "self": handle.sense_self()})
    return {"at": now, "entities": entities}


def evaluate(payload):
    """Replay a bounded journal. A selected past frame is a read, never a write."""
    if (not isinstance(payload, dict) or payload.keys() != {"op", "version", "events"}
            or payload["op"] != "studio" or type(payload["version"]) is not int
            or payload["version"] != 1):
        raise ValueError("Invalid Studio experiment")
    events = payload["events"]
    if (not isinstance(events, list) or len(events) > LIMIT or not all(map(valid_event, events))
            or sum(DAY if e[0] == "day" else e[1] for e in events
                   if e[0] in ("day", "pause", "time")) > 30 * DAY):
        raise ValueError("Use up to 80 Studio events and 30 simulated days")

    now, person, body = 0, "mira", "lab"
    host = EntityRuntime()
    handles = pair(host, person, body)
    frames = [_frame(handles, now, [{"event": "Same starting traits"}] * 2)]
    # Only the current synthetic visit is relevant to an opportunity to speak.
    turns = [[], []]
    for step, event in enumerate(events, 1):
        key, kind = f"step-{step}", event[0]
        if kind in ("pair", "day"):
            if kind == "day":
                now += DAY
                turns = [[], []]
                for handle in handles:
                    handle.advance(key + "-clock", DAY)
            outputs = []
            for lane, handle in enumerate(handles):
                result = experience(handle, event[lane + 1], key)
                outputs.append(result)
                if "reply" in result:
                    turns[lane].append({"at": now, "done": now, "message": result["event"],
                                        "reply": result["reply"], "cut": result["cut"]})
        elif kind in ("time", "pause"):
            now += event[1]
            outputs = []
            for lane, handle in enumerate(handles):
                handle.advance(key, event[1])
                if kind == "pause":
                    decision = handle.consider(turns[lane], PRESETS["balanced"], event[1])
                    outputs.append({"event": "A quiet moment", "decision": decision})
                else:
                    outputs.append({"event": "Time passed together"})
        else:
            if kind == "restart":
                host = EntityRuntime.restore(json.loads(json.dumps(host.snapshot(), allow_nan=False)))
                label = "Restored from a saved snapshot"
            elif kind == "person":
                person = event[1]
                label = f"Talking with {PEOPLE[person]}"
            else:
                body = event[1]
                label = "Routine responses only" if body == "speaker" else "Full lab capabilities"
            handles = pair(host, person, body)
            turns = [[], []]
            for handle in handles:
                elapsed = now - handle.view()["time"]
                while elapsed > 0:
                    chunk = min(elapsed, 7 * DAY)
                    handle.advance(f"{key}-catchup-{elapsed}", chunk)
                    elapsed -= chunk
            outputs = [{"event": label}] * 2
        frames.append(_frame(handles, now, outputs))
    return {"version": 1, "frames": frames, "presets": PRESETS_STUDIO,
            "experiences": EXPERIENCES, "limit": LIMIT}
