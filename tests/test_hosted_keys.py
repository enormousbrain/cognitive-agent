"""Synthetic gateway checks. Credential minting and disclosure boundaries only."""
from hashlib import sha256
import json
import unittest
from unittest.mock import Mock, patch

from cognitive_agent import hosted_keys as keys
from cognitive_agent.playground import Problem


ID = "a" * 32
GRANT = "b" * 32
ACTOR = "12345678-1234-4321-9876-123456789abc"
WHO = "c" * 64
ROOT = "ebk_" + "A" * 43
SESSION = "ebs_" + "B" * 43
ISSUE = dict(action="issue", id=ID, revision=1, label="Test device", scope="talk")
PROFILE = dict(id=ID, name="Alto", input="text", model="mock", voice="Text",
               revision=1, capabilities=["read", "talk", "session"])


def digest(value):
    return sha256(value.encode("ascii")).hexdigest()


class HostedKeys(unittest.TestCase):
    def setUp(self):
        self.rpc = Mock(return_value={"ok": True})

    def manage(self, **changes):
        return keys.manage({**ISSUE, **changes}, self.rpc, WHO, ACTOR)

    def test_operator_identity_and_one_time_issue(self):
        response = self.manage(label="  Device One  ")
        self.assertEqual(set(response), {"key_id", "token"})
        self.assertRegex(response["key_id"], r"^[a-f0-9]{32}$")
        self.assertTrue(response["token"].startswith("ebk_") and keys.TOKEN.fullmatch(response["token"]))
        self.rpc.assert_called_once_with("key_issue", dict(
            account=ACTOR, who=WHO, id=ID, revision=1, label="Device One", scope="talk",
            digest=digest(response["token"]), key_id=response["key_id"]))
        self.assertFalse(response["token"] in str(self.rpc.call_args))
        with patch.object(keys, "secrets") as source:
            self.rpc.side_effect = Problem(409, "refresh_required")
            source.token_urlsafe.return_value = "A" * 43
            with self.assertRaises(Problem) as failure:
                self.manage()
            self.assertEqual(failure.exception.status, 409)
            self.assertNotIn(ROOT, str(failure.exception))

    def test_rotate_changes_only_the_credential_and_preserves_grant(self):
        controls = dict(id=ID, key_id=GRANT, revision=2)
        changed = keys.manage(dict(action="rotate", **controls), self.rpc, WHO, ACTOR)
        self.assertEqual(changed["key_id"], GRANT)
        self.rpc.assert_called_once_with("key_rotate", dict(
            **controls, who=WHO, account=ACTOR, digest=digest(changed["token"])))
        for action in ("revoke", "forget"):
            self.rpc.reset_mock()
            self.rpc.return_value = {"ok": True, "token": ROOT}
            result = keys.manage(dict(action=action, **controls), self.rpc, WHO, ACTOR)
            self.assertEqual(result, {"ok": True})
            self.rpc.assert_called_once_with("key_" + action, dict(**controls, who=WHO, account=ACTOR))

    def test_rejects_overrides_before_minting(self):
        for changes in (dict(scope="admin"), dict(label="  "), dict(label="a" * 41),
                        dict(revision=True), dict(revision=0), dict(id="wrong"), dict(key_id=GRANT),
                        dict(action="rotate"), dict(who=WHO), dict(account=ACTOR), dict(token=ROOT),
                        dict(action="unexpected"), dict(action=["issue"])):
            with self.assertRaises(Problem):
                self.manage(**changes)
        for session, owner in ((ROOT, ACTOR), ("", ACTOR), (WHO, None)):
            with self.assertRaises(Problem):
                keys.manage(ISSUE, self.rpc, session, owner)
        self.rpc.assert_not_called()

    def test_subject_is_optional_but_raw_identity_and_tokens_never_cross_gateway(self):
        self.rpc.return_value = dict(expires_at=2_000_000_300, digest=WHO, token=ROOT)
        subject = "user_931-synthetic"
        for payload in ({}, {"subject": subject}):
            answer = keys.session(self.rpc, ID, ROOT, payload)
            self.assertEqual(set(answer), {"token", "expires_at"})
            self.assertEqual(answer["expires_at"], 2_000_000_300)
            self.assertTrue(answer["token"].startswith("ebs_") and keys.TOKEN.fullmatch(answer["token"]))
            args = dict(id=ID, session=digest(answer["token"]), token=digest(ROOT))
            if payload:
                args["subject"] = digest(subject)
            self.rpc.assert_called_with("key_session", args)
            for raw in (ROOT, answer["token"], subject):
                self.assertFalse(raw in str(self.rpc.call_args))

    def test_sessions_cannot_mint_and_unknown_subjects_cannot_select_the_default(self):
        for invalid in (None, 5, [], {}, "", " ", "a" * 65, "a@b.example", "é", "x\n", "../a", ROOT, SESSION):
            with self.assertRaises(Problem):
                keys.session(self.rpc, ID, ROOT, {"subject": invalid})
        for payload in (None, [], {"scope": "talk"}, {"subject": "valid", "id": ID}):
            with self.assertRaises(Problem):
                keys.session(self.rpc, ID, ROOT, payload)
        with self.assertRaises(Problem) as failure:
            keys.session(self.rpc, ID, SESSION, {})
        self.assertEqual(failure.exception.status, 403)
        self.rpc.assert_not_called()

    def test_description_requires_the_supplied_entity_or_mcp_bound_bearer(self):
        self.rpc.return_value = {**PROFILE, "memory": "hidden", "subject": "hidden", "token": SESSION}
        for entity, token in ((None, ROOT), (ID, SESSION)):
            reply = keys.describe(self.rpc, entity, token)
            self.assertEqual(reply, PROFILE)
            expected = {"token": digest(token)}
            if entity:
                expected["id"] = ID
            self.rpc.assert_called_with("key_describe", expected)
            self.assertFalse(token in json.dumps(reply))
        for changes in (dict(id=GRANT), dict(model=SESSION), dict(name={"private": ROOT}),
                        dict(capabilities=["read", "admin"]), dict(revision=True)):
            self.rpc.return_value = {**PROFILE, **changes}
            with self.assertRaises(Problem):
                keys.describe(self.rpc, ID, ROOT)

    def test_malformed_credentials_cannot_reach_gateway(self):
        for token in (None, [], SESSION + "x", ROOT + "\n", "ebc_" + "x" * 43):
            with self.assertRaises(Problem):
                keys.describe(self.rpc, None, token)
        self.rpc.assert_not_called()

    def test_storage_failure_never_returns_new_credentials(self):
        for reply in (None, {}, {"ok": 1}, {"expires_at": True}):
            self.rpc.return_value = reply
            with self.assertRaises(Problem):
                self.manage()
            with self.assertRaises(Problem):
                keys.session(self.rpc, ID, ROOT, {})
