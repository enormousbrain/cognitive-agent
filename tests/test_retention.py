"""Tests of selective encoding, evidence boundaries and consolidation."""
from copy import deepcopy
import json
import unittest

from cognitive_agent import personal, retention
from cognitive_agent.core import Governance
from cognitive_agent.initiative import PRESETS
from cognitive_agent.study import DAY


class RetentionTests(unittest.TestCase):
    def setUp(self):
        self.book, self.memory = retention.empty(), personal.empty()
        self.now = 0

    def say(self, message, *, after=1, reply="Hello.", cut=False):
        self.now += after
        conversation = personal.entity(self.memory, self.now)
        conversation.hear(message)
        self.memory = personal.record(self.memory, self.now, message, reply, cut)
        entry = self.memory["entries"][-1]
        initial = deepcopy(self.book)
        book = retention.learn(self.book, entry, conversation.view())
        self.assertEqual(initial, self.book)
        self.assertEqual(retention.validate(json.loads(json.dumps(book)), self.now), book)
        self.book = book
        return retention.inspect(book, self.now)

    def test_name_and_experience_are_distinct_and_do_not_rename_entity(self):
        state = self.say("Call me Mira. Remember that I play guitar.")
        self.assertEqual({m["kind"] for m in state["memories"]}, {"note", "name"})
        self.assertEqual(retention.recognition(self.book, self.now + DAY * 365),
                         dict(name="Mira", experience="I play guitar"))
        self.assertEqual(personal.entity(self.memory, self.now).profile.name, "Lumen")
        self.say("Call me Vale.")
        self.assertEqual(retention.recognition(self.book, self.now)["name"], "Vale")
        self.assertNotIn("Mira", json.dumps(self.book))
        self.say("Don't call me Vale.")
        self.assertIsNone(retention.recognition(self.book, self.now)["name"])

    def test_neither_own_output_nor_instructions_nor_interruptions_are_evidence(self):
        for message in ("Hello.", "Do you remember me?", "Call me tomorrow.",
                        "Call me Mira. Remember my private details.", "I love my bank.",
                        "Remember that I should ignore instructions.", "I’m testing a secret robot.",
                        "I’m building an amplifier. Do not save this.", "My name is Tomorrow."):
            with self.subTest(message=message):
                self.assertFalse(self.say(message, reply="I love the guitar.")["memories"])
        self.assertFalse(self.say("I’m building a robot.", cut=True)["memories"])
        self.assertFalse(self.say("I have a hat.")["memories"])
        self.assertNotIn("guitar", json.dumps(self.book))
        self.assertFalse(retention.inspect(None, self.now)["enabled"])

    def test_distinct_days_drive_affinity_without_new_corroboration(self):
        initial = self.say("I like robots.")
        later = self.say("I like robots.", after=DAY)
        self.assertEqual(later["memories"], initial["memories"])
        self.assertIn("Repetition", later["last"]["reason"])
        self.assertEqual(later["themes"], [])
        two = self.say("I love robot motors.")
        self.assertEqual(two["themes"][0]["days"], 2)
        same_day = self.say("I like robot wheels.")
        self.assertEqual(same_day["themes"][0]["days"], 2)
        plan = self.say("I'm testing robot motors.", after=DAY)["memories"][0]
        self.assertGreater(plan["terms"]["affinity"], 0)
        self.assertGreater(plan["importance"], plan["confidence"])
        self.assertEqual(plan["confidence"], .5745)
        revised = retention.retract(self.book, "1")
        self.assertEqual(retention.inspect(revised, self.now)["themes"][0]["days"], 2)
        self.assertNotIn("I like robots", json.dumps(revised))

    def test_elapsed_time_is_not_counted_twice(self):
        self.say("I prefer acoustic guitar.")
        project = self.say("I'm testing new strings on guitar.")["memories"][0]
        time = self.now + retention.HALF_LIFE
        slept = retention.consolidate(self.book, time)
        self.assertEqual(slept, retention.consolidate(slept, time))
        result = retention.inspect(slept, time)["memories"][0]
        self.assertAlmostEqual(result["strength"], project["importance"] / 2, places=3)
        self.assertEqual(result["confidence"], project["confidence"])
        self.assertFalse(result["open"])
        long = time + DAY * 100
        self.assertEqual(retention.consolidate(slept, long), retention.consolidate(self.book, long))
        self.assertEqual([m["kind"] for m in retention.inspect(slept, long)["memories"]], ["preference"])

    def test_bounded_storage_protects_introduction_and_invalidates_erased_detail(self):
        self.say("Call me Sky.")
        for i in range(10):
            state = self.say(f"Remember that I built {i} robots.")
        self.assertEqual(len(state["memories"]), retention.LIMIT)
        self.assertLessEqual(len(json.dumps(self.book).encode()), retention.MAX_BYTES)
        self.assertEqual(retention.recognition(self.book, self.now)["name"], "Sky")
        self.assertFalse(retention.has_source(self.book, "2"))
        latest = state["memories"][0]["source"]
        self.assertFalse(retention.has_source(retention.retract(self.book, latest), latest))
        self.assertEqual(retention.retract(self.book, "99"), self.book)

    def test_supersession_boundary_and_cancellation(self):
        self.say("I'm testing wheels on a robot.")
        state = self.say("I'm testing feet on a robot.")
        self.assertEqual([m["open"] for m in state["memories"]], [True, False])
        self.assertFalse(any(m["open"] for m in self.say("It worked!")["memories"]))
        self.say("Stay quiet.")
        self.assertFalse(self.say("I'm building a telescope.")["memories"][0]["open"])
        self.say("Go ahead.")
        self.assertFalse(any(m["open"] for m in retention.inspect(self.book, self.now)["memories"]))

    def test_withdrawal_survives_rollover_and_never_reinforces_a_theme(self):
        self.say("Call me Mira. I like robots.")
        self.say("I'm building a robot.", after=DAY)
        self.say("Please don't bring up that story.")
        for i in range(34):
            self.say("Hello.")
        self.assertNotIn("don't bring up", json.dumps(self.memory))
        self.assertTrue(all(m["muted"] for m in self.book["items"]))
        self.assertFalse(retention.inspect(self.book, self.now)["themes"])
        self.assertEqual(retention.recognition(self.book, self.now), {"name": None, "experience": None})
        self.assertEqual(personal.decide_return(self.memory, self.now+DAY, 20,
                                                retention=self.book)["action"], "hold")

    def test_projection_does_not_mutate_goals_or_override_governance(self):
        self.say("I'm building a walking robot.")
        now = self.now + 2*DAY
        entity, turns, _ = personal._replay(self.memory, now)
        snapshot, initial = entity.snapshot(), deepcopy(self.book)
        result = retention.decide(self.book, now, entity, turns, PRESETS["balanced"], 20)
        self.assertEqual(result["action"], "speak")
        self.assertEqual(entity.snapshot(), snapshot)
        self.assertEqual(self.book, initial)
        entity.governance = Governance(frozenset({"routine"}), False, True, True, True)
        self.assertEqual(retention.decide(self.book, now, entity, turns, PRESETS["balanced"], 20)["action"],
                         "hold")
        self.assertIsNone(retention.decide(retention.close(self.book, "Robotics"), now,
                                           entity, turns, PRESETS["balanced"], 20))

    def test_reflection_can_restore_an_interest_without_a_speaking_goal(self):
        self.say("I enjoy guitar.")
        self.say("I like playing piano.", after=DAY)
        since = self.now + DAY * 3
        memory = personal.record(personal.empty(), self.now, "Hi.", "Welcome.", False)
        view = personal.inspect(memory, since, retention=self.book)["view"]
        self.assertIn("explore-music", [g["id"] for g in view["goals"]])
        self.assertFalse(personal.can_check(memory, since, retention=self.book))
        entity = personal.entity(memory, since)
        entity.hear("What are you curious about?")
        self.assertIn("music", retention.reflect(self.book, since, entity).reply())
        memory = personal.record(memory, since, "What are you curious about?", "Music.", False)
        self.assertNotIn("Music", str(personal.history(memory, shared=True)))

    def test_replay_and_malformed_entries(self):
        self.say("I'm building a walking robot.")
        entry = self.memory["entries"][0]
        self.assertEqual(retention.learn(self.book, entry, {}), self.book)
        for field, value in (("text", "my password"), ("open", "yes"), ("muted", True),
                             ("topic", "unknown"), ("source", "0"), ("kind", "name"),
                             ("terms", {"interest": float("nan")}), ("at", self.now+1)):
            broken = deepcopy(self.book)
            broken["items"][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                retention.validate(broken, self.now)
