"""Synthetic passkey ceremonies. Optional dependency shared with the hosted build."""
from hashlib import sha256
from importlib.util import find_spec
import json
import unittest
from unittest.mock import Mock
from uuid import UUID

from cognitive_agent import hosted_auth as auth
from cognitive_agent.playground import Problem

HAS_AUTH = find_spec("webauthn") is not None
if HAS_AUTH:
    import cbor2
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from webauthn.helpers import bytes_to_base64url as encode

INVITATION = "ebi_" + "i"*43


class Cookies(unittest.TestCase):
    def test_session_uses_digest_and_signout_expires_cookie(self):
        rpc = Mock(return_value={"user": None})
        for invalid in ("", None, "ebk_"+"x"*43, "ebc_short"):
            self.assertEqual(auth.handle({"action":"session"}, rpc, invalid), ({"user":None}, None))
        rpc.assert_not_called()
        token = "ebc_"+"x"*43
        self.assertEqual(auth.handle({"action":"signout"}, rpc, token), ({"user":None}, ""))
        rpc.assert_called_once_with("auth_signout", {"who":sha256(token.encode()).hexdigest()})

    def test_invitation_creation_requires_a_session_and_database_authorization(self):
        rpc = Mock(side_effect=Problem(403, "forbidden"))
        with self.assertRaises(Problem):
            auth.handle({"action":"invite"}, rpc, "")
        rpc.assert_not_called()
        token = "ebc_" + "t"*43
        with self.assertRaises(Problem):
            auth.handle({"action":"invite"}, rpc, token)
        self.assertEqual(rpc.call_args.args[0], "auth_invite")
        self.assertNotIn(token, str(rpc.call_args))
        self.assertNotIn("ebi_", str(rpc.call_args))

    def test_browser_cannot_call_privileged_operations_or_supply_account(self):
        rpc = Mock()
        for body in [None, [], {}, {"action":"auth_register"}, {"action":"login_begin","id":"A"},
                     {"action":"session","admin":True}, {"action":"register_begin","name":"nova"}]:
            with self.assertRaises(Problem):
                auth.handle(body, rpc, "")
        rpc.assert_not_called()


class Authenticator:
    """Software fixture with a discoverable credential. No device or account access."""
    def __init__(self):
        self.private = ec.generate_private_key(ec.SECP256R1())
        self.identifier = b"synthetic credential"
        self.rp_hash = sha256(auth.RP.encode()).digest()

    def finish(self, start, *, cross_origin=False, verified=True, origin=auth.ORIGIN):
        public = start["options"]
        register = "user" in public
        client = json.dumps({"type": "webauthn.create" if register else "webauthn.get",
                             "challenge":public["challenge"], "origin":origin,
                             "crossOrigin":cross_origin}).encode()
        response = {"clientDataJSON":encode(client)}
        flags = 1 | (4 if verified else 0) | (64 if register else 0)
        data = self.rp_hash + bytes([flags]) + int(not register).to_bytes(4, "big")
        if register:
            self.user = public["user"]["id"]
            point = self.private.public_key().public_numbers()
            key = cbor2.dumps({1:2, 3:-7, -1:1, -2:point.x.to_bytes(32,"big"), -3:point.y.to_bytes(32,"big")})
            data += bytes(16) + len(self.identifier).to_bytes(2,"big") + self.identifier + key
            response["attestationObject"] = encode(cbor2.dumps(
                {"fmt":"none", "attStmt":{}, "authData":data}))
        else:
            signature = self.private.sign(data + sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
            response.update(signature=encode(signature), authenticatorData=encode(data), userHandle=self.user)
        identifier = encode(self.identifier)
        credential = dict(id=identifier, rawId=identifier, type="public-key", response=response)
        return dict(action="register_finish" if register else "login_finish",
                    credential=credential, flow=start["flow"])


@unittest.skipUnless(HAS_AUTH, "Install the hosted webauthn dependency")
class PasskeyTests(unittest.TestCase):
    def setUp(self):
        self.device = Authenticator()
        self.flows = {}
        self.account = None

    def store(self, op, args):
        if op == "auth_begin":
            self.flows[args["flow"]] = args
            return {}
        if op == "auth_take":
            saved = self.flows.pop(args["flow"], None)
            if not saved:
                raise Problem(401, "sign_in_failed")
            if "invitation" not in saved:
                for key in ("id","public_key","sign_count"):
                    saved[key] = self.account[key]
            return saved
        if op == "auth_register":
            self.account = args.copy()
        elif op == "auth_login":
            self.assertEqual(args["previous_count"], self.account["sign_count"])
            self.account["sign_count"] = args["sign_count"]
        else:
            self.fail("Unexpected SQL operation")
        return {"user": {"name":self.account["name"], "id":self.account["id"], "admin":False}}

    def begin(self, register=True):
        request = (dict(action="register_begin", name="vega", invite=INVITATION)
                   if register else dict(action="login_begin"))
        return auth.handle(request, self.store, "")[0]

    def test_sign_in_with_registered_passkey_and_single_use_flow(self):
        create = self.begin()
        selection = create["options"]["authenticatorSelection"]
        self.assertEqual(selection["residentKey"], "required")
        self.assertEqual(selection["userVerification"], "required")
        self.assertNotIn(INVITATION, str(self.flows))
        registration = self.device.finish(create)
        created, cookie = auth.handle(registration, self.store, "")
        self.assertEqual(created["user"]["name"], "vega")
        self.assertEqual(self.device.user, encode(UUID(created["user"]["id"]).bytes))
        self.assertNotIn(cookie, str(self.account))
        self.assertEqual(auth.session_digest(cookie), self.account["session"])
        with self.assertRaises(Problem):
            auth.handle(registration, self.store, "")
        login = self.begin(False)
        self.assertEqual(login["options"]["userVerification"], "required")
        self.assertFalse(login["options"]["allowCredentials"])
        assertion = self.device.finish(login)
        signed_in, replacement = auth.handle(assertion, self.store, cookie)
        self.assertEqual(created, signed_in)
        self.assertNotEqual(cookie, replacement)
        self.assertEqual(self.account["sign_count"], 1)
        with self.assertRaises(Problem):
            auth.handle(assertion, self.store, cookie)

    def test_verification_requires_origin_presence_and_user_verification(self):
        for args in ({"cross_origin":True}, {"verified":False}, {"origin":"https://other.invalid"}):
            finish = self.device.finish(self.begin(), **args)
            with self.assertRaises(Problem) as exc:
                auth.handle(finish, self.store, "")
            self.assertEqual(exc.exception.code, "sign_in_failed")
            self.assertFalse(self.flows)
            self.assertIsNone(self.account)

    def test_login_bound_to_user_and_challenge(self):
        auth.handle(self.device.finish(self.begin()), self.store, "")
        login = self.device.finish(self.begin(False))
        login["credential"]["response"]["userHandle"] = encode(bytes(16))
        with self.assertRaises(Problem):
            auth.handle(login, self.store, "")
        second = self.device.finish(self.begin(False))
        second["flow"] = self.begin(False)["flow"]
        with self.assertRaises(Problem):
            auth.handle(second, self.store, "")
        self.assertEqual(self.account["sign_count"], 0)
