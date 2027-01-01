"""Behavioral contracts for the local, trusted entity host."""
import json
import unittest
from dataclasses import replace

from cognitive_agent.core import Profile
from cognitive_agent.entities import EntityRuntime
from cognitive_agent.initiative import PRESETS
from cognitive_agent.reactions import MESSAGE
from cognitive_agent.study import GOV


PEOPLE = {"mira", "rowan"}
BODIES = {"desk": GOV.allowed, "phone": GOV.allowed, "speaker": {"routine"}}


def exchange(handle, key, text):
    handle.hear(key, text)
    reply = handle.reply()
    handle.delivered(key + "-out", reply)
    return reply


class EntityRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.runtime = EntityRuntime()
        for profile in (Profile("a", "Atlas"), Profile("b", "Birch")):
            self.runtime.register(profile, people=PEOPLE, bodies=BODIES, governance=GOV)
        self.a = self.runtime.attach("a", "mira", "desk")
        self.b = self.runtime.attach("b", "mira", "desk")

    def test_matched_inputs_match_then_private_experience_diverges(self):
        for handle in self.a, self.b:
            for key, text in (("1", MESSAGE), ("2", "It worked!")):
                exchange(handle, key, text)
        a, b = self.a.view(), self.b.view()
        self.assertEqual(a, dict(b, name="Atlas", entity_id="a"))
        self.assertEqual(a["selected"], "explore-robot")
        exchange(self.a, "3", "Actually it fell over.")
        self.a.feedback("4", "encouraged")
        self.assertGreater(self.a.view()["interests"][0]["conflict"], 0)
        self.assertEqual(self.b.view(), b)
        other = self.runtime.attach("a", "rowan", "desk")
        self.assertFalse(other.view()["interests"])
        self.assertEqual(other.view()["confidence"], b["confidence"])
        self.assertIn("Atlas", exchange(other, "1", "What's your name?"))
        self.assertIn("Birch", exchange(self.b, "3", "What's your name?"))
        original = self.runtime.attach("a", "mira", "phone").view()
        self.assertGreater(original["confidence"], b["confidence"])
        self.assertGreater(original["interests"][0]["conflict"], 0)

    def test_handoff_preserves_pending_turn_and_charges_only_actual_delivery(self):
        self.a.hear("1", "My robot is named Marmalade.")
        before = self.a.view()
        context = self.a.context()
        self.assertFalse({"interests", "goals", "person_id", "signals"} & context.keys())
        self.assertNotIn("Marmalade", json.dumps(context))
        self.assertTrue(self.a.reply())
        self.assertEqual(before, self.a.view())
        phone = self.runtime.attach("a", "mira", "phone")
        self.assertEqual(phone.view(), dict(before, body_id="phone"))
        for call in (self.a.view, self.a.context, self.a.reply, self.a.detach,
                     lambda: self.a.delivered("2", "stale"), lambda: self.a.advance("3", 90)):
            with self.assertRaises(PermissionError):
                call()
        phone.delivered("2", "External faculty", cut=True)
        after = phone.view()
        self.assertAlmostEqual(after["signals"]["energy"], before["signals"]["energy"] - .001)
        self.assertGreater(after["signals"]["caution"], before["signals"]["caution"])
        self.assertEqual(after["interests"], before["interests"])
        self.assertNotRegex(json.dumps(self.runtime.snapshot()), "Marmalade|External faculty|phone")
        phone.detach()
        with self.assertRaises(PermissionError):
            phone.view()

    def test_handoff_requires_fresh_grants_and_cannot_elevate_capabilities(self):
        exchange(self.a, "1", MESSAGE)
        for args in [("unknown", "mira", "desk"), ("a", "stranger", "desk"), ("a", "mira", "car")]:
            with self.assertRaises(PermissionError):
                self.runtime.attach(*args)
        self.assertEqual(self.a.view()["selected"], "clarify")
        speaker = self.runtime.attach("a", "mira", "speaker")
        self.assertEqual(speaker.view()["selected"], "listen")
        self.assertEqual(speaker.capabilities, {"routine"})
        self.assertFalse(next(g for g in speaker.view()["goals"] if g["id"] == "clarify")["eligible"])
        self.runtime.revoke("a")
        with self.assertRaises(PermissionError):
            speaker.view()
        with self.assertRaises(PermissionError):
            self.runtime.attach("a", "mira", "desk")
        profile = self.runtime.profile("a")
        for block in (dict(stop=True), dict(safety_clear=False), dict(wellbeing_clear=False),
                      dict(privacy_clear=False), dict(allowed=frozenset({"prepare"}))):
            self.runtime.register(profile, people=PEOPLE, bodies=BODIES, governance=replace(GOV, **block))
            with self.assertRaises(PermissionError):
                self.runtime.attach("a", "mira", "desk")
        limited = replace(GOV, allowed=frozenset({"routine"}))
        self.runtime.register(profile, people=PEOPLE, bodies=BODIES, governance=limited)
        new = self.runtime.attach("a", "mira", "desk")
        self.assertEqual(new.capabilities, {"routine"})
        self.assertEqual(new.view()["interests"][0]["label"], "Robotics")

    def test_restart_preserves_commitment_and_receipts_without_regranting_access(self):
        exchange(self.a, "plan", "I'll be back in ten minutes.")
        for index in range(40):
            exchange(self.a, str(index), "Just checking in.")
        self.a.feedback("good", "encouraged")
        self.a.advance("elapsed", 300)
        data = json.loads(json.dumps(self.runtime.snapshot()))
        resumed = EntityRuntime.restore(data)
        with self.assertRaises(PermissionError):
            resumed.attach("a", "mira", "desk")
        with self.assertRaises(ValueError):
            resumed.register(Profile("a", "Impostor"), people=PEOPLE, bodies=BODIES, governance=GOV)
        resumed.register(resumed.profile("a"), people=PEOPLE, bodies=BODIES, governance=GOV)
        after = resumed.attach("a", "mira", "desk")
        self.assertFalse(after.hear("plan", "I'll be back in ten minutes."))
        self.assertFalse(after.feedback("good", "encouraged"))
        self.assertFalse(after.advance("elapsed", 300))
        self.assertEqual(after.view(), self.a.view())
        self.assertEqual(resumed.snapshot(), data)
        after.advance("due", 300)
        self.assertEqual(after.view()["selected"], "prepare")
        exchange(after, "back", "I'm back!")
        self.assertEqual(after.view()["follow_up"]["status"], "fulfilled")
        self.assertEqual(self.a.view()["follow_up"]["status"], "pending")

    def test_checkpoint_rejects_cross_entity_state_and_cannot_import_grants(self):
        data = self.runtime.snapshot()
        a, b = data["entities"]["a"], data["entities"]["b"]
        a["relationships"]["mira"] = b["relationships"]["mira"]
        with self.assertRaises(ValueError):
            EntityRuntime.restore(data)
        data = self.runtime.snapshot()
        data["entities"]["a"]["bodies"] = {"any": ["routine"]}
        with self.assertRaises(ValueError):
            EntityRuntime.restore(data)
        self.assertEqual(self.a.view()["name"], "Atlas")

    def test_reauthorization_invalidates_old_attachment_and_keeps_baseline(self):
        people = {"mira"}
        profile = Profile("c", "Cedar", curiosity=.2)
        self.runtime.register(profile, people=people, bodies=BODIES, governance=GOV, confidence=.3)
        people.add("rowan")
        with self.assertRaises(PermissionError):
            self.runtime.attach("c", "rowan", "desk")
        old = self.runtime.attach("c", "mira", "desk")
        old.feedback("1", "encouraged")
        self.runtime.register(profile, people=people, bodies=BODIES, governance=GOV)
        with self.assertRaises(PermissionError):
            old.feedback("2", "discouraged")
        new = self.runtime.attach("c", "rowan", "desk")
        self.assertEqual(new.view()["confidence"], .3)
        self.assertEqual(new.view()["signals"]["curiosity"], .2)
        with self.assertRaises(ValueError):
            self.runtime.register(profile, people=people, bodies=BODIES, governance=GOV, confidence=.8)

    def test_rejected_and_repeated_events_do_not_change_state(self):
        self.a.hear("1", MESSAGE)
        before = self.runtime.snapshot()
        for call in (lambda: self.a.hear("1", "Different"), lambda: self.a.advance("1", 1),
                     lambda: self.a.hear("2", MESSAGE), lambda: self.a.feedback("2", "raw text"),
                     lambda: self.a.advance("2", -1), lambda: self.a.delivered("2", "ok", 1)):
            with self.assertRaises(ValueError):
                call()
            self.assertEqual(self.runtime.snapshot(), before)
        self.assertTrue(self.a.delivered("2", "", cut=True))
        self.assertFalse(self.a.delivered("2", "", cut=True))
        with self.assertRaises(ValueError):
            self.a.delivered("3", "late words")

    def test_feedback_changes_initiative_without_changing_beliefs_or_authority(self):
        actions = {}
        for handle, outcome in [(self.a, "encouraged"), (self.b, "discouraged")]:
            reply = exchange(handle, "1", MESSAGE)
            turns = [dict(at=0, done=0, message=MESSAGE, reply=reply, cut=False)]
            handle.advance("pause", 12)
            before = handle.view()
            for index in range(10):
                handle.feedback(f"response-{index}", outcome)
            after = handle.view()
            self.assertEqual(dict(before, confidence=after["confidence"],
                                  relationship=after["relationship"]), after)
            actions[outcome] = handle.consider(turns, PRESETS["balanced"], 12)["action"]
            self.assertEqual(handle.view(), after)
        self.assertEqual(actions, {"encouraged": "speak", "discouraged": "reflect"})
        other = self.runtime.attach("a", "rowan", "desk")
        baseline = other.view()["confidence"]
        other.feedback("assessment", "neutral")
        self.assertEqual(other.view()["confidence"], baseline)
        other.feedback("next", "interrupted")
        self.assertLess(other.view()["confidence"], baseline)

    def test_name_requires_a_typed_proposal_and_confirmation_in_one_visit(self):
        self.a.hear("question", "Can I call you Pippin? My private project is Tangerine.")
        self.assertEqual(self.a.view()["naming"], {"scope": "canonical", "pending": None})
        before = self.runtime.snapshot()
        for value in ("", "Pip and I", " Agent", "A\nB", "Pip2", "a" * 33, "a--b", "<Pip>", None):
            with self.assertRaises(ValueError):
                self.a.propose_name("proposal", value)
        self.assertTrue(self.a.propose_name("proposal", "Pippin"))
        self.assertFalse(self.a.propose_name("proposal", "Pippin"))
        self.assertEqual(self.a.view()["naming"], {"scope": "canonical", "pending": "Pippin"})
        self.assertEqual(self.runtime.snapshot(), before)
        self.assertNotRegex(json.dumps([self.a.context(), self.a.reply(), before]), "Pippin|Tangerine")
        with self.assertRaises(ValueError):
            self.a.confirm_name("confirmed", "everyone")
        with self.assertRaises(PermissionError):
            self.a.confirm_name("confirmed", "entity")
        restored = EntityRuntime.restore(before)
        restored.register(restored.profile("a"), people=PEOPLE, bodies=BODIES, governance=GOV)
        phone = self.runtime.attach("a", "mira", "phone")
        for current in phone, restored.attach("a", "mira", "desk"):
            self.assertIsNone(current.view()["naming"]["pending"])
            with self.assertRaises(ValueError):
                current.confirm_name("confirmed")
        with self.assertRaises(PermissionError):
            self.a.confirm_name("confirmed")

    def test_private_name_is_used_for_speech_and_can_be_forgotten_without_retry_revival(self):
        self.a.propose_name("proposal", "Rémi")
        self.assertTrue(self.a.confirm_name("confirmed"))
        self.assertFalse(self.a.confirm_name("confirmed"))
        self.a.hear("question", "What's your name?")
        self.assertEqual(self.a.context()["name"], "Rémi")
        self.assertNotIn("naming", self.a.context())
        self.assertIn("Rémi", self.a.reply())
        self.assertNotIn("Atlas", self.a.reply())
        self.a.delivered("output", self.a.reply())
        self.assertEqual(self.runtime.profile("a"), Profile("a", "Atlas"))
        self.assertNotIn("Rémi", json.dumps(self.b.view(), ensure_ascii=False))
        other = self.runtime.attach("a", "rowan", "desk")
        self.assertEqual(other.view()["name"], "Atlas")
        self.assertNotIn("Rémi", exchange(other, "question", "What's your name?"))
        resumed = EntityRuntime.restore(json.loads(json.dumps(self.runtime.snapshot())))
        resumed.register(resumed.profile("a"), people=PEOPLE, bodies=BODIES, governance=GOV)
        same = resumed.attach("a", "mira", "phone")
        self.assertEqual(same.view()["naming"], {"scope": "relationship", "pending": None})
        self.assertIn("Rémi", exchange(same, "greeting", "Hello"))
        self.assertTrue(same.forget_name("remove"))
        self.assertFalse(same.forget_name("remove"))
        self.assertFalse(same.propose_name("proposal", "Rémi"))
        self.assertFalse(same.confirm_name("confirmed"))
        self.assertEqual(same.view()["name"], "Atlas")
        self.assertNotIn("Rémi", json.dumps(resumed.snapshot(), ensure_ascii=False))

    def test_shared_name_needs_fresh_authority_and_never_promotes_a_private_name(self):
        profile = self.runtime.profile("a")
        grant = dict(people=PEOPLE, bodies=BODIES, governance=GOV)
        with self.assertRaises(ValueError):
            self.runtime.register(profile, naming_people={"outsider"}, **grant)
        self.runtime.register(profile, naming_people={"mira"}, **grant)
        mira = self.runtime.attach("a", "mira", "desk")
        mira.propose_name("private", "Blue-Bell")
        mira.confirm_name("between-us")
        with self.assertRaises(ValueError):
            mira.confirm_name("share", "entity")
        mira.propose_name("offer", "Pip")
        mira.confirm_name("share", "entity")
        self.assertFalse(mira.confirm_name("share", "entity"))
        self.assertEqual(mira.view()["name"], "Blue-Bell")
        data = json.dumps(self.runtime.snapshot())
        self.assertNotIn("naming_people", data)
        resumed = EntityRuntime.restore(json.loads(data))
        resumed.register(profile, **grant)
        other = resumed.attach("a", "rowan", "speaker")
        self.assertEqual(other.view()["naming"], {"scope": "entity", "pending": None})
        self.assertIn("Pip", exchange(other, "ask", "Who are you?"))
        self.assertNotIn("Blue-Bell", json.dumps(other.view()))
        denied = resumed.attach("a", "mira", "phone")
        with self.assertRaises(PermissionError):
            denied.forget_name("clear", "entity")
        denied.forget_name("clear")
        self.assertEqual(denied.view()["name"], "Pip")
        resumed.register(profile, naming_people={"mira"}, **grant)
        owner = resumed.attach("a", "mira", "desk")
        owner.forget_name("clear-all", "entity")
        self.assertEqual(resumed.attach("a", "rowan", "phone").view()["name"], "Atlas")
