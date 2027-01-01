"""Exercise the local lab's study routes through real loopback HTTP requests."""
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from cognitive_agent.lab import Handler
from cognitive_agent.study import MAX_EVENTS


class StudyAPITests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "local" / "study.sqlite"
        self.provider = Mock()
        self.addCleanup(self.provider.respond.assert_not_called)

    @contextmanager
    def server(self):
        class LocalHandler(Handler):
            study_path = self.path
            faculties = {"mock": self.provider, "hosted": self.provider}

            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), LocalHandler) as server:
            self.base = f"http://127.0.0.1:{server.server_port}"
            thread = threading.Thread(target=server.serve_forever, args=(.02,))
            thread.start()
            try:
                yield
            finally:
                server.shutdown()
                thread.join()

    def api(self, body=None, *, status=200, **headers):
        payload = None if body is None else json.dumps(body).encode()
        req = Request(self.base + "/api/study", payload, {"Content-Type": "application/json", **headers})
        try:
            response = urlopen(req, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            self.assertEqual(response.code, status)
            if status != 403:
                self.assertEqual(response.headers.get_content_type(), "application/json")
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                result = json.load(response)
                if status >= 400:
                    self.assertIn("error", result)
                return result

    def test_study_page_and_assets(self):
        with self.server():
            with urlopen(self.base + "/") as response:
                self.assertIn(b'href="/study"', response.read())
            with urlopen(self.base + "/study") as response:
                self.assertEqual(response.headers.get_content_type(), "text/html")
                html = response.read().decode()
            for path, mime in (("/study.css", "text/css"), ("/study.js", "application/javascript"),
                               ("/meeting.css", "text/css"), ("/meeting.js", "application/javascript")):
                self.assertIn(path, html)
                with urlopen(self.base + path) as response:
                    self.assertEqual(response.headers.get_content_type(), mime)
                    self.assertTrue(response.read())

    def test_meeting_checkpoints_bind_outcomes_to_the_actual_check(self):
        with self.server():
            journal = self.api()["meeting"]
            journal["events"].append({"kind": "meeting", "cue": "offer", "allow_detail": False})
            saved = self.api({"op": "save", "scenario": journal, "slot": "a", "version": 0})
        with self.server():
            ref = {"version": saved["version"], "slot": "a"}
            scene = self.api({"op": "load", "slot": "a"})["run"]["frames"][-1]["meeting"]
            self.assertEqual(scene["pending"], "record")
            observed = {"kind": "meeting", "cue": "result", "item": "record",
                        "allow_detail": False, "outcome": "returned"}
            journal["events"].append(observed)
            request = {"op": "run", "base": ref, "scenario": journal}
            self.assertEqual(self.api(request)["frames"][-1]["meeting"]["pending"], "card")
            observed["item"] = "reader"
            self.api(request, status=400)
            self.assertEqual(self.api({"op": "load", "slot": "a"})["run"]["frames"][-1]["meeting"], scene)

    def test_all_presets_have_aligned_controls_and_offline_probes(self):
        with self.server():
            catalog = self.api()
            self.assertEqual(set(catalog["topics"]), set(catalog["weeks"]))
            self.assertTrue(catalog["weeks"])
            for topic, scenario in catalog["weeks"].items():
                with self.subTest(topic=topic):
                    run = self.api({"op": "run", "scenario": scenario, "base": None})
                    control = self.api({"op": "run", "scenario": {**scenario, "reflection": False},
                                        "base": None})
                    self.assertEqual(len(run["frames"]), len(scenario["events"]) + 1)
                    self.assertEqual([f["control"] for f in run["frames"]],
                                     [f["selected"] for f in control["frames"]])
                    self.assertTrue(run["reflections"])
                    self.assertFalse(control["reflections"])
                    self.assertTrue(run["turns"])
                    self.assertTrue(all(t["correct"] for t in run["turns"]))

    def test_checkpoint_reload_and_continuation_across_server_restart(self):
        with self.server():
            scenario = self.api()["weeks"]["sky"]
            split = next(i for i, e in enumerate(scenario["events"]) if e["kind"] == "swap")
            prefix = {**scenario, "events": scenario["events"][:split]}
            initial = self.api({"op": "run", "scenario": prefix, "base": None})
            saved = self.api({"op": "save", "slot": "a", "version": 0, "scenario": prefix})
            self.assertEqual(saved, {"version": 1, "time": initial["frames"][-1]["time"]})
            self.assertTrue(self.path.is_file())
        with self.server():
            self.assertEqual(self.api()["slots"]["a"], saved)
            self.assertEqual(self.api({"op": "load", "slot": "a"}), {"version": 1, "run": initial})
            ref = {"slot": "a", "version": 1}
            resumed = self.api({"op": "run", "scenario": scenario, "base": ref})
            self.assertEqual(resumed, self.api({"op": "run", "scenario": scenario, "base": None}))
            changed = {**scenario, "temperament": "reserved"}
            self.api({"op": "run", "scenario": changed, "base": ref}, status=400)
            self.assertEqual(self.api({"op": "load", "slot": "a"})["run"], initial)

    def test_stale_writes_and_resume_after_deletion(self):
        with self.server():
            scenario = self.api()["weeks"]["garden"]
            save = {"op": "save", "slot": "b", "version": 0, "scenario": scenario}
            self.api(save)
            self.api(save, status=409)
            self.api({"op": "run", "base": {"slot": "b", "version": 0},
                      "scenario": scenario}, status=409)
            self.api({"op": "delete", "slot": "b", "version": 0}, status=409)
            deleted = self.api({"op": "delete", "slot": "b", "version": 1})
            self.assertEqual(deleted, {"version": 2, "time": None})
            self.assertEqual(self.api()["slots"]["b"], deleted)
            self.api({"op": "load", "slot": "b"}, status=400)
            self.api({"op": "run", "base": {"slot": "b", "version": 1},
                      "scenario": scenario}, status=409)
            self.api({**save, "version": 1}, status=409)
            self.assertEqual(self.api({**save, "version": 2})["version"], 3)

    def test_unavailable_storage_returns_a_clear_error(self):
        self.path.parent.write_text("blocked", encoding="utf-8")
        with self.server():
            self.assertIn("--study-db", self.api(status=503)["error"])
            self.api({"op": "load", "slot": "a"}, status=503)

    def test_invalid_requests_cannot_save(self):
        with self.server():
            catalog = self.api()
            scenario = catalog["weeks"]["rhythm"]
            save = {"op": "save", "slot": "a", "version": 0, "scenario": scenario}
            self.api(status=403, Host="other.invalid")
            self.api(save, status=403, Origin="https://other.invalid")
            self.api(save, status=403, Host="other.invalid")
            self.api(save, status=400, **{"Content-Type": "text/plain"})
            for changes in ({"slot": "c"}, {"version": False}, {"state": {"stopped": False}}):
                self.api({**save, **changes}, status=400)
            for changes in ({"version": 2}, {"events": [{"kind": "stop"}] * (MAX_EVENTS + 1)},
                            {"events": [{"kind": "model_turn", "message": "synthetic"}]}):
                self.api({**save, "scenario": {**scenario, **changes}}, status=400)
            self.assertEqual(self.api()["slots"], catalog["slots"])
