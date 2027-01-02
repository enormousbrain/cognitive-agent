"""Synthetic loopback requests against the local console and protected preview.

Only model output and the clock are replaced. Each local test gets a new
temporary SQLite file. The hosted tab must never open this file or Studio.
"""
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from cognitive_agent import developers, lab, personal, talk
from cognitive_agent.models import ChatCompletionsFaculty, ModelError
from deploy import lumen


def profile(**changes):
    return dict(dict(version=1, name="Nova", curiosity=.45, energy=.7, model="mock",
                     explore="mock", voice="Text", input="text", rate=1.35,
                     fallback="mock", daily_limit=100, history=False), **changes)


class HTTPTest(unittest.TestCase):
    def setUp(self):
        stub = patch.object(talk, "stream_reply", return_value=["Synthetic ", "answer."])
        self.stream = stub.start()
        self.addCleanup(stub.stop)

    def serve(self, handler):
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.port = server.server_port
        thread = Thread(target=server.serve_forever, args=(.01,), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)

    def post(self, payload, status=200, *, origin="same", mime="application/json", site="same-origin"):
        headers = {"Host": self.host, "Sec-Fetch-Site": site, "Content-Type": mime}
        if origin:
            headers["Origin"] = self.origin if origin == "same" else origin
        http = HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            http.request("POST", self.path, json.dumps(payload).encode(), headers)
            response = http.getresponse()
            body = json.load(response)
            self.assertEqual(response.status, status, body)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertNotIn("Set-Cookie", response.headers)
            return body
        finally:
            http.close()


class LocalConsole(HTTPTest):
    path = "/api/console"

    def setUp(self):
        super().setUp()
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "console" / "synthetic.sqlite3"

        class Local(lab.Handler):
            faculties = {name: ChatCompletionsFaculty(name, "https://model.invalid", "synthetic")
                         for name in ("dialogue", "science")}
            developer_path = self.db

            def log_message(self, *args):
                pass

        self.serve(Local)
        self.faculties = Local.faculties
        self.host = f"127.0.0.1:{self.port}"
        self.origin = "http://" + self.host

    def create(self, **settings):
        return self.post(dict(action="create", config=profile(**settings)))

    def change(self, entity, action, status=200, **updates):
        payload = dict(action=action, id=entity["id"], revision=entity["revision"])
        return self.post({**payload, **updates}, status)

    def get(self, entity, status=200):
        return self.post(dict(action="get", id=entity["id"]), status)

    def test_same_origin_required_even_for_list(self):
        for headers in [dict(origin=None), dict(origin="https://other.invalid"),
                        dict(origin=self.origin + "/"), dict(site="cross-site")]:
            with self.subTest(headers=headers):
                self.post(dict(action="list"), 403, **headers)
        self.post(dict(action="list"), 400, mime="text/plain")
        self.assertFalse(self.db.exists())
        self.assertEqual(self.post(dict(action="list")), {"entities": []})

    def test_rejects_provider_credentials_unknown_routes_and_nonportable_state(self):
        for changes in [dict(version=True), dict(id="other"), dict(name=""), dict(energy=True),
                        dict(curiosity=2), dict(history=1), dict(rate=1.27), dict(voice="own"),
                        dict(input="upload"), dict(fallback="other"), dict(daily_limit=True),
                        dict(daily_limit=1001), dict(model="absent"), dict(explore="absent"),
                        dict(endpoint="https://other.invalid"), dict(token="synthetic"),
                        dict(memory=personal.empty())]:
            with self.subTest(changes=changes):
                self.post(dict(action="create", config=profile(**changes)), 400)
        self.assertEqual(self.post(dict(action="list"))["entities"], [])
        self.stream.assert_not_called()

    def test_same_starting_profile_has_separate_identity_history_and_receipts(self):
        first, second = self.create(), self.create()
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(first["config"], second["config"])
        self.change(first, "turn", message="Call me Mira.")
        recalled = self.change(first, "turn", message="What is my name?")
        unseen = self.change(second, "turn", message="What is my name?")
        self.assertIn("Mira", recalled["receipt"]["reply"])
        self.assertNotIn("Mira", json.dumps(unseen))
        self.assertEqual(self.get(first), recalled)
        summaries = self.post(dict(action="list"))["entities"]
        self.assertEqual([item["used"] for item in summaries], [2, 1])
        for item in summaries:
            self.assertNotIn("memory", item)
            self.assertNotIn("receipt", item)
        cleared = self.change(first, "clear")
        self.assertEqual(cleared["memory"], personal.empty())
        self.assertIsNone(cleared["receipt"])
        self.assertEqual(cleared["used"], 2)
        self.assertEqual(self.change(cleared, "delete"), {"deleted": True})
        self.get(first, 404)
        self.assertEqual(self.get(second), unseen)
        self.stream.assert_not_called()

    def test_atomic_config_revision_and_immutable_name(self):
        initial = self.create()
        state = self.change(initial, "turn", message="Hello.")
        self.assertEqual(self.change(state, "save", 409, config=profile(name="Sol"))["error"],
                         "immutable_name")
        new = self.change(state, "save", config=profile(voice="Moth", input="local", energy=.8))
        self.assertEqual(new["revision"], initial["revision"] + 1)
        self.assertEqual(new["memory"], state["memory"])
        self.assertEqual(new["receipt"], state["receipt"])
        for action, updates in [("turn", {"message": "Stale."}), ("save", {"config": profile()}),
                                ("clear", {}), ("delete", {})]:
            with self.subTest(action=action):
                self.assertEqual(self.change(state, action, 409, **updates)["error"], "refresh_required")
        self.change(new, "turn", 400, message="Hello.", revision=True)
        self.change(new, "turn", 400, message="Hello.", memory=personal.empty())
        self.assertEqual(self.get(new), new)
        self.assertEqual(self.change(new, "turn", message="Hello.")["receipt"]["voice"], "Moth")

    def test_routes_by_observation_and_shares_only_opted_in_recent_history(self):
        entity = self.create(model="dialogue", explore="science")
        greeting = self.change(entity, "turn", message="Hello.")
        self.assertEqual(greeting["receipt"]["route"], "model")
        self.assertEqual(greeting["receipt"]["source"], "dialogue")
        self.assertEqual(greeting["receipt"]["reply"], "Synthetic answer.")
        noticed = self.change(entity, "turn", message="I built a small robot.")
        self.assertEqual(noticed["receipt"]["route"], "explore")
        self.assertEqual(noticed["receipt"]["source"], "science")
        self.assertEqual(self.stream.call_args.args[0].label, "science")
        self.assertEqual(self.stream.call_args.args[2], [])
        entity = self.change(entity, "save", config=dict(entity["config"], history=True))
        for message in ("What is your name?", "What is my name?", "Please stay quiet."):
            result = self.change(entity, "turn", message=message)
            self.assertEqual(result["receipt"]["source"], "kernel")
        self.assertEqual(self.stream.call_count, 2)
        self.change(entity, "turn", message="Let's continue.")
        history = self.stream.call_args.args[2]
        self.assertIn(("Hello.", "Synthetic answer."), history)
        self.assertNotIn("What is my name?", str(history))

    def test_disconnected_model_obeys_saved_fallback_and_keeps_identity_local(self):
        offline = self.create(model="dialogue", fallback="mock")
        stopped = self.create(model="dialogue", fallback="stop")
        del self.faculties["dialogue"]
        answer = self.change(offline, "turn", message="Hello.")
        self.assertEqual(answer["receipt"]["source"], "fallback")
        self.assertEqual(self.change(stopped, "turn", 502, message="Hello.")["error"],
                         "provider_unavailable")
        identity = self.change(stopped, "turn", message="What is your name?")
        self.assertEqual(identity["receipt"]["source"], "kernel")
        self.assertIn("Nova", identity["receipt"]["reply"])
        self.stream.assert_not_called()

    def test_failed_provider_uses_budget_but_never_commits_partial_text(self):
        def interrupted(*args, **kwargs):
            yield "Never commit a partial reply."
            raise ModelError("Synthetic provider error")

        self.stream.side_effect = interrupted
        with patch.object(developers, "time") as clock:
            clock.time.return_value = 86400 * 20000 + 100
            entity = self.create(model="dialogue", fallback="stop", daily_limit=2)
            self.change(entity, "turn", 400, message=" ")
            self.assertEqual(self.change(entity, "turn", 502, message="Hi.")["error"],
                             "provider_unavailable")
            failed = self.get(entity)
            self.assertEqual(failed["used"], 1)
            self.assertEqual(failed["memory"], personal.empty())
            self.assertIsNone(failed["receipt"])
            entity = self.change(entity, "save", config=dict(entity["config"], fallback="mock"))
            saved = self.change(entity, "turn", message="Hello.")
            self.assertEqual(saved["receipt"]["source"], "fallback")
            self.assertEqual(len(saved["memory"]["entries"]), 1)
            self.assertNotIn("partial reply", json.dumps(saved))
            cleared = self.change(entity, "clear")
            self.assertEqual(self.change(cleared, "turn", 429, message="Again.")["error"], "daily_limit")
            self.assertEqual(self.stream.call_count, 2)
            clock.time.return_value += 86400
            self.assertEqual(self.get(cleared)["used"], 0)
            self.assertEqual(self.change(cleared, "turn", message="Hi.")["used"], 1)

    def test_in_flight_turn_cannot_resurrect_a_cleared_thread(self):
        entity = self.create(model="dialogue")

        def during_generation(*args, **kwargs):
            self.assertEqual(self.change(entity, "turn", 409, message="Second.")["error"], "busy")
            self.change(entity, "clear")
            return ["Late answer."]

        self.stream.side_effect = during_generation
        self.assertEqual(self.change(entity, "turn", 409, message="First.")["error"], "refresh_required")
        state = self.get(entity)
        self.assertEqual(state["memory"], personal.empty())
        self.assertIsNone(state["receipt"])
        self.assertEqual(state["used"], 1)
        self.stream.side_effect = None
        self.change(state, "turn", message="Next.")


class HostedSandbox(HTTPTest):
    path = "/api/lumen"
    host = "preview.invalid"
    origin = "https://preview.invalid"

    def setUp(self):
        super().setUp()
        environment = patch.dict(os.environ, {"VERCEL_ENV": "preview",
                                              "VERCEL_OIDC_TOKEN": "synthetic-only"}, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        self.serve(lumen.handler)

    def validate(self, **changes):
        return self.post(dict(op="sandbox", action="validate", config=profile(**changes)))

    def test_tab_supplies_the_journal_without_private_or_local_storage(self):
        with patch("sqlite3.connect") as database, patch("cognitive_agent.private_api.respond") as private:
            entity = self.validate()
            self.assertEqual(set(entity), {"config", "id"})
            self.assertNotEqual(entity["id"], self.validate()["id"])
            payload = dict(op="sandbox", **entity, message="Call me Mira.", memory=personal.empty())
            result = self.post(payload)
            self.assertEqual(set(result), {"memory", "receipt"})
            probe = dict(payload, message="What is my name?")
            self.assertNotIn("Mira", json.dumps(self.post(probe)))
            resumed = self.post(dict(probe, memory=result["memory"]))
            self.assertIn("Mira", resumed["receipt"]["reply"])
            database.assert_not_called()
            private.assert_not_called()
            self.stream.assert_not_called()

    def test_preview_rejects_other_origins_and_invalid_or_future_journals(self):
        entity = self.validate()
        payload = dict(op="sandbox", **entity, message="Hello.", memory=personal.empty())
        self.post(payload, 403, origin="https://other.invalid")
        self.post(dict(payload, config=profile(model="unavailable")), 400)
        self.post(dict(payload, id="invalid"), 400)
        self.post(dict(payload, owner="other"), 400)
        future = personal.record(personal.empty(), 2**52, "Later.", "OK.", False)
        self.post(dict(payload, memory=future), 400)
        self.post(dict(op="sandbox", action="list"), 400)
        self.stream.assert_not_called()

    def test_gateway_token_stays_on_server_and_failures_have_safe_errors(self):
        entity = self.validate(model="openai", explore="gemini", fallback="stop")
        payload = dict(op="sandbox", **entity, message="I made a robot.", memory=personal.empty())
        result = self.post(payload)
        self.assertEqual(result["receipt"]["source"], "gemini")
        self.assertEqual(self.stream.call_args.kwargs["token"], "synthetic-only")
        self.assertNotIn("synthetic-only", json.dumps(result))
        self.stream.side_effect = ModelError("Synthetic upstream details")
        self.assertEqual(self.post(payload, 502), {"error": "provider_unavailable"})


if __name__ == "__main__":
    unittest.main()
