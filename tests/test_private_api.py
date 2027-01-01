"""Two independent cookie jars exercise the real preview handler and kernel.

Only Supabase HTTPS and model inference are replaced. The matching database
contract runs separately in tests/private_lumen.sql.
"""
from copy import deepcopy
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from http.server import ThreadingHTTPServer
import json
import os
from threading import Thread
import unittest
from unittest.mock import patch
from uuid import uuid4

from cognitive_agent import private_store, talk
from deploy.lumen import handler

CONFIG = {"VERCEL": "1", "VERCEL_ENV": "preview",
          "LUMEN_SUPABASE_URL": "https://" + "t" * 20 + ".supabase.co",
          "LUMEN_SUPABASE_PUBLISHABLE_KEY": "sb_publishable_" + "A" * 28}
PLAN = "I’m printing wider feet for my robot."
HOST = "preview.invalid"
DAY = 86400


class SyntheticHost:
    def __init__(self):
        self.now = 1_900_000_000
        self.rows = {}
        self.tokens = {}
        self.requests = []

    def transport(self):
        def call(store, path, payload=None, *, bearer=False):
            self.requests.append(path)
            if path == "/auth/v1/otp":
                return {}
            if path == "/auth/v1/verify":
                if payload == {"type": "email", "token_hash": "f" * 56}:
                    account = "mira@example.invalid"
                elif payload.get("token") == "123456":
                    account = payload["email"]
                else:
                    raise private_store.Fault(400, "code")
            elif path == "/auth/v1/token?grant_type=refresh_token":
                account = self.tokens.pop(payload["refresh_token"])
            else:
                if not bearer or store.access not in self.tokens:
                    raise private_store.Fault(401, "auth")
                account = self.tokens[store.access]
                if path == "/auth/v1/user":
                    return {"id": account, "email": account, "role": "authenticated",
                            "is_anonymous": False, "email_confirmed_at": self.now}
                if path == "/auth/v1/logout?scope=local":
                    self.tokens.pop(store.access)
                    return {}
                if path != "/rest/v1/rpc/lumen_session":
                    raise AssertionError(path)
                return self.rpc(account, **payload)
            access, refresh = "access-" + uuid4().hex, "refresh-" + uuid4().hex
            self.tokens[access] = self.tokens[refresh] = account
            return {"access_token": access, "refresh_token": refresh, "expires_in": 3600}
        return call

    def rpc(self, account, p_op, p_device, p_revision, p_data):
        row = self.rows.setdefault(account, dict(revision=0, data=None, expires=0, device=None))
        mine = row["device"] == p_device
        if p_op == "leave":
            if mine:
                row.update(device=None, expires=0)
            return {"status": "ok"}
        if p_op in ("attach", "attach_listening"):
            if not mine and row["expires"] > self.now:
                return {"status": "busy"}
            row.update(device=p_device, since=self.now, allow=p_op == "attach_listening")
        elif not mine or row["expires"] <= self.now:
            return {"status": "lost"}
        elif p_revision != row["revision"]:
            return {"status": "stale"}
        elif p_op in ("forget", "save"):
            row.update(data=deepcopy(p_data), revision=p_revision + 1, allow=False)
        elif p_op != "read":
            raise AssertionError(p_op)
        row.update(expires=self.now + 75)
        return dict(deepcopy(row), now=self.now, status="ok")


class PrivateAPITests(unittest.TestCase):
    def setUp(self):
        self.host = SyntheticHost()
        self.jar = {}
        self.last_cookies = []
        for mock in (patch.dict(os.environ, CONFIG, clear=True),
                     patch.object(private_store.Store, "_call", self.host.transport())):
            mock.start()
            self.addCleanup(mock.stop)
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.port = server.server_port
        thread = Thread(target=server.serve_forever, args=(.01,), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)

    def post(self, action, status=200, *, origin="https://" + HOST, **args):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=8)
        try:
            cookies = "; ".join(k + "=" + v for k, v in self.jar.items())
            body = json.dumps({"op": "private", "action": action, **args})
            headers = {"Content-Type": "application/json", "Origin": origin, "Host": HOST, "Cookie": cookies}
            conn.request("POST", "/api/lumen", body, headers)
            res = conn.getresponse()
            raw = res.read()
            self.assertEqual(res.status, status, raw[:140])
            self.assertIn("no-store", res.getheader("Cache-Control"))
            self.assertNotIn(b"access-", raw)
            self.assertNotIn(b"refresh-", raw)
            self.last_cookies = res.headers.get_all("Set-Cookie", [])
            for line in self.last_cookies:
                for name, cookie in SimpleCookie(line).items():
                    self.assertTrue(name.startswith("__Host-lumen-"))
                    self.assertTrue(cookie["secure"] and cookie["httponly"])
                    self.assertEqual(cookie["samesite"], "Strict")
                    self.assertEqual(cookie["path"], "/")
                    self.assertFalse(cookie["domain"])
                    if cookie.value:
                        self.jar[name] = cookie.value
                    else:
                        self.jar.pop(name, None)
            if "ndjson" in res.getheader("Content-Type"):
                return [json.loads(line) for line in raw.splitlines()]
            return json.loads(raw)
        finally:
            conn.close()

    def login(self, email="mira@example.invalid"):
        self.jar = {}
        self.post("code", email=email)
        user = self.post("verify", email=email, code="123456")
        self.assertEqual(len(self.jar), 2)
        self.assertEqual(user["email"], email)
        return dict(account=user["account"], device=str(uuid4()))

    def start(self):
        laptop = self.login()
        self.assertEqual(self.post("attach", **laptop, allow=True)["entries"], [])
        frames = self.post("turn", **laptop, revision=0, message=PLAN, history=False, model="mock")
        self.assertIn("view", frames[0])
        self.assertTrue(frames[-1]["done"])
        reply = "".join(f.get("text", "") for f in frames)
        state = self.post("commit", **laptop, revision=0, message=PLAN, reply=reply, cut=False)
        self.assertTrue(state["entries"][0]["open"])
        self.assertFalse(state["canCheck"])
        return laptop

    def return_after_days(self):
        laptop = self.start()
        self.post("leave", **laptop)
        self.host.now += 3 * DAY
        phone = self.login()
        state = self.post("attach", **phone, allow=True)
        self.assertTrue(state["canCheck"])
        self.assertEqual(state["entries"][0]["message"], PLAN)
        self.assertEqual(state["now"] - state["entries"][0]["at"], 3 * DAY)
        return phone

    def test_auth_is_separate_from_access_to_the_preview(self):
        self.assertEqual(self.post("session"), {"enabled": True, "email": None,
                                                "authOrigin": CONFIG["LUMEN_SUPABASE_URL"]})
        self.post("attach", 401, device=str(uuid4()), account="other", allow=True)
        self.post("code", 403, email="user@example.invalid", origin="https://elsewhere.invalid")
        self.post("verify", 400, email="user@example.invalid", code="321098")
        self.assertFalse(self.host.rows)
        laptop = self.login()
        del self.jar["__Host-lumen-access"]
        self.assertEqual(self.post("session")["account"], laptop["account"])
        self.assertIn("/auth/v1/token?grant_type=refresh_token", self.host.requests)
        self.post("signout")
        self.assertFalse(self.jar)
        self.post("attach", 401, **laptop, allow=True)
        self.assertFalse(self.host.rows)

    def test_sign_in_link_binds_the_address_before_setting_cookies(self):
        email = "mira@example.invalid"
        self.post("verifyLink", 400, email=email, tokenHash="https://other.invalid/link")
        self.assertFalse(self.host.requests)
        self.post("verifyLink", 400, email="other@example.invalid", tokenHash="f" * 56)
        self.assertFalse(self.last_cookies)
        self.assertFalse(self.jar)
        user = self.post("verifyLink", email=email.upper(), tokenHash="f" * 56)
        self.assertEqual(user["email"], email)
        self.assertEqual(len(self.jar), 2)
        self.assertEqual(self.post("session")["account"], user["account"])

    def test_no_unconfigured_or_production_fallback(self):
        for override in ({"LUMEN_SUPABASE_URL": "https://other.invalid"},
                         {"LUMEN_SUPABASE_PUBLISHABLE_KEY": "sb_secret_never"},
                         {"VERCEL_ENV": "production"}, {"VERCEL": ""}):
            with patch.dict(os.environ, override):
                self.assertFalse(self.post("session")["enabled"])
                self.post("code", 503, email="test@example.invalid")
        self.assertEqual(self.host.requests, [])

    def test_phone_waits_then_receipts_a_single_actual_follow_up(self):
        phone = self.return_after_days()
        # Immediate caller-supplied silence does not skip the server clock.
        self.assertEqual(self.post("check", **phone, revision=1, quiet=58)["decision"]["action"], "wait")
        self.host.now += 6
        decision = self.post("check", **phone, revision=1, quiet=6)["decision"]
        self.assertEqual((decision["action"], decision["retry"]), ("wait", 8))
        self.host.now += 8
        result = self.post("check", **phone, revision=1, quiet=14)
        self.assertEqual(result["decision"]["action"], "speak")
        self.assertEqual(len(result["state"]["entries"]), 1)
        self.assertNotIn("candidate", result["decision"])
        self.post("check", 409, **phone, revision=1, quiet=15)
        self.post("commit", 400, **phone, revision=2, message=None, reply="Never spoken", cut=False)
        question = result["decision"]["question"]
        self.assertIn("wider feet", question)
        state = self.post("commit", **phone, revision=2, message=None, reply=question[:13], cut=True)
        self.assertIsNone(state["entries"][-1]["message"])
        self.assertEqual(state["entries"][-1]["reply"], question[:13])
        self.post("commit", 409, **phone, revision=2, message=None, reply=question, cut=False)
        self.assertFalse(self.post("attach", **phone, allow=True)["canCheck"])

    def test_disconnect_after_reserving_does_not_repeat_or_claim_delivery(self):
        phone = self.return_after_days()
        self.host.now += 14
        self.post("check", **phone, revision=1, quiet=14)
        self.host.now += DAY
        tablet = self.login()
        state = self.post("attach", **tablet, allow=True)
        self.assertFalse(state["canCheck"])
        self.assertEqual(state["entries"][-1]["reply"], "")
        self.assertEqual(state["confidence"], .55)
        self.post("commit", 409, **phone, revision=2, message=None, reply="", cut=True)

    def test_concurrent_devices_account_switch_and_deletion(self):
        laptop = self.start()
        phone = self.login()
        self.assertEqual(self.post("attach", 409, **phone, allow=True), {"error": "busy"})
        self.host.now += 76
        self.post("attach", **phone, allow=False)
        self.post("check", 400, **phone, revision=1, quiet=15)
        self.post("heartbeat", 409, **laptop, revision=1)
        other = self.login("someone@example.invalid")
        self.post("attach", 401, **phone, allow=True)
        self.assertEqual(self.post("attach", **other, allow=True)["entries"], [])
        self.host.now += 76
        phone = self.login()
        self.post("attach", **phone, allow=False)
        state = self.post("edit", **phone, revision=1, id="1", text="I’m growing basil.")
        self.assertNotIn("robot", json.dumps(state).lower())
        state = self.post("forget", **phone, revision=2)
        self.assertEqual(state["entries"], [])
        self.post("commit", 409, **phone, revision=1, message=PLAN, reply="Ok", cut=False)
        self.assertIsNone(self.host.rows[phone["account"]]["data"])

    def test_model_only_gets_authorized_text_from_this_account(self):
        laptop = self.start()
        with patch.object(talk, "stream_reply", return_value=["A reply."]) as stream, \
                patch.dict(os.environ, {"VERCEL_OIDC_TOKEN": "synthetic-gateway"}):
            for history in (False, True):
                self.post("turn", **laptop, revision=1, message="Tell me more", model="gemini", history=history)
                args = stream.call_args
                self.assertEqual(args.kwargs["token"], "synthetic-gateway")
                self.assertEqual(bool(args.args[2]), history)
                self.assertEqual(PLAN in str(args.args[2]), history)
                self.assertNotIn("example.invalid", str(args))
                self.assertNotIn("confidence", str(args))
                self.assertNotIn("interests", str(args))
            self.post("turn", 400, **laptop, revision=1, message="x", history=True, model="gemini", turns=[])
            self.assertEqual(stream.call_count, 2)
