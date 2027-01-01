"""Validate the outbound Supabase contract without sending any credentials."""
from email.message import Message
from io import BytesIO
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from cognitive_agent.private_store import Fault, Store


class Request:
    def __init__(self):
        self.headers = Message()
        self.private_cookies = []


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.url = "https://synthetic.invalid"
        self.handler = Request()
        self.store = Store(self.handler, (self.url, "test-publishable-key"))
        patcher = patch("cognitive_agent.private_store.build_opener")
        self.opener = patcher.start().return_value
        self.addCleanup(patcher.stop)

    def responses(self, *records):
        self.opener.open.side_effect = [BytesIO(json.dumps(record).encode()) for record in records]

    def test_otp_then_user_then_rpc_never_forwards_browser_or_provider_credentials(self):
        self.responses({}, {"access_token": "test-access-token", "refresh_token": "test-refresh-token",
                            "expires_in": 3600},
                       {"id": "owner", "email": "mira@example.invalid", "email_confirmed_at": "2026-01-01",
                        "role": "authenticated", "is_anonymous": False},
                       {"status": "ok"})
        self.store.request("Mira@example.invalid")
        self.store.verify("Mira@example.invalid", "12345678")
        self.store.rpc("attach", "synthetic-device")
        reqs = [c.args[0] for c in self.opener.open.call_args_list]
        self.assertEqual([req.full_url for req in reqs], [self.url + path for path in (
            "/auth/v1/otp", "/auth/v1/verify", "/auth/v1/user", "/rest/v1/rpc/lumen_session")])
        self.assertEqual([req.get_method() for req in reqs], ["POST", "POST", "GET", "POST"])
        self.assertEqual(json.loads(reqs[1].data), {
            "email": "mira@example.invalid", "type": "email", "token": "12345678"})
        for i, req in enumerate(reqs):
            self.assertEqual(req.get_header("Apikey"), "test-publishable-key")
            self.assertEqual(req.get_header("Authorization"), None if i < 2 else "Bearer test-access-token")
            self.assertNotIn("test-refresh", str(req.headers))
        self.assertEqual(set(json.loads(reqs[3].data)), {"p_op", "p_device", "p_revision", "p_data"})

    def test_wrong_confirmed_address_cannot_set_session_cookies(self):
        self.responses({"access_token": "test-access-token", "refresh_token": "test-refresh-token",
                        "expires_in": 3600},
                       {"id": "other", "email": "other@example.invalid", "email_confirmed_at": "2026-01-01",
                        "role": "authenticated", "is_anonymous": False})
        with self.assertRaises(Fault) as error:
            self.store.verify("mira@example.invalid", "012345")
        self.assertEqual(error.exception.code, "code")
        self.assertEqual(self.handler.private_cookies, [])
        self.assertIsNone(self.store.access)
        self.assertIsNone(self.store.refresh)

    def test_unconfirmed_and_anonymous_accounts_cannot_acquire_memory(self):
        for overrides in ({"is_anonymous": True}, {"email_confirmed_at": None}, {"role": "anon"}):
            self.store.access = "synthetic-access"
            self.responses({**{"id":"owner", "email":"mira@example.invalid", "email_confirmed_at":"ok",
                                "role":"authenticated", "is_anonymous":False}, **overrides})
            with self.assertRaises(Fault) as exc:
                self.store.user()
            self.assertEqual(exc.exception.status, 401)
            self.assertIsNone(self.store.access)

    def test_failures_never_echo_supabase_response_or_credentials(self):
        for outcome, status in ((429, 429), (400, 400), (500, 400)):
            self.opener.open.side_effect = HTTPError(self.url, outcome, "private detail", {}, BytesIO(b"private"))
            with self.assertRaises(Fault) as exc:
                self.store.request("mira@example.invalid")
            self.assertEqual(exc.exception.status, status)
            self.assertNotIn("private", str(exc.exception))
        self.opener.open.side_effect = TimeoutError("account name")
        with self.assertRaises(Fault) as exc:
            self.store.request("mira@example.invalid")
        self.assertEqual(exc.exception.status, 503)
        self.assertNotIn("account name", str(exc.exception))
