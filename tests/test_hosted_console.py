"""Synthetic server-bound turns, with no network or account data."""
import unittest
from unittest.mock import Mock, patch

from cognitive_agent import hosted_console as console
from cognitive_agent.playground import Problem

ENTITY = "a"*32
PROFILE = dict(version=1, name="Vega", energy=.7, curiosity=.6, daily_limit=10, fallback="stop",
               model="mock", explore="mock", history=False, voice="Text", rate=1.35, input="text")


class Tenant(unittest.TestCase):
    def test_browser_cannot_supply_memory_or_choose_an_owner(self):
        db = Mock()
        for raw in ({"action":"create","config":PROFILE,"owner":"else"},
                    {"action":"save","config":PROFILE,"id":ENTITY,"revision":False},
                    {"action":"get","id":ENTITY,"memory":[]},
                    {"action":"turn","id":ENTITY,"revision":1,"message":"Hi","request_id":"a","now":100}):
            with self.assertRaises(ValueError):
                console.manage(raw, db, "digest", "actor", {})
        db.assert_not_called()
        console.manage({"action":"create","config":PROFILE}, db, "digest", "actor", {})
        db.assert_called_once_with("console_create",dict(config=PROFILE,who="digest",account="actor"))

    def test_cookie_changes_gate_model_selection(self):
        db = Mock(return_value={"user":{"id":"else"}})
        with self.assertRaises(Problem):
            console.manage({"action":"models"}, db, "digest", "actor", {})
        db.return_value = {"user":{"id":"actor"}}
        self.assertTrue(console.manage({"action":"models"}, db, "digest", "actor", {})["cloud"])

    def test_reservation_does_not_receive_raw_text_or_credentials(self):
        calls = []

        def db(op,args):
            calls.append((op,args))
            if op == "turn_reserve":
                return {"config":PROFILE,"memory":None,"lease":"example","now":50}
            if op == "turn_cancel": return {}
            return {"receipt":dict(args["receipt"], revision=1)}

        reply = console.api_turn(db, ENTITY, "fake credential",
                                 {"message":"What is your name?","request_id":"id1"}, {})
        self.assertIn("Vega", reply["reply"])
        self.assertNotIn("What is your name?", str(calls[0]))
        self.assertNotIn("fake credential", str(calls))
        self.assertNotIn("memory", reply)
        self.assertEqual([op for op,_ in calls],["turn_reserve","turn_commit"])
        with patch.object(console.playground, "run", side_effect=Problem(502, "unavailable")):
            with self.assertRaises(Problem):
                console.api_turn(db, ENTITY, "fake", {"message":"Hello","request_id":"id2"}, {})
        self.assertEqual(calls[-1][0],"turn_cancel")

    def test_replay_skips_drafting_and_credentials_are_rejected(self):
        db = Mock(return_value={"replay":{"reply":"Prior answer","revision":23,
                                         "delivery":"warm","voice":"Text"}})
        with patch.object(console.playground, "run") as model:
            result = console.api_turn(db, ENTITY, "fake", {"message":"Hi","request_id":"id3"}, {})
            self.assertEqual(result["revision"],23)
            for prefix in "csik":
                with self.assertRaises(ValueError):
                    console.api_turn(db, ENTITY, "fake", {"message":"eb"+prefix+"_"+"x"*43,"request_id":"id"}, {})
            self.assertEqual(db.call_count,1)
            model.assert_not_called()
