"""End-to-end HTTP checks for the local voice lab with synthetic turns."""
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest

from cognitive_agent.lab import Handler
from cognitive_agent.talk import MODULES
from cognitive_agent.models import ChatCompletionsFaculty, MockFaculty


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
        for path in ("/talk", "/lumen.js", "/lumen.css", "/lumen-audio.mjs"):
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
        body = {**TURN, "now": 2, "turns": [PAST], "model": "fake"}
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
