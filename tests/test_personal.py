"""The same unprompted return, with an actual exchange instead of a fixture ID."""
from copy import deepcopy
import json
import unittest

from cognitive_agent import personal as p
from cognitive_agent.study import DAY

START = 1_700_000_000
PROJECT = "I’m printing wider feet for my robot."
RETURN = START + 3 * DAY


def start(message=PROJECT):
    return p.record(p.empty(), START, message, "Are both the same size?", False)


class PrivateMemoryTests(unittest.TestCase):
    def test_resume_after_days_preserves_actual_experience_and_makes_no_new_turn(self):
        original = start()
        saved = json.loads(json.dumps(original))
        on_phone = p.entity(saved, RETURN)
        self.assertEqual((on_phone.profile.name, on_phone.turn), ("Lumen", 1))
        self.assertEqual(on_phone.state["time"], 3 * DAY)
        self.assertEqual(on_phone.state["beliefs"], {})
        self.assertEqual(p.history(saved), [(PROJECT, "Are both the same size?")])
        baseline = p.inspect(saved, START)
        later = p.inspect(saved, RETURN)
        self.assertLess(later["view"]["interests"][0]["interest"], baseline["view"]["interests"][0]["interest"])
        self.assertTrue(later["entries"][0]["open"])
        self.assertTrue(p.can_check(saved, RETURN))
        wait = p.decide_return(saved, RETURN + 6, 6)
        self.assertEqual((wait["action"], wait["retry"], wait["question"]), ("wait", 8, ""))
        self.assertNotIn("candidate", wait)
        ask = p.decide_return(saved, RETURN + 14, 14)
        self.assertEqual((ask["action"], ask["topic"]), ("speak", "Robotics"))
        self.assertGreaterEqual(ask["score"], ask["threshold"])
        self.assertIn("wider feet for your robot", ask["question"])
        self.assertEqual(p.decide_return(saved, RETURN + 14, 14), ask)
        self.assertEqual(saved, original)

    def test_source_grounded_freeform_projects_and_past_goodbyes(self):
        for statement, fragment in (
                ("I'm printing some new feet for Lil-Bot. Hopefully it'll stop falling over.", "feet for Lil-Bot"),
                ("I'll rotate the tray tonight.", "rotate the tray"),
                ("I’m going to test my new sensor tomorrow.", "test your new sensor"),
                ("I plan to bake a rye loaf this weekend.", "bake a rye loaf"),
                ("I am recording a guitar solo.", "recording a guitar solo")):
            with self.subTest(statement=statement):
                saved = p.record(start(statement), START + 20, "Bye for now!", "Bye!", False)
                decision = p.decide_return(saved, RETURN, 14)
                self.assertIn(fragment, decision["question"])
                self.assertNotIn("tomorrow", decision["question"])

    def test_stream_and_replay_use_the_same_project_recognizer(self):
        text = "I plan to bake a rye loaf."
        current = p.entity(p.empty(), START)
        current.hear(text)
        current.delivered("Sounds good!", False)
        saved = p.record(p.empty(), START, text, "Sounds good!", False)
        self.assertEqual(current.view(), p.entity(saved, START).view())
        self.assertEqual(current.view()["interests"][0]["label"], "Making")

    def test_more_recent_project_in_the_same_domain_replaces_old_detail(self):
        saved = p.record(start(), START + 30, "I'll test the robot on carpet.", "Okay!", False)
        self.assertEqual([x["open"] for x in p.inspect(saved, RETURN)["entries"]], [False, True])
        self.assertIn("carpet", p.decide_return(saved, RETURN, 14)["question"])
        saved = p.record(saved, START + 60, "I've changed my mind.", "Okay!", False)
        self.assertFalse(p.can_check(saved, RETURN))

    def test_absence_is_separate_from_fresh_silence_and_interest_can_fade(self):
        saved = start()
        self.assertFalse(p.can_check(saved, START + 1799))
        self.assertTrue(p.can_check(saved, START + 1800))
        fourth = p.decide_return(saved, START + 4 * DAY, 60)
        self.assertEqual((fourth["action"], fourth["question"]), ("reflect", ""))
        self.assertNotIn("candidate", fourth)
        for elapsed in (7 * DAY + 1, 20_000 * DAY):
            self.assertFalse(p.can_check(saved, START + elapsed))
            self.assertEqual(p.entity(saved, START + elapsed).state["time"], elapsed)
            self.assertEqual(p.inspect(saved, START + elapsed)["entries"][0]["message"], PROJECT)
        # A fresh greeting cannot extend an expired project.
        later = p.record(saved, START + 8 * DAY, "Hello!", "Hi!", False)
        self.assertFalse(p.can_check(later, START + 9 * DAY))

    def test_ambiguous_private_and_model_only_projects_never_initiate(self):
        for message in ("I like robots.", "Will you try a different gear?", "Green tea sounds good.",
                        "I'm testing a private account.", "I'll test the password tomorrow.",
                        "I'm writing to person@example.com.", "I'll try that.",
                        "I might start making a camera.", "They said I'm building a yacht.",
                        "I'm printing feet for my robot. It worked!"):
            saved = p.record(p.empty(), START, message, PROJECT, False)
            self.assertFalse(p.can_check(saved, RETURN), message)
            self.assertEqual(p.decide_return(saved, RETURN, 60)["question"], "")

    def test_quiet_cancellation_and_resolution_outlast_restarts(self):
        for line in ("Don't bring that up again.", "It worked!", "I tested it.", "Never mind.",
                     "Please stay quiet.", "Let's drop it.", "Do not interrupt me."):
            saved = p.record(start(), START + 90, line, "Okay.", False)
            self.assertFalse(p.can_check(saved, RETURN), line)
            self.assertEqual(p.decide_return(saved, RETURN, 60)["action"], "hold")
        saved = p.record(start(), START + 80, "Just listen.", "Sure.", False)
        self.assertTrue(p.inspect(p.edit(saved, "2", None), RETURN)["quiet"])
        self.assertFalse(p.can_check(p.record(p.empty(), START, PROJECT, "Heard", True), RETURN))

    def test_delivered_prefix_and_reply_contribute_a_single_social_reaction(self):
        decision = p.decide_return(start(), RETURN, 14)
        asked = p.record(start(), RETURN, None, decision["question"], False, topic=decision["topic"])
        answered = p.record(asked, RETURN + 10, "Great question! It worked.", "Excellent.", False)
        self.assertAlmostEqual(p.inspect(answered, RETURN + 11)["confidence"], .6125)
        self.assertFalse(p.can_check(answered, RETURN + DAY))
        self.assertFalse(p.can_check(p.edit(asked, "2", None), RETURN + DAY))
        self.assertEqual(p.history(asked)[-1], (None, decision["question"]))
        cut = p.record(start(), RETURN, None, "You mentioned", True, topic=decision["topic"])
        self.assertEqual(p.history(cut)[-1], (None, "You mentioned"))
        self.assertLess(p.inspect(cut, RETURN)["confidence"], .55)
        absent = p.record(start(), RETURN, None, "", True, topic=decision["topic"])
        self.assertEqual(p.inspect(absent, RETURN)["confidence"], .55)
        self.assertFalse(p.can_check(absent, RETURN + DAY))

    def test_correction_and_deletion_clear_dependent_replies(self):
        saved = p.record(start(), START + 10, "Goodbye!", "Goodbye and good luck printing wider feet!", False)
        fixed = p.edit(saved, "1", "I’m printing smaller wheels for my robot.")
        self.assertNotIn("feet", json.dumps(fixed))
        self.assertIn("smaller wheels", p.decide_return(fixed, RETURN, 14)["question"])
        self.assertIn("wider feet", json.dumps(saved))
        forgotten = p.edit(saved, "1", None)
        self.assertFalse(p.can_check(forgotten, RETURN))
        self.assertNotIn("feet", json.dumps(forgotten))
        self.assertEqual(p.inspect(forgotten, RETURN)["view"]["interests"], [])
        with self.assertRaises(ValueError):
            p.edit(forgotten, "1", "Add a new plan")

    def test_bounded_validation_and_projection(self):
        saved = p.empty()
        for n in range(45):
            saved = p.record(saved, START + n, "A" * 1000, "B" * 1600, False)
        self.assertLessEqual(len(saved["entries"]), p.LIMIT)
        self.assertLessEqual(len(json.dumps(saved).encode()), p.MAX_BYTES)
        self.assertEqual(len(p.history(saved)), 6)
        for n in range(7):
            saved = p.record(saved, START + 46 + n, "🍎" * 1600, "🌱" * 1600, False)
        self.assertLessEqual(len(json.dumps(saved, ensure_ascii=False).encode()), p.MAX_BYTES)
        self.assertEqual(saved["entries"][-1]["id"], "52")
        self.assertEqual(p.validate(saved), saved)
        copy = deepcopy(saved)
        p.validate(copy)["entries"][0]["message"] = "changed"
        self.assertEqual(copy, saved)

    def test_only_bounded_typed_inputs(self):
        saved = start()
        for invalid in (None, {**saved, "version": True}, {**saved, "next": False},
                        {**saved, "quiet": 1}, {**saved, "entity": "Other"},
                        {**saved, "entries": saved["entries"] * 2}):
            with self.assertRaises(ValueError):
                p.validate(invalid)
        for changes in (dict(at=True), dict(id="2"), dict(closed=False, topic="Music"),
                        dict(message=""), dict(reply="word\x00"), dict(cut="False"),
                        dict(extra=True), dict(message="y" * 1601)):
            with self.assertRaises(ValueError):
                p.validate({**saved, "entries": [dict(saved["entries"][0], **changes)]})
        for quiet in (True, 0.5, -1, 61):
            with self.assertRaises(ValueError):
                p.decide_return(saved, RETURN, quiet)
        for now in (START-1, True):
            with self.assertRaises(ValueError):
                p.inspect(saved, now)
        with self.assertRaises(ValueError):
            p.record(saved, RETURN, None, "A model topic", False, topic="Invented")
