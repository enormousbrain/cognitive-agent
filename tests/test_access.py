"""Full HTTP, SDK, grants and SQLite with synthetic profiles on random loopback ports."""
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from cognitive_agent import developers, lab, sdk
from cognitive_agent.models import ChatCompletionsFaculty, ModelError


class AccessTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "demo.db"

        class Local(lab.Handler):
            developer_path = self.path
            faculties = {"cloud": ChatCompletionsFaculty("cloud", "https://example.invalid", "example")}

        self.faculties = Local.faculties
        server = ThreadingHTTPServer(("127.0.0.1", 0), Local)
        self.url = f"http://127.0.0.1:{server.server_port}"
        thread = Thread(target=server.serve_forever, args=(.01,), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.profile = dict(version=1, name="Sol", curiosity=.8, energy=.7, model="mock",
                            explore="mock", voice="Text", rate=1.35, input="text",
                            history=False, fallback="stop", daily_limit=100)
        self.entity = self.command("create", config=self.profile)["id"]

    def command(self, action, **args):
        return developers.console(self.path, self.faculties, dict(action=action, **args))

    def grant(self, scope="talk"):
        return self.command("issue", id=self.entity, revision=1, label="device", scope=scope)

    def client(self, token):
        return sdk.EntityClient(self.url, self.entity, token)

    def denied(self, status, operation, *args, **kwargs):
        with self.assertRaises(sdk.EntityError) as failure:
            operation(*args, **kwargs)
        self.assertEqual(failure.exception.status, status)

    def test_grant_is_entity_scoped_and_read_cannot_escalate(self):
        grant = self.grant("read")
        token = grant["token"]
        read = self.client(token)
        self.assertEqual(read.describe()["capabilities"], ["read", "session"])
        self.denied(403, read.turn, "Hello")
        session = self.client(read.session()["token"])
        self.denied(403, session.turn, "Hello")
        self.denied(403, session.session)
        other = self.command("create", config=self.profile)["id"]
        self.denied(401, sdk.EntityClient(self.url, other, token).describe)
        self.assertNotIn(token.encode(), self.path.read_bytes())
        info = self.command("get", id=self.entity)
        self.assertNotIn(token, json.dumps(info))
        self.assertEqual(info["used"], 0)
        self.assertNotIn("digest", info["keys"][0])

    def test_key_is_a_relationship_and_five_minute_session_rejoins_only_that_thread(self):
        root = self.grant()
        client = self.client(root["token"])
        other = self.client(self.grant()["token"])
        client.turn("Call me Mira.")
        question = "What is my name?"
        self.assertNotIn("Mira", other.turn(question)["reply"])
        self.assertNotIn("Mira", json.dumps(self.command("get", id=self.entity)))
        with patch("time.time", return_value=2_200_000_000):
            auth = client.session()
            session = self.client(auth["token"])
            self.assertEqual(auth["expires_at"], 2_200_000_300)
            self.assertIn("Mira", session.turn(question)["reply"])
        with patch("time.time", return_value=auth["expires_at"]):
            self.denied(401, session.describe)
        new = self.client(client.session()["token"])
        self.command("revoke", id=self.entity, revision=1, key_id=root["key_id"])
        self.denied(401, client.describe)
        self.denied(401, new.turn, "Hello")
        self.assertEqual(other.describe()["name"], "Sol")
        with developers.transaction(self.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM threads").fetchone()[0], 1)
            self.assertFalse(db.execute("SELECT * FROM sessions").fetchall())

    def test_retry_after_reconnect_and_reuse_conflict(self):
        grant = self.grant()
        client = self.client(grant["token"])
        first = client.turn("Hi", request_id="event-1")
        session = self.client(client.session()["token"])
        second = session.turn("Hello", request_id="event-2")
        self.assertGreater(second["revision"], first["revision"])
        self.assertEqual(session.turn("Hi", request_id="event-1"), first)
        self.denied(409, client.turn, "different", request_id="event-1")
        info = self.command("get", id=self.entity)
        self.assertEqual(info["used"], 2)
        self.assertEqual(info["keys"][0]["used"], 2)
        self.assertEqual(info["memory"]["entries"], [])
        self.assertEqual(set(first), {"entity_id","request_id","revision","delivery","voice","reply"})

    def test_revoke_while_provider_is_drafting_rolls_back_every_write(self):
        grant = self.grant()
        client = self.client(grant["token"])
        self.command("save", id=self.entity, revision=1, config=dict(self.profile, model="cloud"))

        def interrupted(*args, **kwargs):
            self.command("revoke", id=self.entity, revision=2, key_id=grant["key_id"])
            yield "synthetic stale output"

        with patch("cognitive_agent.talk.stream_reply", interrupted):
            self.denied(401, client.turn, "How are you?")
        with developers.transaction(self.path) as db:
            for table in ["threads", "attempts", "sessions", "grants"]:
                self.assertFalse(db.execute(f"SELECT * FROM {table}").fetchall())
            self.assertIsNone(developers.lookup(db, self.entity)["lease"])

    def test_pending_and_failed_attempts_cannot_duplicate_provider_calls(self):
        client = self.client(self.grant()["token"])
        self.command("save", id=self.entity, revision=1, config=dict(self.profile, model="cloud"))

        def interrupted(*args, **kwargs):
            self.denied(409, client.turn, "How are you?", request_id="a")
            self.denied(409, client.turn, "How are you?", request_id="b")
            yield "partial"
            raise ModelError("synthetic")

        with patch("cognitive_agent.talk.stream_reply", interrupted):
            self.denied(502, client.turn, "How are you?", request_id="a")
        self.denied(409, client.turn, "How are you?", request_id="a")
        self.assertEqual(self.command("get", id=self.entity)["used"], 1)

    def test_rate_limit_and_quota_are_enforced_before_execution(self):
        client = self.client(self.grant()["token"])
        with patch("time.time", return_value=2_200_000_000):
            for i in range(12):
                client.turn("Hi", request_id=str(i))
            self.denied(429, client.turn, "next")
            self.assertEqual(client.turn("Hi", request_id="0")["revision"], 1)
            other = self.client(self.grant()["token"])
            self.command("save", id=self.entity, revision=1, config=dict(self.profile, daily_limit=12))
            self.denied(429, other.turn, "next")
        with patch("time.time", return_value=2_200_086_400):
            self.assertEqual(client.turn("Hi", request_id="0")["revision"], 13)

    def test_delete_cascades_and_different_keys_can_reuse_ids(self):
        clients = [self.client(self.grant()["token"]) for _ in range(2)]
        for client in clients:
            client.session()
            client.turn("Hello", request_id="device")
        self.command("delete", id=self.entity, revision=1)
        for client in clients:
            self.denied(401, client.describe)
        with developers.transaction(self.path) as db:
            for table in ("threads", "grants", "attempts", "sessions"):
                self.assertEqual(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)

    def test_sdk_rejects_unsafe_destinations_and_invalid_messages(self):
        token = self.grant()["token"]
        for url in ("http://example.invalid", "https://id@host", "https://host/?token=x",
                    "https://host\n", "http://localhost.example", "http://localhost:0"):
            with self.assertRaises(ValueError):
                sdk.EntityClient(url, self.entity, token)
        client = self.client(token)
        for message, key in (("", "a"), ("A"*1601, "b"), ("x", "a/b")):
            with self.assertRaises(ValueError):
                client.turn(message, request_id=key)
        self.denied(400, client.turn, token)
        self.assertNotIn(token, repr(client))
