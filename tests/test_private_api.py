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

from cognitive_agent import private_store, talk, voice_memory
from deploy.lumen import handler

CONFIG = {"VERCEL": "1", "VERCEL_ENV": "preview",
          "LUMEN_SUPABASE_URL": "https://" + "t" * 20 + ".supabase.co",
          "LUMEN_SUPABASE_PUBLISHABLE_KEY": "sb_publishable_" + "A" * 28}
PLAN = "I’m printing wider feet for my robot."
HOST = "preview.invalid"
DAY = 86400
VOICE = {
    "version": 1, "renderer": "Reference", "words": 9, "statement": False,
    "recipe": {"preset": "Velvet", "rate": 1.35, "ending": "level", "expression": "natural"},
    "heard": {"durationMs": 2150, "medianHz": 124.1, "range": 2, "finalChange": -1,
              "voiced": .629, "pauseMs": 0, "brightness": .1701},
}
COMET = dict(name="Comet", curiosity=.65, energy=.70,
             settings=dict(model="mock", voice="own", rate=1.35))
NOVA = dict(COMET, name="Nova")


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
                if payload.get("type") != "email" or payload.get("token") != "123456":
                    raise private_store.Fault(400, "code")
                account = payload["email"]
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

    def start(self, **receipt):
        laptop = self.login()
        self.assertEqual(self.post("attach", **laptop, allow=True)["entries"], [])
        frames = self.post("turn", **laptop, revision=0, message=PLAN, history=False, model="mock")
        self.assertIn("view", frames[0])
        self.assertTrue(frames[-1]["done"])
        reply = "".join(f.get("text", "") for f in frames)
        state = self.post("commit", **laptop, revision=0, message=PLAN, reply=reply, cut=False, **receipt)
        self.assertTrue(state["entries"][0]["open"])
        self.assertFalse(state["canCheck"])
        return laptop

    def return_after_days(self, **receipt):
        laptop = self.start(**receipt)
        self.post("leave", **laptop)
        self.host.now += 3 * DAY
        phone = self.login()
        state = self.post("attach", **phone, allow=True)
        self.assertTrue(state["canCheck"])
        self.assertEqual(state["entries"][0]["message"], PLAN)
        self.assertEqual(state["now"] - state["entries"][0]["at"], 3 * DAY)
        return phone

    def studio(self, action, device, state, status=200, **options):
        return self.post(action, status, **device, revision=state["revision"],
                         entity=state["studio"]["active"], **options)

    def test_auth_is_separate_from_access_to_the_preview(self):
        self.assertEqual(self.post("session"), {"enabled": True, "email": None})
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

    def test_sign_in_rejects_links_and_token_fragments_without_contacting_auth(self):
        email = "mira@example.invalid"
        self.post("verifyLink", 400, email=email, tokenHash="f" * 56)
        for code in ("https://example.invalid/auth/v1/verify?token=fixture",
                     "http://localhost:3000/#access_token=fixture", 123456, "12345", "1" * 13):
            self.post("verify", 400, email=email, code=code)
        self.assertFalse(self.host.requests)
        self.assertFalse(self.last_cookies)
        self.assertFalse(self.jar)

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
        phone = self.return_after_days(voice=VOICE)
        self.host.now += 14
        self.post("check", **phone, revision=1, quiet=14)
        self.host.now += DAY
        tablet = self.login()
        state = self.post("attach", **tablet, allow=True)
        self.assertFalse(state["canCheck"])
        self.assertEqual(state["entries"][-1]["reply"], "")
        self.assertEqual(state["confidence"], .55)
        self.assertEqual(state["voice"]["count"], 1)
        self.post("commit", 409, **phone, revision=2, message=None, reply="", cut=True)

    def test_voice_joins_legacy_journal_once_and_resumes_only_for_that_account(self):
        laptop = self.start()
        row = self.host.rows[laptop["account"]]
        self.assertEqual(set(row["data"]), {"version", "memory", "pending"})
        message = "Tell me about robots."
        frames = self.post("turn", **laptop, revision=1, message=message, model="mock", history=False)
        reply = "".join(frame.get("text", "") for frame in frames)
        receipt = dict(message=message, reply=reply, cut=False, voice=VOICE)
        with patch.object(voice_memory, "learn", wraps=voice_memory.learn) as learn:
            state = self.post("commit", **laptop, revision=1, **receipt)
            self.post("commit", 409, **laptop, revision=1, **receipt)
            learn.assert_called_once_with(None, VOICE, now=self.host.now, turn_id="2", view=frames[0]["view"])
        self.assertEqual(state["voice"]["count"], 1)
        self.assertEqual(state["revision"], 2)
        self.assertNotIn("voice", row["data"]["memory"])
        self.assertIn("voice", row["data"])
        self.post("leave", **laptop)
        other = self.login("other@example.invalid")
        self.assertEqual(self.post("attach", **other, allow=False)["voice"]["count"], 0)
        self.post("reset_voice", 401, **laptop, revision=2)
        self.host.now += 3 * DAY
        phone = self.login()
        self.assertEqual(self.post("attach", **phone, allow=False)["voice"], state["voice"])
        self.post("reset_voice", 409, **phone, revision=1)
        self.assertEqual(self.post("attach", **phone, allow=False)["voice"], state["voice"])
        receipt["voice"] = dict(VOICE, recipe=state["voice"]["recipe"])
        continued = self.post("commit", **phone, revision=2, **receipt)
        self.assertEqual(continued["voice"]["count"], 2)
        self.assertNotEqual(continued["voice"]["recipe"], state["voice"]["recipe"])
        self.post("leave", **phone)
        laptop = self.login()
        self.assertEqual(self.post("attach", **laptop, allow=False)["voice"], continued["voice"])
        reset = self.post("reset_voice", **laptop, revision=3)
        self.assertEqual(reset["voice"]["count"], 0)
        self.assertEqual(reset["entries"], continued["entries"])
        self.assertEqual(reset["revision"], 4)
        self.assertNotIn("voice", row["data"])

    def test_speech_preference_outlives_the_exchange_window(self):
        laptop = self.start(voice=VOICE)
        state = self.post("commit", **laptop, revision=1, message=PLAN, reply="Hello.", cut=False, voice=VOICE)
        self.assertEqual(state["voice"]["count"], 2)
        for revision in range(2, 35):
            latest = self.post("commit", **laptop, revision=revision, message="Hi", reply="Hi", cut=False)
        self.assertEqual(len(latest["entries"]), 32)
        self.assertEqual(latest["voice"], state["voice"])
        self.assertNotIn("2", [entry["id"] for entry in latest["entries"]])
        self.post("leave", **laptop)
        self.host.now += 3 * DAY
        phone = self.login()
        self.assertEqual(self.post("attach", **phone, allow=False)["voice"], state["voice"])
        self.assertEqual(self.post("forget", **phone, revision=35)["voice"]["count"], 0)

    def test_only_complete_ordinary_replies_can_add_voice_evidence(self):
        phone = self.return_after_days(voice=VOICE)
        self.host.now += 14
        check = self.post("check", **phone, revision=1, quiet=14)
        saved = check["state"]["voice"]
        self.assertEqual(saved["count"], 1)
        observation = dict(VOICE, recipe=saved["recipe"])
        with patch.object(voice_memory, "learn", wraps=voice_memory.learn) as learn:
            for revision, (message, reply, cut, extra) in enumerate((
                    (None, check["decision"]["question"], False, {"voice": observation}),
                    ("Hi", "Hello", True, {"voice": observation}),
                    ("Hi", "", True, {"voice": observation}),
                    ("Hi", "Text only", False, {})), start=2):
                state = self.post("commit", **phone, revision=revision, message=message,
                                  reply=reply, cut=cut, **extra)
                self.assertEqual(state["voice"], saved)
            learn.assert_not_called()

    def test_bad_observations_cannot_replace_the_profile_or_partially_commit(self):
        laptop = self.start(voice=VOICE)
        row = self.host.rows[laptop["account"]]
        saved = deepcopy(row["data"])
        for bad in ({"samples": [1, 2, 3]}, {"now": 0}, {"view": {}}, {"preferred": "Giant"}):
            self.post("commit", 400, **laptop, revision=1, message="Hi", reply="Hello!",
                      cut=False, voice={**VOICE, **bad})
        self.post("turn", 400, **laptop, revision=1, message="Hi", model="mock", history=False, voice=VOICE)
        self.assertEqual(row["data"], saved)
        self.assertEqual(row["revision"], 1)

    def test_concurrent_devices_account_switch_and_deletion(self):
        laptop = self.start(voice=VOICE)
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
        self.assertEqual(state["voice"]["count"], 0)
        state = self.post("commit", **phone, revision=2, message=PLAN,
                          reply="How does the robot stay upright on uneven ground?", cut=False, voice=VOICE)
        self.assertEqual(state["voice"]["count"], 1)
        state = self.post("forget", **phone, revision=3)
        self.assertEqual(state["entries"], [])
        self.assertEqual(state["voice"]["count"], 0)
        self.post("commit", 409, **phone, revision=1, message=PLAN, reply="Ok", cut=False)
        self.assertIsNone(self.host.rows[phone["account"]]["data"])

    def test_model_only_gets_authorized_text_from_this_account(self):
        laptop = self.start(voice=VOICE)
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
                self.assertNotIn("voice", str(args))
                self.assertNotIn("Velvet", str(args))
                self.assertNotIn("medianHz", str(args))
            self.post("turn", 400, **laptop, revision=1, message="x", history=True, model="gemini", turns=[])
            self.assertEqual(stream.call_count, 2)

    @patch.dict(os.environ, {"VERCEL_OIDC_TOKEN": "synthetic-gateway"})
    @patch.object(talk, "stream_reply", return_value=["Interesting."])
    def test_two_entities_swap_providers_and_voices_then_resume_on_a_phone(self, stream):
        laptop = self.start(voice=VOICE)
        initial = self.post("attach", **laptop, allow=False)
        bright = dict(model="gemini", voice="Moth", rate=1.45)
        deep = dict(model="openai", voice="Giant", rate=1.10)
        first = dict(COMET, settings=bright)
        second = dict(NOVA, settings=deep)
        comet = self.studio("create", laptop, initial, **first)
        self.assertFalse(comet["entries"])
        self.assertEqual(comet["voice"]["count"], 0)
        text = "Call me Mira. Remember that I built a marimba."
        frames = self.studio("turn", laptop, comet, model="gemini", history=False, message=text)
        self.assertEqual(frames[1]["text"], "Interesting.")
        self.assertEqual(stream.call_args.args[0].label, "gemini")
        self.assertEqual(stream.call_args.args[1]["name"], "Comet")
        comet = self.studio("commit", laptop, comet, message=text, reply=frames[1]["text"], cut=False,
                            voice=VOICE)
        self.assertEqual(comet["voice"]["count"], 0)  # preset cannot teach the learned voice
        nova = self.studio("create", laptop, comet, **second)
        self.assertNotIn("marimba", json.dumps(nova))
        nova = self.studio("commit", laptop, nova, message="Call me River. I’m growing basil.",
                           reply="How tall is it?", cut=False)
        nova = self.studio("configure", laptop, nova, settings=bright)
        comet_id, nova_id = comet["studio"]["active"], nova["studio"]["active"]
        self.assertNotEqual(comet_id, nova_id)
        selected = self.studio("select", laptop, nova, target=comet_id)
        saved = self.studio("configure", laptop, selected, settings=deep)
        self.assertEqual(saved["entries"], comet["entries"])
        self.post("leave", **laptop)
        self.host.now += 3 * DAY
        phone = self.login()
        restored = self.post("attach", **phone, allow=False)
        self.assertEqual(restored["studio"], saved["studio"])
        by_id = {item["id"]: item for item in restored["studio"]["entities"]}
        self.assertEqual(by_id[comet_id]["settings"], deep)
        self.assertEqual(by_id[nova_id]["settings"], bright)
        self.assertEqual(restored["entries"], comet["entries"])
        self.assertNotIn("basil", json.dumps(restored))
        self.assertNotIn("wider feet", json.dumps(restored))
        for share in (False, True):
            self.studio("turn", phone, restored, model="openai", history=share, message="How does it work?")
            faculty, cue, dialogue = stream.call_args.args[:3]
            self.assertEqual((faculty.label, cue["name"]), ("openai", "Comet"))
            self.assertEqual(dialogue, [(text, "Interesting.")] if share else [])
            self.assertNotIn("basil", str(stream.call_args))
            self.assertNotIn("wider feet", str(stream.call_args))
            self.assertNotIn("recognition", cue)
        stream.reset_mock()
        for target, person, detail in ((comet_id, "Mira", "marimba"), (nova_id, "River", "basil")):
            restored = self.studio("select", phone, restored, target=target)
            model = by_id[target]["settings"]["model"]
            identity = self.studio("turn", phone, restored, model=model, history=False,
                                   message="What's your name?")
            self.assertIn(by_id[target]["name"], identity[1]["text"])
            frames = self.studio("turn", phone, restored, model=model, history=False,
                                 message="Do you remember me?")
            self.assertIn(person, frames[1]["text"])
            self.assertIn(detail, frames[1]["text"])
        stream.assert_not_called()

    @patch.dict(os.environ, {"VERCEL_OIDC_TOKEN": "synthetic-gateway"})
    @patch.object(talk, "stream_reply")
    def test_only_matching_entity_lease_revision_and_configured_model_can_act(self, stream):
        laptop = self.start()
        initial = self.post("attach", **laptop, allow=False)
        settings = dict(COMET["settings"], model="gemini")
        state = self.studio("create", laptop, initial, **dict(COMET, settings=settings))
        queued = dict(message="Delayed", reply="Too late.", cut=False)
        old = initial["studio"]["active"]
        new = state["studio"]["active"]
        revision = state["revision"]
        self.studio("commit", laptop, initial, 409, **queued)
        # Pairing old receipts with the latest revision must still fail.
        for scope in ({}, {"entity": old}):
            for action, options in (("commit", queued), ("forget", {}),
                                    ("turn", dict(message="Hi", model="gemini", history=True))):
                self.post(action, 409, **laptop, **scope, revision=revision, **options)
        for invalid in ("openai", "unknown"):
            self.studio("turn", laptop, state, 400, model=invalid, history=False, message="Hi")
        for bad in (dict(model="unknown"), dict(endpoint="https://example.invalid"), dict(voice="unknown")):
            self.studio("configure", laptop, state, 400, settings={**settings, **bad})
        self.assertEqual(self.post("attach", **laptop, allow=False), state)
        stream.assert_not_called()
        self.host.now += 76
        phone = self.login()
        current = self.post("attach", **phone, allow=False)
        self.studio("commit", laptop, current, 409, **queued)
        other = self.login("other@example.invalid")
        self.studio("forget", phone, current, 401)
        isolated = self.post("attach", **other, allow=False)
        self.assertNotIn(new, json.dumps(isolated))
        self.studio("select", other, isolated, 409, target=new)
        self.post("commit", 409, **other, revision=isolated["revision"], entity=new, **queued)

    def test_disconnected_model_survives_voice_edit_but_cannot_receive_a_turn(self):
        laptop = self.start()
        initial = self.post("attach", **laptop, allow=False)
        old = dict(COMET["settings"], model="openai")
        with patch.dict(os.environ, {"VERCEL_OIDC_TOKEN": "synthetic-gateway"}):
            state = self.studio("create", laptop, initial, **dict(COMET, settings=old))
        updated = dict(old, voice="Giant")
        state = self.studio("configure", laptop, state, settings=updated)
        self.assertEqual(state["studio"]["entities"][-1]["settings"], updated)
        self.studio("turn", laptop, state, 400, model="openai", message="Hi", history=False)
        frames = self.studio("turn", laptop, state, model="mock", message="Hi", history=False)
        self.assertIn("Comet", frames[1]["text"])

    def test_unfinished_return_cannot_be_redirected_to_a_different_entity(self):
        laptop = self.start()
        lumen = self.post("attach", **laptop, allow=False)
        comet = self.studio("create", laptop, lumen, **COMET)
        self.studio("commit", laptop, comet, message="I’m growing basil in a jar.", reply="Nice!", cut=False)
        self.post("leave", **laptop)
        self.host.now += 3 * DAY
        phone = self.login()
        state = self.post("attach", **phone, allow=True)
        self.host.now += 15
        check = self.studio("check", phone, state, quiet=15)
        question = check["decision"]["question"]
        self.assertIn("basil", question)
        reserved = check["state"]
        self.studio("select", phone, reserved, 409, target=lumen["studio"]["active"])
        self.post("commit", 409, **phone, entity=lumen["studio"]["active"], revision=reserved["revision"],
                  message=None, reply=question, cut=False)
        saved = self.studio("commit", phone, reserved, message=None, reply=question, cut=False)
        self.assertEqual(saved["entries"][-1]["reply"], question)
        restored = self.studio("select", phone, saved, target=lumen["studio"]["active"])
        self.assertEqual(restored["entries"], lumen["entries"])

    def test_reset_edit_forget_and_remove_are_scoped_and_restore_legacy_shape(self):
        laptop = self.start(voice=VOICE)
        initial = self.post("attach", **laptop, allow=False)
        legacy = deepcopy(self.host.rows[laptop["account"]]["data"])
        comet = self.studio("create", laptop, initial, **COMET)
        comet = self.studio("commit", laptop, comet, message="Call me Mira.", reply="Hi!", cut=False,
                            voice=VOICE)
        nova = self.studio("create", laptop, comet, **NOVA)
        nova = self.studio("commit", laptop, nova, message="Call me Sky.", reply="Hi!", cut=False,
                           voice=VOICE)
        self.assertEqual(nova["voice"]["count"], 1)
        reset = self.studio("reset_voice", laptop, nova)
        self.assertEqual(reset["voice"]["count"], 0)
        self.assertEqual(reset["entries"], nova["entries"])
        fixed = self.studio("edit", laptop, reset, id="1", text="Call me Atlas.")
        self.assertEqual(fixed["studio"]["recognition"]["name"], "Atlas")
        cleared = self.studio("forget", laptop, fixed)
        self.assertFalse(cleared["entries"])
        self.assertIsNone(cleared["studio"]["recognition"]["name"])
        lumen = self.studio("remove", laptop, cleared)
        self.assertEqual(lumen["entries"], initial["entries"])
        self.studio("select", laptop, lumen, 409, target=nova["studio"]["active"])
        other = self.studio("select", laptop, lumen, target=comet["studio"]["active"])
        self.assertEqual(other["entries"], comet["entries"])
        self.assertEqual(other["voice"], comet["voice"])
        final = self.studio("remove", laptop, other)
        self.assertEqual(final["studio"], initial["studio"])
        self.assertEqual(self.host.rows[laptop["account"]]["data"], legacy)

    def test_retention_requires_permission_and_every_change_is_entity_scoped(self):
        laptop = self.start()
        lumen = self.post("attach", **laptop, allow=False)
        self.assertFalse(lumen["retention"]["enabled"])
        self.post("retain", 400, **laptop, revision=1, enabled=True)  # active entity required
        self.studio("retain", laptop, lumen, 400, enabled=1)
        self.studio("retain", laptop, lumen, 400, enabled=True, items=[])
        ready = self.studio("retain", laptop, lumen, enabled=True)
        self.assertTrue(ready["retention"]["enabled"])
        self.assertEqual(ready["retention"]["memories"], [])  # previous project never imported
        row = self.host.rows[laptop["account"]]
        self.assertEqual(row["data"]["version"], 3)
        self.studio("retain", laptop, lumen, 409, enabled=False)
        source = "Call me Sky. Remember that I play marimba."
        kept = self.studio("commit", laptop, ready, message=source, reply="Hello!", cut=False, voice=VOICE)
        self.assertEqual({item["kind"] for item in kept["retention"]["memories"]}, {"name", "note"})
        repeated = self.studio("retain", laptop, kept, enabled=True)
        self.assertEqual(repeated["retention"], kept["retention"])
        for invalid in ("1", "3", 2, False):
            self.studio("erase", laptop, repeated, 400, source=invalid)
        nova = self.studio("create", laptop, repeated, **NOVA)
        self.assertFalse(nova["retention"]["enabled"])
        self.assertNotIn("marimba", json.dumps(nova))
        self.studio("erase", laptop, nova, 400, source="2")
        switched = self.studio("remove", laptop, nova)
        self.assertEqual(switched["retention"], kept["retention"])
        corrected = self.studio("edit", laptop, switched, id="2", text="Call me Riley.")
        self.assertEqual(corrected["retention"]["memories"], [])
        self.assertEqual(corrected["studio"]["recognition"]["name"], "Riley")
        self.assertNotIn("marimba", json.dumps(row))
        self.assertEqual(corrected["voice"]["count"], 0)
        kept = self.studio("commit", laptop, corrected, message=source, reply="Hi!", cut=False)
        cleared = self.studio("forget", laptop, kept)
        self.assertEqual(cleared["retention"], ready["retention"])
        self.assertNotIn("marimba", json.dumps(row))
        original = self.studio("retain", laptop, cleared, enabled=False)
        self.assertFalse(original["retention"]["enabled"])
        self.assertEqual(row["data"]["version"], 1)

    def roll_journal(self, laptop, state):
        for n in range(40):
            state = self.studio("commit", laptop, state, message=f"Hello {n}.", reply="Hi!", cut=False)
        self.assertEqual(len(state["entries"]), 32)
        return state

    @patch.dict(os.environ, {"VERCEL_OIDC_TOKEN": "synthetic-gateway"})
    @patch.object(talk, "stream_reply", return_value=["Interesting."])
    def test_recall_after_rollover_device_and_model_swap_never_exports_private_replies(self, stream):
        laptop = self.login()
        initial = self.post("attach", **laptop, allow=False)
        settings = dict(COMET["settings"], model="gemini")
        state = self.studio("create", laptop, initial, **dict(COMET, settings=settings))
        state = self.studio("retain", laptop, state, enabled=True)
        text = "Call me River. Remember that I painted a violet sail."
        state = self.studio("commit", laptop, state, message=text, reply="Nice!", cut=False, voice=VOICE)
        state = self.roll_journal(laptop, state)
        self.assertNotIn("violet sail", json.dumps(state["entries"]))
        settings.update(model="openai", voice="Giant")
        state = self.studio("configure", laptop, state, settings=settings)
        self.post("leave", **laptop)
        self.host.now += 3 * DAY
        stranger = self.login("another@example.invalid")
        self.assertNotIn("violet sail", json.dumps(self.post("attach", **stranger, allow=True)))
        phone = self.login()
        resumed = self.post("attach", **phone, allow=False)
        self.assertEqual(resumed["studio"], state["studio"])
        prompt = "Do you remember me?"
        frames = self.studio("turn", phone, resumed, message=prompt, model="openai", history=True)
        stream.assert_not_called()
        reply = frames[1]["text"]
        self.assertIn("River", reply)
        self.assertIn("violet sail", reply)
        echo = self.studio("commit", phone, resumed, message=prompt, reply=reply, cut=False)
        self.studio("turn", phone, echo, message="Tell me more.", model="openai", history=True)
        stream.assert_called_once()
        self.assertTrue(stream.call_args.args[2])  # ordinary recent conversation shared
        self.assertNotIn("violet sail", str(stream.call_args))
        self.assertNotIn("River", str(stream.call_args))
        forgotten = self.studio("erase", phone, echo, source="1")
        self.assertEqual(forgotten["voice"]["count"], 0)
        self.assertFalse(forgotten["retention"]["memories"])
        self.assertNotIn("violet sail", json.dumps(self.host.rows[phone["account"]]))
        self.assertNotIn("River", json.dumps(forgotten))
        self.assertIsNone(forgotten["studio"]["recognition"]["experience"])
        self.studio("erase", phone, echo, 409, source="1")

    @patch.dict(os.environ, {"VERCEL_OIDC_TOKEN": "synthetic-gateway"})
    @patch.object(talk, "stream_reply", return_value=["Interesting."])
    def test_return_after_rollover_respects_lease_consent_and_closes_once(self, stream):
        laptop = self.login()
        state = self.post("attach", **laptop, allow=False)
        state = self.studio("retain", laptop, state, enabled=True)
        state = self.studio("commit", laptop, state, message=PLAN, reply="Okay!", cut=False)
        self.assertTrue(state["retention"]["memories"][0]["open"])
        state = self.roll_journal(laptop, state)
        settings = dict(COMET["settings"], model="gemini")
        self.studio("configure", laptop, state, settings=settings)
        self.post("leave", **laptop)
        self.host.now += 3 * DAY
        phone = self.login()
        silent = self.post("attach", **phone, allow=False)
        self.assertFalse(silent["canCheck"])
        self.studio("check", phone, silent, 400, quiet=15)
        ready = self.post("attach", **phone, allow=True)
        self.assertTrue(ready["canCheck"])
        self.assertNotIn("wider feet", json.dumps(ready["entries"]))
        early = self.studio("check", phone, ready, quiet=45)
        self.assertEqual(early["decision"]["action"], "wait")
        self.host.now += 20
        choice = self.studio("check", phone, ready, quiet=20)
        self.assertEqual(choice["decision"]["action"], "speak")
        self.assertNotIn("candidate", choice["decision"])
        question = choice["decision"]["question"]
        self.assertIn("wider feet", question)
        reserved = choice["state"]
        self.assertFalse(reserved["retention"]["memories"][0]["open"])
        self.studio("erase", phone, reserved, 409, source="1")
        receipt = self.studio("commit", phone, reserved, message=None, reply=question, cut=False)
        self.studio("turn", phone, receipt, message="Tell me more.", model="gemini", history=True)
        self.assertNotIn("wider feet", str(stream.call_args))
        self.studio("commit", phone, receipt, message="Hello again.", reply="Hi.", cut=False)
        self.host.now += DAY
        again = self.post("attach", **phone, allow=True)
        self.assertFalse(again["canCheck"])
        off = self.studio("retain", phone, again, enabled=False)
        self.assertNotIn("wider feet", json.dumps(off))
        self.assertIn("Hello again.", json.dumps(off))
        self.assertEqual(self.host.rows[laptop["account"]]["data"]["version"], 2)

    @patch.dict(os.environ, {"VERCEL_OIDC_TOKEN": "synthetic-gateway"})
    @patch.object(talk, "stream_reply", return_value=["Interesting."])
    def test_withdrawal_blocks_active_and_retained_recall_even_if_reply_interrupted(self, stream):
        laptop = self.login()
        initial = self.post("attach", **laptop, allow=False)
        settings = dict(COMET["settings"], model="gemini")
        state = self.studio("configure", laptop, initial, settings=settings)
        state = self.studio("retain", laptop, state, enabled=True)
        state = self.studio("commit", laptop, state, message=PLAN, reply="Okay.", cut=False)
        state = self.studio("commit", laptop, state, message="Don't bring up that project.", reply="", cut=True)
        self.assertTrue(state["retention"]["memories"][0]["muted"])
        self.assertIsNone(state["studio"]["recognition"]["experience"])
        self.studio("turn", laptop, state, message="What's new?", model="gemini", history=True)
        self.assertNotIn("wider feet", str(stream.call_args))
        self.studio("commit", laptop, state, message="Good night.", reply="Bye!", cut=False)
        self.host.now += DAY
        resumed = self.post("attach", **laptop, allow=True)
        self.assertFalse(resumed["canCheck"])
        erased = self.studio("erase", laptop, resumed, source="1")
        self.assertNotIn("wider feet", json.dumps(erased))
        self.assertIn("Good night.", json.dumps(erased))
