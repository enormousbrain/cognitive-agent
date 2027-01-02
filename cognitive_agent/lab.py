"""Local cognitive experiment runner with opt-in conversational faculties."""
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import argparse
import json
import sqlite3
import threading

from .models import (ModelInput, ModelError, MockFaculty, load_faculties, text_field,
                     validate_output, validate_proposal, MAX_HISTORY)

from .core import (AFFECT, Profile, Goal, Governance, initial_state, observe,
                   advance, rank, anticipation, belief_metrics, unit, impulse)
from . import continuity_store, developers, public_api, rehearsal, social_store, stays, studio, study_api, talk
from .store import Conflict
from .study_store import StudyStore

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


def decision_frame(state, governance):
    """Capture only the observable inputs/outputs needed for decision inspection."""
    rows = rank(state, governance)
    return {
        "time": state["time"], "revision": state["revision"],
        "cause": state["last_cause"],
        "selected": next((r["goal_id"] for r in rows if r["eligible"] and r["score"] > 0), None),
        "rank": rows,
        "signals": {**state["drives"], **state["affect"]},
        "belief": belief_metrics(state["beliefs"].get("synthetic-claim", {"groups": {}})),
        "expectations": {k: e["status"] for k, e in state["expectations"].items()},
        "anticipation": anticipation(state),
        "safety_clear": governance.safety_clear,
        "stopped": state["stopped"],
        "active_goal_id": state["active_goal_id"],
    }


def decision_record(previous, current, command, step):
    """Explain rank changes using actual score terms, never an invented rationale."""
    old_rows = {r["goal_id"]: r for r in previous["rank"]} if previous else {}
    changes = []
    for row in current["rank"]:
        old = old_rows.get(row["goal_id"])
        changes.append({
            "goal_id": row["goal_id"],
            "before": old["score"] if old else None,
            "after": row["score"],
            "eligible_before": old["eligible"] if old else None,
            "eligible_after": row["eligible"],
            "reasons_before": old["reasons"] if old else [],
            "reasons_after": row["reasons"],
            "terms": {k: {"before": old["components"][k] if old else None, "after": v,
                          "delta": v - old["components"][k] if old else None}
                      for k, v in row["components"].items()},
        })
    eligible = [r for r in current["rank"] if r["eligible"]]
    positive = [r for r in eligible if r["score"] > 0]
    winner = positive[0] if positive else None
    alternative = eligible[1] if winner and len(eligible) > 1 else None
    return {
        "step": step, "command": command, "previous": previous, "current": current,
        "goals": changes,
        "selection": {
            "rule": "highest_positive_eligible_score" if winner else
                    "no_positive_eligible_score" if eligible else "all_goals_blocked",
            "winner": winner["goal_id"] if winner else None,
            "alternative": alternative["goal_id"] if alternative else None,
            "margin": winner["score"] - alternative["score"] if alternative else None,
            "tie_break": bool(alternative and winner["score"] == alternative["score"]),
        },
    }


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
    conversation = []
    previous = None
    current = decision_frame(state, gov)

    def capture(label):
        rows = current["rank"]
        selected = current["selected"]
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
        if kind == "approve":
            fields(command, ("kind", "turn"))
            turn = index(command["turn"], MAX_COMMANDS)
            if turn != i - 1 or not conversation or conversation[-1]["step"] != i:
                raise ValueError("approval must immediately follow its model turn")
            if state["stopped"] or not gov.safety_clear:
                raise ValueError("governance blocks approval")
            command = conversation[-1]["proposal"]
            if command is None:
                raise ValueError("no proposal to approve")
            kind = command["kind"]
        elif kind in ("model_turn", "model_turn_redacted"):
            if kind == "model_turn":
                fields(command, ("kind", "model", "model_id", "message", "output"))
                text_field(command["model"], 64)
                text_field(command["model_id"], 200)
                text_field(command["message"])
                output = validate_output(command["output"], state["goals"])
                item = {"step": i + 1, "model": command["model"], "model_id": command["model_id"], "message": command["message"],
                        **output}
            else:
                fields(command, ("kind", "proposal"))
                item = {"step": i + 1, "model": "redacted", "model_id": None, "message": None, "reply": None,
                        "justification": None, "suggested_goal": None,
                        "proposal": validate_proposal(command["proposal"])}
            if state["stopped"] or not gov.safety_clear:
                raise ValueError("governance blocks model turn")
            if len(conversation) >= 40:
                raise ValueError("conversation limit: 40 turns")
            conversation.append(item)
            previous, current = current, decision_frame(state, gov)
            capture("Model turn (advisory)")
            continue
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
        previous, current = current, decision_frame(state, gov)
        capture("Approved " + label if commands[i]["kind"] == "approve" else label)

    rows = current["rank"]
    return {"state": state, "rank": rows, "selected": timeline[-1]["selected"],
            "belief": belief_metrics(state["beliefs"].get("synthetic-claim", {"groups": {}})),
            "anticipation": anticipation(state), "timeline": timeline,
            "safety_clear": gov.safety_clear, "profile": asdict(PROFILE),
            "decision": decision_record(previous, current, commands[-1] if commands else None, len(commands)),
            "conversation": conversation,
            "redacted_scenario": {"version": 1, "commands": [
                {"kind": "model_turn_redacted", "proposal": c["output"]["proposal"]}
                if c["kind"] == "model_turn" else c for c in commands]}}


def converse(scenario, message, model, faculties):
    """One explicit faculty call; journal validated output, never execute it."""
    text_field(message)
    text_field(model, 64)
    if model not in faculties:
        raise ValueError("unknown configured model")
    result = evaluate(scenario)
    if result["state"]["stopped"] or not result["safety_clear"]:
        raise ValueError("governance blocks conversation")
    if len(scenario["commands"]) >= MAX_COMMANDS or len(result["conversation"]) >= 40:
        raise ValueError("scenario or conversation limit reached")
    frame = result["decision"]["current"]
    context = {"profile": result["profile"], "time": frame["time"], "revision": frame["revision"],
               "signals": frame["signals"], "belief": frame["belief"],
               "expectations": frame["expectations"], "anticipation": frame["anticipation"],
               "selected": frame["selected"], "rank": frame["rank"]}
    history = tuple({"user": t["message"], "assistant": t["reply"]}
                    for t in result["conversation"] if t["message"] is not None)[-MAX_HISTORY:]
    try:
        output = validate_output(faculties[model].respond(ModelInput(context, history, message)),
                                 result["state"]["goals"])
    except (ValueError, TypeError, KeyError, RecursionError):
        raise ModelError("Model output did not match the advisory contract") from None
    command = {"kind": "model_turn", "model": model, "model_id": getattr(faculties[model], "model", model),
               "message": message, "output": output}
    journal = {"version": 1, "commands": [*scenario["commands"], command]}
    if len(json.dumps(journal, ensure_ascii=False).encode()) > MAX_BYTES - 8192:
        raise ValueError("scenario exceeds size limit; export and reset")
    return {"command": command, "result": evaluate(journal)}



class Handler(BaseHTTPRequestHandler):
    faculties = {"mock": MockFaculty()}
    model_lock = threading.Lock()
    organism_web = None
    developer_path = developers.DEFAULT
    study_path = Path.home() / ".cognitive-agent" / "study.sqlite3"

    def log_message(self, *args):
        pass  # Never log request targets or authorization details.

    def study_store(self):
        self.study_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        return StudyStore(self.study_path)

    def valid_host(self):
        port = self.server.server_port
        return len(self.headers.get_all("Host", [])) == 1 and self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def send_json(self, status, value):
        self.send_content(status, json.dumps(value, allow_nan=False).encode(), "application/json")

    def send_content(self, status, payload, mime):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if self.path == "/studio":
            self.send_header("Permissions-Policy", "microphone=()")
        # A dedicated module worker has its own policy when compiling Chimera.
        wasm = self.path in ("/talk", "/private", "/entities", "/studio", "/rehearsal-worker.mjs")
        extra = " 'wasm-unsafe-eval'" if wasm else ""
        worker = "worker-src 'self'; " if self.path in ("/studio", "/private", "/entities") else ""
        # The live analysis worker imports only local modules. It has no
        # reason to make requests with the samples it receives.
        connect = "'none'" if self.path == "/voice-analysis.mjs" else "'self'"
        self.send_header("Content-Security-Policy", (
            f"default-src 'self'; script-src 'self'{extra}; style-src 'self' 'unsafe-inline'; "
            f"connect-src {connect}; {worker}frame-ancestors 'none'"))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if not self.valid_host():
            self.send_error(403)
            return
        if self.path.startswith("/v1/"):
            return public_api.handle(self)
        if self.path == "/api/lumen":
            physical = all(talk.asset(self.organism_web, path) for path in talk.PHYSICAL)
            self.send_json(200, talk.metadata(self.faculties, bool(self.organism_web), physical))
            return
        if self.path.startswith("/organism/"):
            item = talk.asset(self.organism_web, self.path.removeprefix("/organism/"))
            if item:
                path, mime = item
                self.send_content(200, path.read_bytes(), mime)
            else:
                self.send_error(404)
            return
        if self.path == "/api/models":
            self.send_json(200, {"models": [{"label": k, "model_id": getattr(v, "model", k), "remote": k != "mock"} for k, v in self.faculties.items()]})
            return
        if self.path == "/api/study":
            try:
                self.send_json(200, study_api.catalog(self.study_store()))
            except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
                self.send_json(503, {"error": "Cannot read checkpoints. Check the --study-db path."})
            return
        displays = {"/lilbot": ("simulator.html", "text/html"), "/bot.css": ("bot.css", "text/css"),
                    "/bot.mjs": ("bot.mjs", "application/javascript")}
        if self.path in displays:
            name, mime = displays[self.path]
            source = WEB.parents[1] / "examples" / "lilbot" / name
            self.send_content(200, source.read_bytes(), mime + "; charset=utf-8")
            return
        assets = {"/entities": ("entities.html", "text/html"),
                  "/entities.css": ("entities.css", "text/css"),
                  "/entities.mjs": ("entities.mjs", "application/javascript"),
                  "/attunement.css": ("attunement.css", "text/css"),
                  "/attunement.mjs": ("attunement.mjs", "application/javascript"),
                  "/private": ("private.html", "text/html"),
                  "/private.css": ("private.css", "text/css"),
                  "/private.mjs": ("private.mjs", "application/javascript"),
                  "/private-client.mjs": ("private-client.mjs", "application/javascript"),
                  "/registry.css": ("registry.css", "text/css"),
                  "/registry.mjs": ("registry.mjs", "application/javascript"),
                  "/voice-development.mjs": ("voice-development.mjs", "application/javascript"),
                  "/voice-tap.mjs": ("voice-tap.mjs", "application/javascript"),
                  "/voice-analysis.mjs": ("voice-analysis.mjs", "application/javascript"),
                  "/voice-worklet.mjs": ("voice-worklet.mjs", "application/javascript"),
                  "/continuity": ("continuity.html", "text/html"),
                  "/continuity.css": ("continuity.css", "text/css"),
                  "/continuity.mjs": ("continuity.mjs", "application/javascript"),
                  "/continuity-store.mjs": ("continuity-store.mjs", "application/javascript"),
                  "/handoff-clock.mjs": ("handoff-clock.mjs", "application/javascript"),
                  "/social": ("social.html", "text/html"),
                  "/social.css": ("social.css", "text/css"),
                  "/social.mjs": ("social.mjs", "application/javascript"),
                  "/social-memory.mjs": ("social-memory.mjs", "application/javascript"),
                  "/relationships.mjs": ("relationships.mjs", "application/javascript"),
                  "/studio": ("studio.html", "text/html"),
                  "/studio.css": ("studio.css", "text/css"),
                  "/studio.mjs": ("studio.mjs", "application/javascript"),
                  "/stays.css": ("stays.css", "text/css"),
                  "/stays.mjs": ("stays.mjs", "application/javascript"),
                  "/becoming.css": ("becoming.css", "text/css"),
                  "/becoming.mjs": ("becoming.mjs", "application/javascript"),
                  "/becoming-audio.mjs": ("becoming-audio.mjs", "application/javascript"),
                  "/rehearsal.css": ("rehearsal.css", "text/css"),
                  "/rehearsal.mjs": ("rehearsal.mjs", "application/javascript"),
                  "/rehearsal-worker.mjs": ("rehearsal-worker.mjs", "application/javascript"),
                  "/rehearsal-render.mjs": ("rehearsal-render.mjs", "application/javascript"),
                  "/rehearsal-ear.mjs": ("rehearsal-ear.mjs", "application/javascript"),
                  "/talk": ("lumen.html", "text/html"),
                  "/lumen.css": ("lumen.css", "text/css"),
                  "/lumen.js": ("lumen.js", "application/javascript"),
                  "/initiative.mjs": ("initiative.mjs", "application/javascript"),
                  "/lumen-audio.mjs": ("lumen-audio.mjs", "application/javascript"),
                  "/study": ("study.html", "text/html"),
                  "/meeting.css": ("meeting.css", "text/css"),
                  "/meeting.js": ("meeting.js", "application/javascript"),
                  "/study.css": ("study.css", "text/css"),
                  "/study.js": ("study.js", "application/javascript"),
                  "/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"),
                  "/app.js": ("app.js", "application/javascript")}
        if self.path not in assets:
            self.send_error(404)
            return
        filename, mime = assets[self.path]
        self.send_content(200, (WEB / filename).read_bytes(), mime + "; charset=utf-8")

    def do_POST(self):
        if not self.valid_host():
            self.send_error(403)
            return
        if self.path.startswith("/v1/"):
            return public_api.handle(self)
        if self.path == "/api/console":
            if (self.headers.get_all("Origin") != [f"http://{self.headers.get('Host')}"]
                    or self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"
                    or "Transfer-Encoding" in self.headers
                    or len(self.headers.get_all("Content-Length", [])) != 1
                    or len(self.headers.get_all("Content-Type", [])) != 1):
                return self.send_json(403, {"error": "Local console only"})
            try:
                size = int(self.headers["Content-Length"])
                if not 0 < size <= MAX_BYTES or self.headers.get_content_type() != "application/json":
                    raise ValueError
                result = developers.console(self.developer_path, self.faculties, json.loads(self.rfile.read(size)))
                return self.send_json(200, result)
            except developers.Problem as problem:
                return self.send_json(problem.status, {"error": problem.code})
            except (ValueError, KeyError, TypeError, OverflowError, RecursionError, sqlite3.ProgrammingError):
                return self.send_json(400, {"error": "Invalid request or unavailable model"})
            except (OSError, sqlite3.Error):
                return self.send_json(503, {"error": "Check the developer database path"})
        if self.path not in ("/api/evaluate", "/api/converse", "/api/study", "/api/lumen",
                             "/api/social-memory", "/api/continuity-memory"):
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
            payload = json.loads(self.rfile.read(size))
            if self.path == "/api/lumen":
                if isinstance(payload, dict) and payload.get("op") == "studio":
                    self.send_json(200, studio.evaluate(payload))
                elif isinstance(payload, dict) and payload.get("op") == "rehearsal":
                    self.send_json(200, rehearsal.evaluate(payload))
                elif isinstance(payload, dict) and payload.get("op") == "stays":
                    self.send_json(200, stays.evaluate(payload))
                elif payload == {"op": "private", "action": "session"}:
                    self.send_json(200, {"enabled": False, "email": None})
                else:
                    talk.respond(self, payload, self.faculties)
            elif self.path in ("/api/social-memory", "/api/continuity-memory"):
                store = social_store if self.path == "/api/social-memory" else continuity_store
                try:
                    self.send_json(200, store.handle(payload, self.study_path))
                except (OSError, sqlite3.Error):
                    self.send_json(503, {"error": "Lab memory unavailable. Check the --study-db path."})
            elif self.path == "/api/study":
                try:
                    result = study_api.handle(payload, self.study_store())
                except (OSError, sqlite3.Error):
                    self.send_json(503, {"error": "Local storage unavailable. Check the --study-db path."})
                    return
                self.send_json(200, result)
            elif self.path == "/api/evaluate":
                self.send_json(200, evaluate(payload))
            else:
                fields(payload, ("scenario", "message", "model"))
                if not self.model_lock.acquire(blocking=False):
                    self.send_json(429, {"error": "A model request is already running"})
                    return
                try:
                    self.send_json(200, converse(payload["scenario"], payload["message"], payload["model"], self.faculties))
                finally:
                    self.model_lock.release()
        except Conflict as error:
            self.send_json(409, {"error": str(error)})
        except ModelError as error:
            self.send_json(502, {"error": str(error)})
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError) as error:
            self.send_content(400, json.dumps({"error": str(error)}).encode(), "application/json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--model-config", help="Local JSON model configuration; defaults to offline mock only")
    parser.add_argument("--developer-db", type=Path, default=Handler.developer_path,
                        help="SQLite file for the local developer console")
    parser.add_argument("--study-db", type=Path, default=Handler.study_path,
                        help="SQLite file for local checkpoints and experiment memory")
    parser.add_argument("--organism-web", type=Path,
                        help="Trusted local Organism web directory for duplex speech")
    args = parser.parse_args()
    if args.organism_web:
        missing = sorted(p for p in talk.MODULES if not talk.asset(args.organism_web, p))
        if missing:
            parser.error(f"Incomplete Organism web directory. Missing {missing[0]}")
    try:
        faculties = load_faculties(args.model_config)
    except (OSError, ValueError, TypeError) as error:
        parser.error(str(error))
    class ConfiguredHandler(Handler):
        pass
    ConfiguredHandler.faculties = faculties
    ConfiguredHandler.developer_path = args.developer_db
    ConfiguredHandler.study_path = args.study_db
    ConfiguredHandler.organism_web = args.organism_web
    with ThreadingHTTPServer(("127.0.0.1", args.port), ConfiguredHandler) as server:
        print(f"Cognitive Lab: http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
