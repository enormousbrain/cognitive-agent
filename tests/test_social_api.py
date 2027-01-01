"""Cross-session experiments over the actual loopback lab and a fresh server."""
from contextlib import contextmanager
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from cognitive_agent.initiative import PRESETS
from cognitive_agent.lab import Handler
from cognitive_agent.social import empty_memory

SIM = dict(op="social", kind="simulate", memory=None, profile="balanced", days=0,
           patterns={"mira": "warm", "rowan": "mixed", "theo": "brusque"})
DB = "/api/social-memory"
ROBOT = dict(at=0, done=2, message="A walking robot. SYNTHETIC-MARKER", reply="Interesting.", cut=False)
ASK = dict(at=14, done=16, initiative="Robotics", quiet=12, traits=PRESETS["bold"],
           reply="How did it balance?", cut=False)
RESPONSE = dict(at=20, done=22, message="Great question!", reply="Thanks.", cut=False)


class LabAPI(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.database = Path(tmp.name) / "lab.sqlite3"

    @contextmanager
    def server(self):
        class Local(Handler):
            study_path = self.database

            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Local) as server:
            self.port = server.server_port
            thread = threading.Thread(target=server.serve_forever, args=(.01,), daemon=True)
            thread.start()
            try:
                yield
            finally:
                server.shutdown()
                thread.join()

    def request(self, data=None, path="/api/lumen", status=200, **headers):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            body = json.dumps(data) if data is not None else None
            conn.request("POST" if body else "GET", path, body, {"Content-Type": "application/json", **headers})
            response = conn.getresponse()
            payload = response.read()
            self.assertEqual(response.status, status, payload[:200])
            if status == 200:
                self.assertEqual(response.getheader("Cache-Control"), "no-store")
                return json.loads(payload) if path.startswith("/api/") else payload
        finally:
            conn.close()


class ContinuityAPITests(LabAPI):
    def test_continuity_handoff_survives_restart_and_rejects_stale_decisions(self):
        endpoint = "/api/continuity-memory"
        journal = dict(version=1, person="mira", story="robot", profile="balanced", adjustment=0, events=[])
        trial = dict(op="continuity", journal=journal, event=None)
        with self.server():
            for path in ("/", "/talk", "/social"):
                self.assertIn(b'href="/continuity"', self.request(path=path))
            for path in ("/continuity", "/continuity.css", "/continuity.mjs",
                         "/continuity-store.mjs", "/handoff-clock.mjs"):
                self.assertTrue(self.request(path=path))
            self.request({"op": "load"}, endpoint, 403, Origin="https://example.invalid")
            self.assertEqual(self.request(trial)["phase"], "opening")
            self.assertFalse(self.database.exists())
            self.request(dict(op="save", revision=0, journal=journal), endpoint)
        with self.server():
            saved = self.request({"op": "load"}, endpoint)
            self.assertEqual(saved["journal"], journal)
            events = [["arrive", 3, "mira", "verified", "private", "warm"], ["check", 1, 6], ["check", 1, 14]]
            for event, phase in zip(events, ("ready", "waiting", "asked"), strict=True):
                view = self.request(dict(trial, event=event))
                self.assertEqual(view["phase"], phase)
                journal["events"].append(event)
                write = dict(op="save", revision=saved["revision"], journal=journal)
                saved = self.request(write, endpoint)
                self.request(write, endpoint, 409)
            self.assertIn("wider feet", view["phone"]["question"])
            self.request(dict(trial, event=events[-1]), status=400)
        with self.server():
            restored = self.request({"op": "load"}, endpoint)
            self.assertEqual(self.request(dict(trial, journal=restored["journal"])), view)
            self.assertIsNone(self.request({"op": "load"}, DB)["memory"])


class SocialAPITests(LabAPI):
    def test_routes_and_protection(self):
        with self.server():
            for path in ("/", "/study", "/talk"):
                self.assertIn(b'href="/social"', self.request(path=path))
            for path in ("/social", "/social.css", "/social.mjs", "/relationships.mjs", "/social-memory.mjs"):
                self.assertTrue(self.request(path=path))
            self.request({"op": "load"}, DB, 403, Origin="https://example.invalid")
            self.assertFalse(self.database.exists())
            for data in (dict(SIM, days=True), dict(SIM, days=31), dict(SIM, profile="unknown"),
                         dict(SIM, model="mock"), dict(SIM, memory={}), dict(SIM, generate=True)):
                self.request(data, status=400)

    def test_save_only_selected_prefix_then_reopen_and_forget(self):
        with self.server(), patch("cognitive_agent.talk.propose_question") as draft, \
                patch("cognitive_agent.talk.stream_reply") as reply:
            preview = self.request(SIM)
            staged = self.request(dict(SIM, days=17))
            self.assertFalse(self.database.exists())
            for key, series in preview["people"].items():
                self.assertEqual(staged["history"][key], [f["confidence"] for f in series[1:18]])
                self.assertEqual(len(staged["memory"]["people"][key]), 17)
            saved = self.request(dict(op="save", revision=0, memory=staged["memory"]), DB)
            self.request(dict(op="save", revision=0, memory=empty_memory()), DB, 409)
            draft.assert_not_called()
            reply.assert_not_called()
        with self.server():
            state = self.request({"op": "load"}, DB)
            self.assertEqual(state, saved)
            run = self.request(dict(SIM, memory=state["memory"]))
            for key, series in run["people"].items():
                self.assertEqual(series[0]["probe"], preview["people"][key][17]["probe"])
            deleted = self.request(dict(op="delete", revision=saved["revision"]), DB)
            self.assertIsNone(deleted["memory"])
            self.request(dict(op="save", revision=saved["revision"], memory=saved["memory"]), DB, 409)

    def test_live_outcomes_require_authorized_history_and_remain_detached(self):
        data = dict(op="social", kind="learn", memory=None, person="mira", turns=[ROBOT, ASK, RESPONSE])
        with self.server():
            result = self.request(data)
            self.assertEqual(result, self.request(data))
            self.assertEqual(result["outcomes"], ["encouraged"])
            self.assertEqual(result["memory"]["people"], {"mira": [["encouraged"]], "rowan": [], "theo": []})
            self.assertGreater(result["summary"]["mira"]["confidence"], .55)
            self.assertNotIn("SYNTHETIC-MARKER", json.dumps(result))
            self.assertFalse(self.database.exists())
            for attack in (dict(data, person="someone"), dict(data, confidence=1),
                           dict(data, turns=[ASK]), dict(data, turns=[ROBOT, dict(ASK, quiet=3)]),
                           dict(data, turns=[ROBOT, dict(ASK, cancelled=True)])):
                self.request(attack, status=400)
            self.assertFalse(self.request(dict(data, turns=[ROBOT, ASK]))["outcomes"])
            cancelled = dict(ASK, cut=True, cancelled=True)
            self.assertFalse(self.request(dict(data, turns=[ROBOT, cancelled, RESPONSE]))["outcomes"])
            self.assertEqual(self.request(dict(data, turns=[ROBOT, dict(ASK, cut=True)]))["outcomes"],
                             ["interrupted"])
