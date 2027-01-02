"""Exercise the isolated preview locally without a deployment or provider calls."""
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from cognitive_agent import talk
from deploy.lumen import handler


ROOT = Path(__file__).resolve().parents[1]
TURN = {"op": "turn", "now": 0, "turns": [], "message": "How are you?",
        "history": False, "model": "gemini"}
HOST = "preview.invalid"


class PreviewTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"VERCEL": "1", "VERCEL_ENV": "preview"}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        stream = patch.object(talk, "stream_reply", return_value=["An", " answer."])
        self.stream = stream.start()
        self.addCleanup(stream.stop)
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.port = server.server_port
        thread = threading.Thread(target=server.serve_forever, args=(.01,), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)

    def request(self, data=None, *, path="/api/lumen", status=200, **headers):
        request_headers = {"Host": HOST, "Origin": "https://" + HOST,
                           "Content-Type": "application/json", **headers}
        if data is not None and not isinstance(data, bytes):
            data = json.dumps(data).encode()
        conn = HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request("GET" if data is None else "POST", path, data, request_headers)
            response = conn.getresponse()
            body = response.read()
            self.assertEqual(response.status, status, body[:200])
            self.assertIn("no-store", response.getheader("Cache-Control", ""))
            self.assertNotIn(b"token-marker", body)
            if "ndjson" in response.getheader("Content-Type"):
                return [json.loads(line) for line in body.splitlines()]
            return json.loads(body)
        finally:
            conn.close()

    def test_private_mode_requires_its_own_configuration(self):
        self.assertFalse(self.request()["privateEnabled"])
        config = {"LUMEN_SUPABASE_URL": "https://" + "v" * 20 + ".supabase.co",
                  "LUMEN_SUPABASE_PUBLISHABLE_KEY": "sb_publishable_" + "K" * 32}
        with patch.dict(os.environ, config):
            meta = self.request()
            self.assertTrue(meta["privateEnabled"])
            for value in config.values():
                self.assertNotIn(value, json.dumps(meta))
        request = {"op": "private", "action": "session"}
        self.assertEqual(self.request(request), {"enabled": False, "email": None})
        self.request(request, status=403, Origin="https://elsewhere.invalid")
        self.request({**request, "action": "code", "email": "person@example.invalid"}, status=503)
        self.request({**request, "token": "invalid"}, status=400)
        self.stream.assert_not_called()

    def test_mock_and_observer_without_credentials(self):
        config = self.request()
        self.assertTrue(config["hosted"] and config["organism"])
        self.assertTrue(config["physical"])
        self.assertEqual([m["label"] for m in config["models"]], ["mock"])
        view = self.request({"op": "view", "now": 0, "turns": []})
        self.assertEqual(view["view"], config["view"])
        result = self.request({**TURN, "model": "mock"})
        self.assertIn("view", result[0])
        self.assertEqual(result[-1], {"done": True})
        self.request(TURN, status=400, Authorization="Bearer token-marker")
        self.stream.assert_not_called()

    def test_studio_replays_without_gateway_or_private_memory(self):
        trial = {"op": "studio", "version": 1, "events": []}
        with patch.object(handler, "gateway") as gateway, \
             patch("deploy.lumen.private_api.respond") as private, \
             patch.object(talk, "propose_question") as draft:
            result = self.request(trial)
            self.assertEqual(result["frames"][0]["at"], 0)
            self.assertEqual(len(result["frames"][0]["entities"]), 2)
            progress = self.request({**trial, "events": [["time", 60], ["restart"]]})
            self.assertEqual(progress["frames"][-1]["at"], 60)
            events = result["presets"]["becoming"]
            playback = self.request({**trial, "events": events}, **{"x-vercel-oidc-token": "token-marker"})
            self.assertEqual(len(playback["frames"]), len(events) + 1)
            self.assertEqual(self.request(trial, **{"x-vercel-oidc-token": "token-marker"}), result)
            self.request(trial, Origin="https://elsewhere.invalid", status=403)
            self.request(trial, **{"Content-Type": "text/plain"}, status=400)
            for extra in ({"model": "gemini"}, {"action": "session"}, {"events": {}}, {"version": 2},
                          {"voice": "Moth"}, {"transcript": "synthetic"},
                          {"events": [["day", "robot", {"voice": "Moth"}]]}):
                self.request({**trial, **extra}, status=400)
            gateway.assert_not_called()
            private.assert_not_called()
            draft.assert_not_called()
            self.stream.assert_not_called()

    def test_stays_uses_only_synthetic_conversations(self):
        trial = dict(op="stays", paths="different", story="stage", days=3, quiet=False)
        with patch.object(handler, "gateway") as gateway, patch("deploy.lumen.private_api.respond") as private:
            entities = self.request(trial)["entities"]
            self.assertEqual([e["decision"]["topic"] for e in entities], ["Robotics", "Music"])
            self.request(dict(trial, account="other"), status=400)
            self.request(dict(trial, story="private transcript"), status=400)
            self.request(trial, Origin="https://elsewhere.invalid", status=403)
            gateway.assert_not_called()
            private.assert_not_called()
            self.stream.assert_not_called()

    def test_rehearsal_never_opens_a_private_session_or_gateway(self):
        trial = dict(op="rehearsal", version=1, history="different", listener="none", measurements={})
        with patch.object(handler, "gateway") as gateway, patch("deploy.lumen.private_api.respond") as private:
            result = self.request(trial, **{"x-vercel-oidc-token": "token-marker"})
            self.assertTrue(result["recipes"])
            self.assertTrue(result["line"])
            self.assertEqual(result, self.request(trial))
            self.assertEqual(result["source"], "example")
            measured = self.request({**trial, "measurements": result["measurements"]})
            self.assertEqual(measured["source"], "measured")
            self.assertEqual(measured["days"], result["days"])
            self.request(trial, Origin="https://elsewhere.invalid", status=403)
            for extra in ({"audio": [0]}, {"measurements": {"pcm": [0]}}, {"action": "session"},
                          {"model": "gemini"}, {"transcript": "synthetic"}):
                self.request({**trial, **extra}, status=400)
            gateway.assert_not_called()
            private.assert_not_called()
            self.stream.assert_not_called()

    def test_identity_and_interests_stay_local_with_a_gateway_model_selected(self):
        for message in ("What's your name?", "What are you curious about?"):
            request = {**TURN, "message": message}
            records = self.request(request, **{"x-vercel-oidc-token": "token-marker"})
            self.assertEqual(records, self.request({**request, "model": "mock"}))
            self.assertTrue(records[1]["text"])
            self.assertEqual(records[-1], {"done": True})
        self.stream.assert_not_called()

    def test_social_experiment_on_preview_has_no_server_persistence_or_faculty_calls(self):
        trial = dict(op="social", kind="simulate", memory=None, profile="balanced", days=30,
                     patterns=dict(mira="warm", rowan="mixed", theo="brusque"))
        with patch.object(talk, "propose_question") as draft:
            response = self.request(trial, **{"x-vercel-oidc-token": "token-marker"})
            self.assertEqual(response["summary"]["theo"]["sessions"], 30)
            self.assertEqual(self.request(dict(op="social", kind="summary", memory=None))
                             ["summary"]["theo"]["sessions"], 0)
            self.request({"op": "load"}, path="/api/social-memory", status=404)
            self.request(dict(trial, model="gemini"), status=400)
            draft.assert_not_called()
            self.stream.assert_not_called()

    def test_continuity_replays_without_server_storage_or_provider_credentials(self):
        journal = dict(version=1, person="mira", story="robot", profile="balanced", adjustment=0,
                       events=[["arrive", 3, "mira", "verified", "private", "warm"]])
        data = dict(op="continuity", journal=journal, event=["check", 1, 14])
        with patch.object(talk, "propose_question") as draft:
            result = self.request(data, **{"x-vercel-oidc-token": "token-marker"})
            self.assertEqual(result["phase"], "asked")
            self.assertEqual(self.request(data), result)
            self.assertIsNone(self.request(dict(data, event=None))["phone"]["question"])
            self.request(dict(data, generate=True), status=400)
            self.request({"op": "load"}, path="/api/continuity-memory", status=404)
            draft.assert_not_called()
            self.stream.assert_not_called()

    def test_feedback_comparison_works_with_or_without_gateway(self):
        trial = {"op": "reactions", "traits": self.request()["profiles"]["balanced"], "quiet": 12}
        with patch.object(talk, "propose_question") as draft:
            result = self.request(trial)
            self.assertEqual(result, self.request(trial, **{"x-vercel-oidc-token": "token-marker"}))
            self.assertEqual(result["results"]["neutral"]["retry"], 2)
            self.assertEqual(result["results"]["quiet"]["action"], "hold")
            draft.assert_not_called()
            self.stream.assert_not_called()

    def test_initiative_requires_separate_generation_opt_in(self):
        injected = {"x-vercel-oidc-token": "token-marker"}
        profiles = self.request(**injected)["profiles"]
        robot = {"at": 0, "done": 2, "message": "A robot.", "reply": "Interesting.", "cut": False}
        body = {"op": "initiative", "turns": [robot], "now": 14, "quiet": 12, "enabled": True,
                "model": "gemini", "traits": profiles["bold"], "generate": False, "history": False}
        with patch.object(talk, "propose_question", return_value="What changed between tests?") as draft:
            self.assertEqual(self.request(body, **injected)["source"], "Offline")
            draft.assert_not_called()
            result = self.request({**body, "generate": True}, **injected)
            self.assertEqual(result["source"], "Model")
            self.assertEqual(draft.call_args.kwargs["token"], "token-marker")
            self.assertEqual(draft.call_args.args[1:3], ("Robotics", []))
            self.assertEqual(draft.call_count, 1)
            self.stream.assert_not_called()

    def test_only_fixed_gateway_and_per_request_preview_credential(self):
        injected = {"x-vercel-oidc-token": "token-marker"}
        config = self.request(**injected)
        self.assertEqual(config["models"], [
            {"label": "mock", "name": "Offline", "remote": False},
            {"label": "gemini", "name": "google/gemini-3.5-flash-lite", "remote": True},
            {"label": "openai", "name": "openai/gpt-4.1-mini", "remote": True},
        ])
        for model in config["models"][1:]:
            turn = dict(TURN, model=model["label"])
            records = self.request(turn, **injected)
            self.assertIn("view", records[0])
            self.assertEqual(records[1:], [{"text": "An"}, {"text": " answer."}, {"done": True}])
            faculty = self.stream.call_args.args[0]
            self.assertEqual(faculty.endpoint, "https://ai-gateway.vercel.sh/v1/chat/completions")
            self.assertEqual(faculty.model, model["name"])
            self.assertEqual(self.stream.call_args.kwargs["token"], "token-marker")
            self.request(turn, status=400)
            self.request(dict(TURN, model=model["name"]), status=400, **injected)
        self.assertNotIn("VERCEL_OIDC_TOKEN", os.environ)
        del os.environ["VERCEL"]
        self.request(TURN, status=400, **injected)
        os.environ["VERCEL_OIDC_TOKEN"] = "server-token-marker"
        self.request(TURN)
        self.assertEqual(self.stream.call_args.kwargs["token"], "server-token-marker")
        os.environ["VERCEL"] = "1"
        for mode in ("production", "development", ""):
            os.environ["VERCEL_ENV"] = mode
            self.request(TURN, status=400, **injected)
        self.assertEqual(self.stream.call_count, 3)

    def test_rejects_cross_origin_overrides_and_malformed_bodies(self):
        os.environ["VERCEL_OIDC_TOKEN"] = "token-marker"
        for origin in ("", "http://" + HOST, "https://elsewhere.invalid", "null"):
            self.request(TURN, status=403, Origin=origin)
        self.request(TURN, status=403, Host=HOST + "/bad", Origin="https://" + HOST + "/bad")
        for data in (None, TURN):
            self.request(data, path="/api/other", status=404)
        self.request(TURN, status=400, **{"Content-Type": "text/plain"})
        for key in ("endpoint", "token", "model", "key_env", "apiKey"):
            self.request({**TURN, key: "https://elsewhere.invalid"}, status=400)
        for raw in (b"{", b"\xff", b"[]", b"[" * 2000):
            self.request(raw, status=400)
        self.request(TURN, status=400, **{"Content-Length": "256001"})
        self.stream.assert_not_called()


class PackageTests(unittest.TestCase):
    def test_per_deployment_settings_accept_publishable_keys_only_in_preview(self):
        with TemporaryDirectory() as tmp:
            command = [sys.executable, "-B", str(ROOT / "scripts/build_lumen_preview.py"),
                       "--bundle-supabase", tmp]
            env = {**os.environ, "LUMEN_SUPABASE_URL": "https://" + "t" * 20 + ".supabase.co",
                   "LUMEN_SUPABASE_PUBLISHABLE_KEY": "sb_secret_test_marker"}
            result = subprocess.run(command, env=env, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn(b"test_marker", result.stderr)
            self.assertEqual(list(Path(tmp).iterdir()), [])
            env["LUMEN_SUPABASE_PUBLISHABLE_KEY"] = "sb_publishable_" + "A" * 30
            subprocess.run(command, env=env, check=True)
            settings = json.loads((Path(tmp) / "cognitive_agent/lumen-project.json").read_text())
            self.assertEqual(settings, {key:env[key] for key in
                ("LUMEN_SUPABASE_URL", "LUMEN_SUPABASE_PUBLISHABLE_KEY")})
            script = ("import os; from cognitive_agent.private_store import configuration; "
                      "os.environ.clear(); os.environ.update(VERCEL_ENV='preview', VERCEL='1'); "
                      "assert configuration(); os.environ['VERCEL_ENV']='production'; "
                      "assert configuration() is None")
            subprocess.run([sys.executable, "-BE", "-c", script], cwd=tmp, check=True)

    def test_standalone_build_with_only_allowlisted_files_and_rewrites(self):
        with TemporaryDirectory() as tmp:
            dest = Path(tmp)
            command = [sys.executable, "-B", str(ROOT / "scripts/build_lumen_preview.py"), tmp]
            subprocess.run(command, check=True)
            assets = {"public/" + name for name in (
                "lumen.html", "lumen.js", "lumen.css", "lumen-audio.mjs", "initiative.mjs",
                "studio.html", "studio.css", "studio.mjs", "stays.css", "stays.mjs",
                "becoming.css", "becoming.mjs", "becoming-audio.mjs",
                "rehearsal.css", "rehearsal.mjs", "rehearsal-worker.mjs", "rehearsal-render.mjs", "rehearsal-ear.mjs",
                "private.html", "private.css", "private.mjs", "private-client.mjs",
                "registry.css", "registry.mjs", "attunement.css", "attunement.mjs",
                "entities.html", "entities.css", "entities.mjs", "lilbot.html", "bot.css", "bot.mjs",
                "voice-development.mjs", "voice-tap.mjs", "voice-analysis.mjs", "voice-worklet.mjs",
                "continuity.html", "continuity.css", "continuity.mjs", "continuity-store.mjs", "handoff-clock.mjs",
                "social.html", "social.css", "social.mjs", "social-memory.mjs", "relationships.mjs")}
            python = {"cognitive_agent/" + name + ".py" for name in (
                "__init__", "core", "store", "models", "lumen", "lumen_stream", "initiative", "reactions", "talk",
                "entities", "studio", "becoming", "rehearsal", "playground",
                "personal", "private_api", "private_store", "voice_memory", "registry", "retention", "stays",
                "study", "study_probes", "meeting", "loan", "social", "social_api", "continuity", "recall")}
            self.assertEqual({p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file()},
                             assets | python | {"vercel.json", "api/lumen.py"})
            config = json.loads((dest / "vercel.json").read_text())
            self.assertEqual(config["outputDirectory"], "public")
            for page in ("private", "studio", "entities"):
                rule = next(h for h in config["headers"] if h["source"] == f"/{page}(\\.html)?")
                headers = {h["key"]: h["value"] for h in rule["headers"]}
                self.assertIn("no-store", headers["Cache-Control"])
                self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
                self.assertIn("connect-src 'self'", headers["Content-Security-Policy"])
                self.assertIn("script-src 'self' 'wasm-unsafe-eval';", headers["Content-Security-Policy"])
                self.assertIn("worker-src 'self' blob:;", headers["Content-Security-Policy"])
                if page == "studio":
                    self.assertEqual(headers["Permissions-Policy"], "microphone=()")
                else:
                    self.assertNotIn("microphone=()", headers.get("Permissions-Policy", ""))
            face = next(h for h in config["headers"] if h["source"] == r"/lilbot(\.html)?")
            self.assertNotIn("wasm-unsafe-eval", str(face))
            self.assertIn("frame-ancestors 'none'", str(face))
            analysis = next(h for h in config["headers"] if h["source"] == r"/voice-analysis\.mjs")
            headers = {h["key"]: h["value"] for h in analysis["headers"]}
            self.assertIn("no-store", headers["Cache-Control"])
            self.assertIn("script-src 'self';", headers["Content-Security-Policy"])
            self.assertIn("connect-src 'none'", headers["Content-Security-Policy"])
            worker = next(h for h in config["headers"] if h["source"] == r"/rehearsal-worker\.mjs")
            policy = next(h["value"] for h in worker["headers"] if h["key"] == "Content-Security-Policy")
            self.assertIn("script-src 'self' 'wasm-unsafe-eval';", policy)
            self.assertIn("connect-src 'self'", policy)
            routes = {row["source"]: row["destination"] for row in config["rewrites"]}
            expected = dict.fromkeys(("/", "/cognitive-agent", "/talk"), "/lumen.html")
            expected["/social"] = "/social.html"
            expected["/private"] = "/private.html"
            expected["/continuity"] = "/continuity.html"
            expected["/lilbot"] = "/lilbot.html"
            expected["/entities"] = "/entities.html"
            expected["/studio"] = "/studio.html"
            expected.update({f"/organism/{name}": f"https://organism-eight.vercel.app/{name}"
                             for name in set(talk.MODULES) | {"melody.mjs", "performance-score.mjs", "chimera/chimera.wasm",
                              "chimera/cmudict.txt", "chimera/LICENSE.txt", "chimera/CMUDICT-LICENSE.txt"}})
            self.assertEqual(routes, expected)
            subprocess.run([sys.executable, "-BE", "-c", "from api.lumen import handler"],
                           cwd=tmp, check=True)
            rerun = subprocess.run(command, capture_output=True)
            self.assertNotEqual(rerun.returncode, 0)
            self.assertIn(b"empty output directory", rerun.stderr)
