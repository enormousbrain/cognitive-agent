"""Exercise the HTTP boundary independently of persistence and provider behavior."""
from contextlib import redirect_stderr
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import io
import json
import sqlite3
import threading
import unittest
from unittest.mock import patch

from cognitive_agent import public_api
from cognitive_agent.playground import Problem
from cognitive_agent.sdk import EntityClient

KEY = "ebk_" + "A" * 43
SESSION = "ebs_" + "B" * 43
ENTITY = "a" * 32
PATH = "/v1/entities/" + ENTITY
PROFILE = dict(id=ENTITY, name="Vega", model="mock", voice="Text",
               input="text", capabilities=["read", "talk"], revision=2)
BEARER = ("Authorization", "Bearer " + KEY)
JSON = ("Content-Type", "application/json")


class PublicHTTPTests(unittest.TestCase):
    def setUp(self):
        stub = patch.object(public_api.access, "request")
        self.request = stub.start()
        self.addCleanup(stub.stop)
        server = ThreadingHTTPServer(("127.0.0.1", 0), public_api.Handler)
        thread = threading.Thread(target=server.serve_forever, args=(.01,), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.port = server.server_port

    def check(self, status, method="GET", path=PATH, headers=(BEARER,), body=None):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            conn.putrequest(method, path)
            for header in headers:
                conn.putheader(*header)
            conn.endheaders(body)
            response = conn.getresponse()
            raw = response.read()
            self.assertEqual(response.status, status, raw)
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))
            self.assertNotIn(KEY.encode(), raw)
            if status != 200:
                self.assertEqual(json.loads(raw), {"error": public_api.ERRORS.get(status, "invalid_request")})
        finally:
            conn.close()

    def test_sdk_routes_and_output_projection(self):
        api = EntityClient(f"http://127.0.0.1:{self.port}", ENTITY, KEY)
        self.request.return_value = dict(PROFILE, memory="private", token=KEY)
        self.assertEqual(api.describe(), PROFILE)
        self.assertEqual(self.request.call_args.args[2:], (ENTITY, KEY, "describe", {}))
        self.request.return_value = dict(token=SESSION, expires_at=900, key=KEY)
        self.assertEqual(api.session(), {"token": SESSION, "expires_at": 900})
        self.assertEqual(self.request.call_args.args[2:], (ENTITY, KEY, "session", {}))
        turn = dict(entity_id=ENTITY, request_id="first", reply="Hello", voice="Text",
                    delivery="curious", revision=2)
        self.request.return_value = dict(turn, receipt="private")
        message = "🌙" * 1600
        self.assertEqual(api.turn(message, request_id="first"), turn)
        self.assertEqual(self.request.call_args.args[2:],
                         (ENTITY, KEY, "turn", {"request_id": "first", "message": message}))

    def test_no_ui_admin_or_browser_access_and_no_request_logging(self):
        with redirect_stderr(io.StringIO()) as log:
            for path in ("/", "/api/console", "/entities", "/v1/entities", "/" + PATH,
                         PATH + "/turns", PATH + "?token=" + KEY):
                self.check(404, path=path)
            self.check(404, "POST", "/api/console")
            self.check(501, "OPTIONS")
            for header in (("Origin", "https://example.invalid"), ("Origin", "null"),
                           ("Sec-Fetch-Site", "cross-site"), ("Host", "other.invalid")):
                self.check(403, headers=(BEARER, header))
        self.assertNotIn(KEY, log.getvalue())
        self.request.assert_not_called()

    def test_one_credential_and_unambiguous_framing_only(self):
        for headers in ((), (BEARER, BEARER), (("Authorization", KEY),), (("Cookie", KEY),),
                        (("Authorization", "Bearer  " + KEY),)):
            self.check(401, headers=headers)
        length = ("Content-Length", "2")
        self.check(400, headers=(BEARER, length), body=b"{}")
        for headers in [(JSON,), (length,), (length, length, JSON), (length, JSON, JSON),
                        (length, ("Content-Type", "text/plain")), (length, JSON, ("Content-Encoding", "gzip")),
                        (length, JSON, ("Transfer-Encoding", "chunked")),
                        (("Content-Length", "+2"), JSON), (("Content-Length", "24577"), JSON)]:
            self.check(400, "POST", PATH + "/sessions", (BEARER, *headers), b"{}")
        self.request.assert_not_called()

    def test_invalid_json_and_credential_inputs_never_reach_storage(self):
        for body in (b"[]", b"\xff", b'{"message":"one","message":"two","request_id":"a"}',
                     b'{"message":"one","request_id":"a","extra":1}',
                     b'{"message":"hi","request_id":null}', b'{"message":"hi","request_id":"a/b"}',
                     json.dumps({"message": KEY, "request_id": "one"}).encode(),
                     json.dumps({"message": "hi", "request_id": SESSION}).encode()):
            self.check(400, "POST", PATH + "/turns",
                       (BEARER, JSON, ("Content-Length", str(len(body)))), body)
        self.request.assert_not_called()

    def test_fail_closed_on_diagnostics_and_reflected_credentials(self):
        for status, exc in [(400, ValueError(KEY)), (409, Problem(409, KEY)),
                            (503, sqlite3.Error(KEY)), (500, RuntimeError(KEY))]:
            self.request.side_effect = exc
            self.check(status)
        self.request.side_effect = None
        self.request.return_value = dict(PROFILE, name=KEY)
        self.check(502)
        self.request.return_value = dict(token=KEY, expires_at=900)
        self.check(500, "POST", PATH + "/sessions", (BEARER, JSON, ("Content-Length", "2")), b"{}")
