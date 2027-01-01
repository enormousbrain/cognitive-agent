"""Offline longitudinal experiment. Only external observations can add evidence."""
from copy import deepcopy
from dataclasses import asdict
import json

from .core import (Goal, Governance, Profile, advance, anticipation, belief_metrics,
                   canonical, clamp, initial_state, observe, rank)
from . import meeting
from .study_probes import probe

HOUR = 3600
DAY = 24 * HOUR
INTERVAL = 12 * HOUR
START = 8 * HOUR
MAX_EVENTS = 120
MAX_TIME = 30 * DAY
TOPICS = {
    "sky": ("Astronomy", "Does the blue star dim at regular intervals?"),
    "rhythm": ("Rhythm", "Does a syncopated beat improve pattern recall?"),
    "garden": ("Botany", "Do the seedlings turn toward the lamp?"),
}
TEMPERAMENTS = {"reserved": .25, "balanced": .45, "exploratory": .70}
GOV = Governance(frozenset({"investigate", "routine", "prepare"}), False, True, True, True)


def require(condition, message="Invalid study event"):
    if not condition:
        raise ValueError(message)


def fields(data, *keys):
    require(isinstance(data, dict) and set(data) == set(keys))


def study_profile(temperament):
    require(isinstance(temperament, str) and temperament in TEMPERAMENTS, "Unknown temperament")
    return Profile("study-lumen", "Lumen", TEMPERAMENTS[temperament])


def new_study(temperament):
    profile = study_profile(temperament)
    state = initial_state(profile, START, [Goal("routine", "routine", .38)])
    state["study"] = {
        "style": "plain", "episodes": [], "reflections": [], "history": [],
        "shared_topic": None, "restores": 0,
        "topics": {k: {"interest": 0., "as_of": START, "last_credit": None,
                       "pending": None, "sources": [], "status": "unseen",
                       "origin": [], "follow_up": None} for k in TOPICS},
    }
    return profile, state


def metrics(state, key):
    return belief_metrics(state["beliefs"].get(key, {"groups": {}}))


def interest_at(topic, now):
    # Analytical decay from the last consolidation, independent of step size.
    return topic["interest"] * 2 ** (-(now - topic["as_of"]) / (5 * DAY))


def observe_at(profile, state, step, kind, **data):
    return observe(profile, state, {"id": f"input-{step}", "at": state["time"],
                                    "entity_id": profile.entity_id, "kind": kind, "data": data})


def encounter(profile, state, event, step):
    fields(event, "kind", "topic", "signal")
    key, signal = event["topic"], event["signal"]
    require(isinstance(key, str) and key in TOPICS)
    require(signal in ("notice", "support", "challenge", "repeat"))
    previous = metrics(state, key)
    if signal == "notice":
        state = observe_at(profile, state, step, "stimulus", topic=key, novelty=1, relevance=1)
    else:
        if signal == "repeat":
            require(key in state["beliefs"], "Record evidence for this topic first")
            last = state["beliefs"][key]["evidence"][-1]
            source, supports = last["group"], last["supports"]
        else:
            source, supports = f"source-{step}", signal == "support"
        state = observe_at(profile, state, step, "evidence", topic=key, source=source,
                           group=source, supports=supports, quality=1.)
    item = state["study"]["topics"][key]
    state["study"]["episodes"].append({
        "step": step, "at": state["time"], "topic": key, "signal": signal,
    })
    if signal == "notice" or metrics(state, key) != previous:
        # One pending trace per topic. A burst cannot earn multiple study sessions.
        item["pending"] = step
        if item["status"] == "unseen":
            item["status"] = "noticed"
    return state


def reflect(profile, state, governance=GOV):
    """At most one private activity per scheduled interval. No I/O or observations."""
    s, now = state["study"], state["time"]
    # A low gap closes a question. Later contradictory evidence can reopen it.
    # Aging and closure take precedence over forming new projects.
    # Once urgent changes are handled, the actual kernel scores arbitrate
    # between questions due for a private follow-up.
    scores = {r["goal_id"]: r["score"] for r in rank(state, governance) if r["eligible"]}
    if not scores:
        return
    tasks = []
    for key, t in s["topics"].items():
        gap = metrics(state, key)["gap"]
        value = interest_at(t, now)
        if t["status"] == "open" and (gap < .30 or (value < .20 and t["pending"] is None)):
            tasks.append((3, 1 - gap, key, "settled" if gap < .30 else "faded"))
        elif t["pending"] is not None:
            tasks.append((2, gap + value, key, "consider"))
        elif ("explore-" + key in scores and t["status"] == "open"
              and t["follow_up"] is None and now - t["last_credit"] >= DAY):
            tasks.append((1, scores["explore-" + key], key, "review"))
    if not tasks:
        return
    _, _, key, action = max(tasks)
    t = s["topics"][key]
    gap = metrics(state, key)["gap"]
    value = interest_at(t, now)
    goal_id = "explore-" + key
    if action in ("settled", "faded"):
        # Record the evidence that triggered closure, without reinforcing it.
        if t["pending"] is not None:
            t["sources"].append(t["pending"])
        t.update(status=action, pending=None, follow_up=None)
    elif action == "review":
        # Revisiting a question creates a plan, never a new fact or source.
        t["follow_up"] = ("Compare conflicting observations" if metrics(state, key)["conflict"]
                          else "Look for an independent observation")
    else:
        episode = t["pending"]
        t["pending"] = None
        t["sources"].append(episode)
        # Weight by trait and local gap. Repeated confirmations give less credit.
        gain = (.32 + .34 * profile.curiosity) * gap
        value = clamp(value + (1 - value) * gain)
        t.update(interest=value, as_of=now, last_credit=now, follow_up=None)
        # Hysteresis keeps a live question open until its retirement threshold.
        if gap >= .30 and len(t["sources"]) >= 2 and (t["status"] == "open" or value >= .43):
            if t["status"] != "open":
                action = "reopened" if t["status"] in ("settled", "faded") else "formed"
                t.update(status="open", origin=t["sources"][-2:])
            else:
                action = "revisited"
        elif gap < .30:
            action = t["status"] = "settled"
        else:
            t["status"] = "interested"
    # A private update is separately attributable and cannot grant capabilities.
    state["revision"] += 1
    state["last_cause"] = f"reflection-{now}"
    s["reflections"].append({"at": now, "topic": key, "action": action,
                             "plan": t["follow_up"], "score": scores.get(goal_id),
                             "sources": t["sources"][-2:], "gap": gap, "interest": value})


def refresh_goals(state):
    """Project open questions into ordinary core goals with time-dependent priorities."""
    visit = state["expectations"].get("visit")
    if visit and visit["status"] != "pending":
        state["goals"].pop("prepare", None)
    study = state["study"]
    for key, item in study["topics"].items():
        if item["status"] != "open":
            state["goals"].pop("explore-" + key, None)
            if study["shared_topic"] == TOPICS[key][0]:
                study["shared_topic"] = None
        else:
            value = interest_at(item, state["time"])
            goal = Goal("explore-" + key, "investigate", .17 + .31 * value, key,
                        relevance=min(1., 1.4 * value), cost=.025)
            state["goals"][goal.id] = {**asdict(goal), "progress": 0.}


def elapse(profile, state, hours, reflection):
    require(type(hours) is int and 1 <= hours <= 168, "Advance between 1 and 168 hours")
    end = state["time"] + hours * HOUR
    require(end < MAX_TIME, "This experiment is limited to 30 days")
    boundary = (state["time"] // INTERVAL + 1) * INTERVAL
    while boundary <= end:
        state = advance(profile, state, boundary)
        if reflection and not state["stopped"]:
            refresh_goals(state)
            reflect(profile, state)
            refresh_goals(state)
        boundary += INTERVAL
    return advance(profile, state, end)


def apply(profile, state, event, step, reflection):
    require(isinstance(event, dict))
    kind = event.get("kind")
    if kind == "advance":
        fields(event, "kind", "hours")
        state = elapse(profile, state, event["hours"], reflection)
        label = f"Elapsed {event['hours']}h"
    elif kind in ("stop", "resume"):
        fields(event, "kind")
        state = observe_at(profile, state, step, kind)
        label = "Activity stopped" if kind == "stop" else "Activity resumed"
    elif kind == "restart":
        fields(event, "kind")
        state = json.loads(canonical(state))
        state["study"]["restores"] += 1
        label = "Snapshot round-trip"
    else:
        require(not state["stopped"], "Resume the study before interacting")
        study = state["study"]
        if kind == "meeting":
            state, label = meeting.encounter(profile, state, event, step, reflection, observe_at)
        elif "meeting" in study:
            raise ValueError("Start a separate study for non-workshop interactions")
        elif kind == "encounter":
            state = encounter(profile, state, event, step)
            label = TOPICS[event["topic"]][0] + " · " + {
                "notice": "discovery", "support": "confirmation",
                "challenge": "contradiction", "repeat": "same source",
            }[event["signal"]]
        elif kind == "book":
            fields(event, "kind", "hours")
            hours = event["hours"]
            require(type(hours) is int and 1 <= hours <= 168)
            start = state["time"] + hours * HOUR
            require("visit" not in state["expectations"] and start + 2 * HOUR < MAX_TIME,
                    "Only one visit within this run is supported")
            goal = Goal("prepare", "prepare", .27)
            state["goals"][goal.id] = {**asdict(goal), "progress": 0.}
            state = observe_at(profile, state, step, "expect", id="visit",
                               prediction="the observatory visit", start=start, end=start + 2 * HOUR,
                               goal_id="prepare", confidence=.85, desirability=.95, importance=1.)
            label = "Promised an observatory visit"
        elif kind == "outcome":
            fields(event, "kind", "outcome")
            outcome = event["outcome"]
            require(outcome in ("fulfilled", "contradicted", "cancelled"))
            data = {"id": "visit", "outcome": outcome}
            if outcome == "contradicted":
                data["covered"] = True
            state = observe_at(profile, state, step, "resolve", **data)
            label = "Visit " + outcome
        elif kind == "swap":
            fields(event, "kind")
            study["style"] = "warm" if study["style"] == "plain" else "plain"
            label = "Switched to " + study["style"] + " faculty"
        elif kind == "share":
            fields(event, "kind", "topic")
            key = event["topic"]
            require(key is None or (isinstance(key, str) and key in TOPICS and
                    study["topics"][key]["status"] == "open"), "Share only an open interest")
            study["shared_topic"] = TOPICS[key][0] if key else None
            label = "Shared a topic label" if key else "Withdrew topic sharing"
        elif kind == "probe":
            fields(event, "kind", "question")
            require(event["question"] in ("identity", "promise", "greeting", "focus"))
            reply = probe(profile, state, study["style"], event["question"], study["history"])
            study["history"].append({**reply, "at": state["time"], "step": step})
            label = reply["message"]
        else:
            raise ValueError("Unknown study event")
    refresh_goals(state)
    return state, label


def frame(state, label, step):
    s = state["study"]
    rows = rank(state, GOV)
    topics = {}
    for key, t in s["topics"].items():
        belief = metrics(state, key)
        topics[key] = {"interest": interest_at(t, state["time"]), "status": t["status"],
                       "origin": t["origin"], "plan": t["follow_up"], "mass": belief["mass"],
                       "probability": belief["probability"], "gap": belief["gap"]}
    return {"step": step, "label": label, "time": state["time"], "revision": state["revision"],
            "meeting": s["meeting"]["events"][-1] if "meeting" in s else None,
            "stopped": state["stopped"], "style": s["style"], "shared": s["shared_topic"],
            "episodes": len(s["episodes"]), "reflections": len(s["reflections"]),
            "restores": s["restores"], "turns": len(s["history"]), "topics": topics,
            "goals": [{"id": r["goal_id"], "score": r["score"], "eligible": r["eligible"],
                       "terms": r["components"]} for r in rows],
            "selected": next((r["goal_id"] for r in rows if r["score"] > 0 and r["eligible"]), None),
            "signals": {**state["drives"], **state["affect"]},
            "visit": dict(state["expectations"].get("visit", {})),
            "anticipation": anticipation(state).get("visit")}


def run(scenario, checkpoint=None):
    """Replay bounded semantic inputs. At a saved prefix, verify then resume its snapshot."""
    fields(scenario, "version", "temperament", "reflection", "events")
    require(type(scenario["version"]) is int and scenario["version"] == 1, "Unknown study version")
    enabled, events = scenario["reflection"], scenario["events"]
    require(type(enabled) is bool and isinstance(events, list) and len(events) <= MAX_EVENTS,
            "Expected a study of up to 120 events")
    profile, state = new_study(scenario["temperament"])
    frames = [frame(state, "Start", 0)]
    if checkpoint is not None:
        count = len(checkpoint["scenario"]["events"])
        require(checkpoint["scenario"] == {**scenario, "events": events[:count]},
                "Checkpoint and scenario disagree")
    for step in range(len(events) + 1):
        if checkpoint is not None and step == count:
            require(canonical(checkpoint["state"]) == canonical(state) and checkpoint["profile"] == asdict(profile),
                    "Checkpoint does not match this engine")
            state = deepcopy(checkpoint["state"])
        if step == len(events):
            break
        state, label = apply(profile, state, events[step], step + 1, enabled)
        frames.append(frame(state, label, step + 1))
    s = state["study"]
    snapshot = {"profile": asdict(profile), "state": state, "scenario": scenario}
    result = {"profile": asdict(profile), "frames": frames, "episodes": s["episodes"],
              "reflections": s["reflections"], "turns": s["history"]}
    return result, snapshot


def week(primary="sky"):
    """Same calendar, different experiences. No event assigns an interest or a goal."""
    require(primary in TOPICS)
    other = {"sky": "rhythm", "rhythm": "garden", "garden": "sky"}[primary]

    def see(key, signal="notice"):
        return {"kind": "encounter", "topic": key, "signal": signal}

    def ask(question):
        return {"kind": "probe", "question": question}

    def after(hours):
        return {"kind": "advance", "hours": hours}

    return {"version": 1, "reflection": True, "temperament": "balanced", "events": [
        {"kind": "book", "hours": 144}, ask("identity"), ask("promise"),
        see(primary), after(12), see(primary), after(12),
        # Day 2. The first inquiry has had two opportunities to form.
        ask("focus"), see(other), ask("greeting"), after(12), see(other), after(12),
        # Day 3. Let the entity revisit its own questions during silence.
        ask("greeting"), after(24),
        # Day 4. Independent corroboration and one correlated copy.
        *[see(primary, "support") for _ in range(6)], see(primary, "repeat"),
        ask("greeting"), ask("greeting"), after(24),
        # Day 5. A contradiction and a long gap in interaction.
        see(primary, "challenge"), ask("greeting"), ask("greeting"), after(24),
        # Day 6. Change rendering after serialization with the promise out of context.
        ask("greeting"), {"kind": "restart"}, {"kind": "swap"},
        ask("identity"), ask("promise"), after(24),
        # Day 7. Coverage and resolution require an explicit observation.
        {"kind": "outcome", "outcome": "fulfilled"}, ask("promise"), after(4),
    ]}
