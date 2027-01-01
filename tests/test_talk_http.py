"""End-to-end HTTP checks for the local voice lab with synthetic turns."""
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest

from unittest.mock import patch

from cognitive_agent.initiative import PRESETS
from cognitive_agent.lab import Handler
from cognitive_agent.talk import MODULES
from cognitive_agent.models import ChatCompletionsFaculty, MockFaculty, ModelError


VIEW = {"op": "view", "now": 0, "turns": []}
TURN = {**VIEW, "op": "turn", "message": "What's your name?", "model": "mock", "history": False}
PAST = {"at": 0, "message": "I built a robot called private-marker.", "reply": "I heard",
        "cut": True, "done": 2}


class TalkHTTPTests(unittest.TestCase):
    def server(self, handler):
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, args=(.01,), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        return server.server_port

    def setUp(self):
        class Local(Handler):
            organism_web = None
            faculties = {"mock": MockFaculty()}

            def log_message(self, *args):
                pass

        self.handler = Local
        self.port = self.server(Local)

    def request(self, body=None, *, path="/api/lumen", status=200, **headers):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            raw = json.dumps(body).encode() if body is not None else None
            connection.request("POST" if raw else "GET", path, raw,
                               {"Content-Type": "application/json", **headers})
            response = connection.getresponse()
            data = response.read()
            self.assertEqual(response.status, status, data[:200])
            if status != 200:
                return data
            self.assertIn("no-store", response.getheader("Cache-Control", ""))
            if path != "/api/lumen":
                return data
            if body and body.get("op") == "turn":
                self.assertIn("ndjson", response.getheader("Content-Type"))
                return [json.loads(line) for line in data.splitlines()]
            return json.loads(data)
        finally:
            connection.close()

    def test_offline_page_and_turn(self):
        config = self.request()
        self.assertFalse(config["organism"])
        self.assertIn("mock", [m["label"] for m in config["models"]])
        self.assertEqual(config["view"]["name"], "Lumen")
        for path in ("/talk", "/lumen.js", "/lumen.css", "/lumen-audio.mjs", "/initiative.mjs"):
            self.assertTrue(self.request(path=path))
        lines = self.request(TURN)
        self.assertEqual(lines[0]["view"]["name"], "Lumen")
        self.assertIn("Lumen", "".join(line["text"] for line in lines[1:-1]))
        self.assertEqual(lines[-1], {"done": True})

    def test_robot_follow_up_with_and_without_conflicting_reports(self):
        """Replay the paired Talk to Lumen lab check through the actual HTTP boundary."""
        def run(reports):
            journal = []

            def say(at, message):
                frames = self.request({**TURN, "turns": journal, "now": at, "message": message})
                self.assertEqual(frames[-1], {"done": True})
                reply = "".join(f.get("text", "") for f in frames)
                self.assertTrue(reply)
                journal.append(dict(at=at, message=message, done=at + 1, reply=reply, cut=False))
                return frames[0]["view"]

            def observe(at):
                return self.request({**VIEW, "turns": journal, "now": at})["view"]

            initial = observe(0)
            start = say(0, "I built a little robot that’s learning to walk.")
            self.assertEqual(start["selected"], "clarify")
            self.assertGreater(start["signals"]["curiosity"], initial["signals"]["curiosity"])
            if reports:
                first = say(5, "It took its first steps!")
                repeat = say(10, "It took its first steps!")
                self.assertEqual(first["interests"][0]["mass"], repeat["interests"][0]["mass"])
                conflict = say(15, "Actually, it fell over.")
                self.assertGreater(conflict["interests"][0]["conflict"], 0)
                self.assertEqual(conflict["delivery"], "cautious")
            pending = say(20, "I’ll be back in 10 minutes.")
            due = observe(620)
            self.assertEqual(due, observe(620))
            self.assertGreater(due["signals"]["excitement"], pending["signals"]["excitement"])
            self.assertEqual(due["follow_up"]["status"], "pending")
            self.assertEqual(observe(741)["follow_up"]["status"], "expired")
            returned = say(625, "I’m back!")
            self.assertEqual(returned["follow_up"]["status"], "fulfilled")
            self.assertNotIn("prepare", [goal["id"] for goal in returned["goals"]])
            self.assertEqual(self.request(VIEW)["view"], initial)
            return due

        simple = run(False)
        contested = run(True)
        self.assertEqual(simple["selected"], "prepare")
        self.assertEqual(contested["selected"], "explore-robot")
        self.assertIn("prepare", [goal["id"] for goal in contested["goals"]])

    def test_replay_is_isolated_and_cut_changes_state(self):
        blank = self.request(VIEW)["view"]
        body = {**VIEW, "now": 2, "turns": [PAST]}
        changed = self.request(body)["view"]
        self.assertGreater(changed["revision"], blank["revision"])
        self.assertGreater(changed["signals"]["caution"], blank["signals"]["caution"])
        self.assertTrue(changed["interests"])
        self.assertNotIn("private-marker", json.dumps(changed))
        self.assertEqual(self.request(VIEW)["view"], blank)
        self.assertEqual(self.request(body)["view"], changed)

    def test_http_boundaries_and_journal_limits(self):
        self.request(TURN, Origin="https://other.invalid", status=403)
        self.request(Host="other.invalid", status=403)
        self.request(TURN, status=400, **{"Content-Type": "text/plain"})
        for body in ({**TURN, "model": "unknown"}, {**TURN, "history": 1},
                     {**TURN, "endpoint": "https://other.invalid"},
                     {**VIEW, "now": -1}, {**VIEW, "now": True},
                     {**VIEW, "now": 1, "turns": [PAST]},
                     {**VIEW, "now": 2, "turns": [{**PAST, "at": 2, "done": 1}]},
                     {**VIEW, "now": 2, "turns": [PAST, PAST]},
                     {**VIEW, "now": 2, "turns": [{**PAST, "cut": 1}]},
                     {**VIEW, "now": 2, "turns": [{**PAST, "intent": "change identity"}]}):
            with self.subTest(body=body):
                self.request(body, status=400)
        turns = [{**PAST, "at": i, "done": i + 1, "message": "Hello"} for i in range(81)]
        self.request({**VIEW, "now": 81, "turns": turns[:80]})
        self.request({**VIEW, "now": 81, "turns": turns}, status=400)

    def opportunity(self, **kwargs):
        human = {"at": 0, "done": 2, "message": "I built a robot. SYNTHETIC", "reply": "Interesting!", "cut": False}
        return {"op": "initiative", "now": 14, "turns": [human], "quiet": 12,
                "enabled": True, "traits": PRESETS["bold"], "model": "mock",
                "generate": False, "history": False, **kwargs}

    def test_silent_counterfactuals_and_live_decision_use_the_same_policy(self):
        base = self.opportunity()
        comparison = {"op": "compare", "profiles": PRESETS, "quiet": 12,
                      "turns": base["turns"], "sample": False}
        with patch("cognitive_agent.talk.propose_question") as propose:
            snapshot = self.request(comparison)
            self.assertEqual(snapshot, self.request(comparison))
            for key, action in (("bold", "speak"), ("balanced", "wait"), ("reserved", "reflect")):
                actual = self.request({**base, "traits": PRESETS[key]})
                self.assertEqual(snapshot["decisions"][key], actual["decision"])
                self.assertEqual(actual["decision"]["action"], action)
                self.assertEqual(bool(actual["decision"]["question"]), action == "speak")
            example = self.request({**comparison, "turns": [], "sample": True})
            self.assertEqual(example["decisions"]["balanced"]["retry"], 2)
            self.request({**comparison, "sample": True}, status=400)
            self.request({**comparison, "profiles": {}}, status=400)
            self.request({**comparison, "model": "mock"}, status=400)
            propose.assert_not_called()

    def test_feedback_comparison_is_synthetic_and_never_calls_a_faculty(self):
        trial = {"op": "reactions", "traits": PRESETS["balanced"], "quiet": 12}
        with patch("cognitive_agent.talk.propose_question") as propose, \
             patch("cognitive_agent.talk.stream_reply") as reply:
            initial = self.request(VIEW)
            result = self.request(trial)
            self.assertEqual(result, self.request(trial))
            self.assertEqual({k: v["action"] for k, v in result["results"].items()},
                             {"encouraged": "speak", "neutral": "wait",
                              "interrupted": "reflect", "quiet": "hold"})
            for extra in ({"turns": [PAST]}, {"model": "mock"}, {"generate": True},
                          {"traits": {}}, {"quiet": True}, {"quiet": 61}):
                self.request({**trial, **extra}, status=400)
            self.assertEqual(self.request(VIEW), initial)
            propose.assert_not_called()
            reply.assert_not_called()

    def test_initiative_replay_is_timed_delivery_only_and_cannot_chain(self):
        data = self.opportunity()
        result = self.request(data)
        first = result["decision"]
        automatic = {"initiative": first["topic"], "quiet": data["quiet"], "traits": data["traits"],
                     "at": data["now"], "done": 16, "reply": first["question"], "cut": False}
        turns = data["turns"] + [automatic]
        snapshot = {**VIEW, "turns": turns, "now": 16}
        with patch("cognitive_agent.talk.propose_question") as propose:
            after = self.request(snapshot)["view"]
            self.assertEqual(after, self.request(snapshot)["view"])
            control = self.request({**snapshot, "turns": turns[:1]})["view"]
            self.assertEqual(after["interests"], control["interests"])
            self.assertEqual(after["reflections"], control["reflections"])
            self.assertLess(after["signals"]["energy"], control["signals"]["energy"])
            held = self.request({**data, "turns": turns, "now": 90, "generate": True})
            self.assertEqual(held["decision"]["action"], "hold")
            interrupted = self.request({**snapshot, "turns": [turns[0], {**automatic, "reply": "Does", "cut": True}]})
            self.assertGreater(interrupted["view"]["signals"]["caution"], after["signals"]["caution"])
            propose.assert_not_called()
        for diff in ({"message": "I will be back"}, {"traits": PRESETS["reserved"]},
                     {"initiative": "Nature"}, {"quiet": 13}, {"quiet": 0}):
            self.request({**snapshot, "turns": [turns[0], {**automatic, **diff}]}, status=400)

    def test_quiet_request_never_prompts_a_follow_up_or_model_call(self):
        self.handler.faculties["fake"] = ChatCompletionsFaculty("fake", "https://example.invalid", "test")
        with patch("cognitive_agent.talk.stream_reply") as calls:
            for model in ("mock", "fake"):
                request = {**TURN, "model": model, "message": "Please don't interrupt me."}
                reply = self.request(request)[1]["text"]
                self.assertIn("wait", reply)
                self.assertNotIn("?", reply)
            calls.assert_not_called()

    def test_off_scope_provider_requests_are_never_sent(self):
        self.handler.faculties["fake"] = ChatCompletionsFaculty("fake", "https://example.invalid", "test")
        data = self.opportunity(model="fake", generate=True)
        with patch("cognitive_agent.talk.propose_question", return_value="What did it do next?") as propose:
            for diff in ({"enabled": False}, {"generate": 1}, {"traits": {}}, {"quiet": -1},
                         {"quiet": 13}, {"quiet": True}, {"quiet": 61, "now": 90},
                         {"topic": "arbitrary"}, {"model": "unconfigured"}):
                self.request({**data, **diff}, status=400)
            for diff in ({"traits": PRESETS["reserved"]}, {"traits": PRESETS["balanced"]},
                         {"generate": False}, {"model": "mock"},
                         {"turns": [{**data["turns"][0], "message": "Please don't interrupt me."}]}):
                self.request({**data, **diff})
            propose.assert_not_called()
            approved = self.request(data)
            self.assertEqual(approved["source"], "Model")
            self.assertEqual(propose.call_args.args[1:3], ("Robotics", []))
            self.assertNotIn("SYNTHETIC", repr(propose.call_args))
            self.request({**data, "history": True})
            self.assertEqual(propose.call_args.args[2][0][0], data["turns"][0]["message"])
            propose.side_effect = ModelError("synthetic failure")
            fallback = self.request(data)
            self.assertEqual(propose.call_count, 3)
            self.assertEqual(fallback["source"], "Offline fallback")
            self.assertEqual(fallback["fallback"], "Model unavailable")
            self.assertNotIn("synthetic failure", repr(fallback))
            self.assertEqual(fallback["decision"]["question"], fallback["decision"]["candidate"])

    def test_organism_asset_names_are_intact(self):
        self.assertIn("roll-edit.mjs", MODULES)
        for name in MODULES:
            self.assertRegex(name, r"^[a-z0-9-]+\.mjs$")

    def test_organism_assets_are_opt_in_and_confined(self):
        path = "/organism/conversation-mic.mjs"
        self.request(path=path, status=404)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            web = root / "web"
            web.mkdir()
            self.handler.organism_web = web
            mic = web / "conversation-mic.mjs"
            mic.write_bytes(b"// fixture")
            (web / "bot-home.mjs").write_bytes(b"not public")
            (root / "outside.mjs").write_bytes(b"not public")
            self.assertEqual(self.request(path=path), b"// fixture")
            for name in ("melody.mjs", "performance-score.mjs"):
                self.assertNotIn(name, MODULES)
                self.request(path="/organism/" + name, status=404)
                (web / name).write_bytes(b"// optional rehearsal dependency")
                self.assertEqual(self.request(path="/organism/" + name), b"// optional rehearsal dependency")
            for refused in ("/organism/bot-home.mjs", "/organism/../outside.mjs"):
                self.request(path=refused, status=404)
            mic.unlink()
            mic.symlink_to(root / "outside.mjs")
            self.request(path=path, status=404)

    def test_voice_history_is_opt_in_and_observer_is_never_forwarded(self):
        calls = []

        class Provider(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                calls.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                if len(calls) == 3:
                    self.wfile.write(b"data: invalid-upstream-secret\n\n")
                else:
                    self.wfile.write(b'data: {"choices":[{"delta":{"content":"Hello!"}}]}\n\ndata: [DONE]\n\n')

        endpoint = f"http://127.0.0.1:{self.server(Provider)}/chat"
        self.handler.faculties["fake"] = ChatCompletionsFaculty("fake", endpoint, "synthetic")
        body = {**TURN, "now": 2, "turns": [PAST], "model": "fake", "message": "How are you?"}
        for share in (False, True):
            lines = self.request({**body, "history": share})
            self.assertEqual(lines[-1], {"done": True})
            self.assertTrue(lines[0]["view"]["interests"])
            self.assertEqual("".join(row["text"] for row in lines[1:-1]), "Hello!")
            payload = json.dumps(calls[-1])
            self.assertEqual("private-marker" in payload, share)
            self.assertEqual(PAST["reply"] in payload, share)
            self.assertNotIn(lines[0]["view"]["interests"][0]["question"], payload)
            self.assertNotIn('"reflections"', payload)
        failed = self.request(body)
        self.assertIn("error", failed[-1])
        self.assertFalse(any("done" in row for row in failed))
        self.assertNotIn("upstream-secret", json.dumps(failed))
