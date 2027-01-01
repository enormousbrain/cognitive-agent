"""Local, synthetic-only cognitive experiment runner (standard library)."""
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import argparse
import json

from .core import (AFFECT, Profile, Goal, Governance, initial_state, observe,
                   advance, rank, anticipation, belief_metrics, unit, impulse)

MAX_COMMANDS = 600
MAX_BYTES = 256_000
WEB = Path(__file__).with_name("lab_web")
PROFILE = Profile("lab-entity", "Synthetic entity")
GOALS = (Goal("routine", "routine", .40),
         Goal("investigate", "investigate", .15, "synthetic-claim"),
         Goal("prepare", "prepare", .27))
CAPABILITIES = frozenset(g.capability for g in GOALS)


def fields(obj, keys):
    if not isinstance(obj, dict) or set(obj) != set(keys):
        raise ValueError("invalid command fields")


def index(value, maximum):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError("invalid integer")
    return value


def evaluate(scenario):
    """Replay the entire bounded journal, returning compact chart samples and state."""
    fields(scenario, ("version", "commands"))
    if type(scenario["version"]) is not int or scenario["version"] != 1:
        raise ValueError("unsupported lab version")
    commands = scenario["commands"]
    if not isinstance(commands, list) or len(commands) > MAX_COMMANDS:
        raise ValueError("scenario exceeds command limit")
    state = initial_state(PROFILE, 0, GOALS)
    gov = Governance(CAPABILITIES, False, True, True, True)
    timeline = []

    def capture(label):
        rows = rank(state, gov)
        selected = next((r["goal_id"] for r in rows if r["eligible"] and r["score"] > 0), None)
        timeline.append({"time": state["time"], "label": label, "selected": selected,
                         "scores": {r["goal_id"]: r["score"] for r in rows},
                         "affect": dict(state["affect"]), "drives": dict(state["drives"]),
                         "anticipation": max((v["excitement"] for v in anticipation(state).values()), default=0)})
        return rows, selected

    capture("Initial state")
    for i, command in enumerate(commands):
        if not isinstance(command, dict):
            raise ValueError("invalid command")
        kind = command.get("kind")
        label = kind
        data = None
        if kind == "tick":
            fields(command, ("kind", "seconds"))
            state = advance(PROFILE, state, state["time"] + index(command["seconds"], 3600))
            label = f"Clock +{command['seconds']}s"
        elif kind == "stimulus":
            fields(command, ("kind", "novelty", "relevance"))
            data = {"topic": "synthetic-claim", "novelty": command["novelty"],
                    "relevance": command["relevance"]}
            label = "Novel stimulus"
        elif kind == "evidence":
            fields(command, ("kind", "mode", "quality"))
            mode = command["mode"]
            if mode not in ("support", "oppose", "correlated"):
                raise ValueError("unknown evidence mode")
            group = "shared" if mode == "correlated" else f"group-{i}"
            data = {"topic": "synthetic-claim", "source": f"source-{i}", "group": group,
                    "supports": mode != "oppose", "quality": command["quality"]}
            label = f"Evidence: {mode}"
        elif kind == "expect":
            fields(command, ("kind", "delay", "window", "confidence", "desirability", "importance"))
            start = state["time"] + index(command["delay"], 3600)
            data = {"id": f"expect-{i}", "prediction": "Synthetic scheduled event",
                    "start": start, "end": start + index(command["window"], 3600),
                    "goal_id": "prepare", **{k: command[k] for k in ("confidence", "desirability", "importance")}}
            label = "Create expectation"
        elif kind == "resolve":
            fields(command, ("kind", "index", "outcome"))
            data = {"id": f"expect-{index(command['index'], MAX_COMMANDS)}", "outcome": command["outcome"]}
            if command["outcome"] == "contradicted":
                data["covered"] = True
            label = f"Expectation: {command['outcome']}"
        elif kind in ("stop", "resume"):
            fields(command, ("kind",))
            data = {}
        elif kind == "progress":
            fields(command, ("kind", "goal_id", "progress"))
            data = {k: command[k] for k in ("goal_id", "progress")}
            label = f"Progress: {command['goal_id']}"
        elif kind == "goal_started":
            fields(command, ("kind", "goal_id"))
            if not any(r["goal_id"] == command["goal_id"] and r["eligible"] and r["score"] > 0 for r in rank(state, gov)):
                raise ValueError("goal not eligible")
            data = {"goal_id": command["goal_id"]}
            label = f"Simulated start: {command['goal_id']}"
        elif kind == "governance":
            fields(command, ("kind", "clear"))
            if type(command["clear"]) is not bool:
                raise ValueError("clear must be boolean")
            gov = Governance(CAPABILITIES, False, command["clear"], True, True)
            label = "Safety cleared" if command["clear"] else "Safety blocked"
        elif kind == "perturb":
            fields(command, ("kind", "channel", "value"))
            channel, value = command["channel"], unit(command["value"])
            # Explicit lab-only override, never accepted by the production observation reducer.
            if channel in AFFECT:
                impulse(state, **{channel: value - state["affect"][channel]})
            elif channel in state["drives"]:
                state["drives"][channel] = value
            else:
                raise ValueError("unknown perturbation channel")
            state["revision"] += 1
            state["last_cause"] = f"lab-perturb-{i}"
            label = f"Lab perturbation: {channel}"
        else:
            raise ValueError("unknown command")
        if data is not None:
            state = observe(PROFILE, state, {"id": f"event-{i}", "entity_id": PROFILE.entity_id,
                                            "at": state["time"], "kind": kind, "data": data})
        capture(label)

    rows = rank(state, gov)
    return {"state": state, "rank": rows, "selected": timeline[-1]["selected"],
            "belief": belief_metrics(state["beliefs"].get("synthetic-claim", {"groups": {}})),
            "anticipation": anticipation(state), "timeline": timeline,
            "safety_clear": gov.safety_clear, "profile": asdict(PROFILE)}


class Handler(BaseHTTPRequestHandler):
    def send_content(self, status, payload, mime):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        assets = {"/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"),
                  "/app.js": ("app.js", "application/javascript")}
        if self.path not in assets:
            self.send_error(404)
            return
        filename, mime = assets[self.path]
        self.send_content(200, (WEB / filename).read_bytes(), mime + "; charset=utf-8")

    def do_POST(self):
        if self.path != "/api/evaluate":
            self.send_error(404)
            return
        # No cross-origin requests; reject browser requests initiated from other origins.
        if self.headers.get("Origin") not in (None, f"http://{self.headers.get('Host')}"):
            self.send_error(403)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_BYTES or self.headers.get_content_type() != "application/json":
                raise ValueError("invalid JSON body or size")
            result = evaluate(json.loads(self.rfile.read(size)))
            self.send_content(200, json.dumps(result, allow_nan=False).encode(), "application/json")
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError) as error:
            self.send_content(400, json.dumps({"error": str(error)}).encode(), "application/json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"Cognitive Lab: http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
