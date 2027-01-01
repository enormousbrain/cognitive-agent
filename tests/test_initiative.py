"""Deterministic pause decisions with synthetic conversations and no providers."""
from copy import deepcopy
from itertools import product
import json
import unittest

from cognitive_agent.initiative import PRESETS, decide, validate_traits
from cognitive_agent.lumen import Lumen

ROBOT = "I built a little robot that’s learning to walk."


class InitiativeTest(unittest.TestCase):
    def setUp(self):
        self.entity, self.turns = Lumen(), []

    def hear(self, message, reply=None, cut=False):
        now = self.entity.view()["time"]
        self.entity.hear(message)
        reply = self.entity.reply() if reply is None else reply
        self.entity.delivered(reply, cut)
        self.turns.append(dict(at=now, done=now, message=message, reply=reply, cut=cut))

    def pause(self, seconds, preset="bold"):
        self.entity.advance(seconds)
        quiet = self.entity.view()["time"] - (self.turns[-1]["done"] if self.turns else 0)
        result = decide(self.entity, self.turns, PRESETS[preset], quiet)
        self.assertTrue(result["reason"])
        self.assertAlmostEqual(result["score"], sum(result["terms"].values()))
        self.assertEqual(result["action"] == "wait", result["retry"] is not None)
        self.assertEqual(result["action"] == "speak", bool(result["question"]))
        return result

    def attempt(self, cut=False):
        result = self.pause(12)
        self.assertEqual(result["action"], "speak")
        now = self.entity.view()["time"]
        reply = "" if cut else result["question"]
        self.entity.begin_initiative()
        self.entity.delivered(reply, cut)
        self.turns.append(dict(at=now, done=now, initiative=result["topic"], reply=reply,
                               cut=cut, traits=PRESETS["bold"], quiet=12))
        return result

    def test_strict_traits_and_elapsed_silence(self):
        traits = PRESETS["bold"]
        self.assertIsNot(validate_traits(traits), traits)
        for invalid in (None, [], {}, {"confidence": .2}, dict(traits, extra=0)):
            with self.assertRaises(ValueError):
                validate_traits(invalid)
        for value in (True, None, "1", -.01, 1.01, float("nan"), float("inf"), 10**500):
            with self.assertRaises(ValueError):
                validate_traits(dict(traits, caution=value))
        self.entity.advance(8)
        self.hear(ROBOT)
        self.entity.advance(4)
        for invalid in (-1, 1.5, False, 5):
            with self.assertRaises(ValueError):
                decide(self.entity, self.turns, traits, invalid)

    def test_same_pause_three_temperaments_no_state_changes(self):
        self.hear(ROBOT)
        self.assertEqual(self.pause(5)["retry"], 1)
        self.assertEqual(self.pause(1)["action"], "speak")
        self.entity.advance(6)
        before = deepcopy((self.entity.state, self.turns))
        bold, balanced, reserved = [self.pause(0, p) for p in ("bold", "balanced", "reserved")]
        self.assertEqual([r["action"] for r in (bold, balanced, reserved)], ["speak", "wait", "reflect"])
        self.assertGreater(bold["score"], balanced["score"])
        self.assertGreater(balanced["score"], reserved["score"])
        self.assertEqual(bold["topic"], "Robotics")
        self.assertEqual(bold["question"], reserved["candidate"])
        self.assertNotIn(bold["question"], self.turns[-1]["reply"])
        self.assertEqual(balanced["retry"], 2)
        self.assertEqual(balanced, self.pause(0, "balanced"))
        self.assertEqual(before, (self.entity.state, self.turns))
        self.assertEqual(self.pause(2, "balanced")["action"], "speak")
        # A manual clock advance doesn't qualify as observed silence.
        self.assertEqual(decide(self.entity, self.turns, PRESETS["bold"], 0)["retry"], 6)

    def test_controls_independently_affect_timing_and_score(self):
        self.hear(ROBOT)
        baseline = self.pause(30, "balanced")
        for key in PRESETS["balanced"]:
            traits = dict(PRESETS["balanced"], **{key: 0 if key == "caution" else 1})
            result = decide(self.entity, self.turns, traits, 30)
            self.assertGreater(result["score"], baseline["score"])
            self.assertLess(result["delay"], baseline["delay"])
        for extremes in product([0, 1], repeat=3):
            traits = dict(zip(PRESETS["balanced"], extremes))
            result = decide(self.entity, self.turns, traits, 30)
            self.assertTrue(0 <= result["score"] <= 1)
            self.assertGreaterEqual(result["delay"], 4)

    def test_evidence_changes_question_and_signed_terms(self):
        self.hear(ROBOT)
        original = self.pause(12)
        self.hear("Correction, it can't walk yet.")
        corrected = self.pause(12)
        self.assertEqual(self.entity.view()["interests"][0]["mass"], 0)
        self.hear("It took its first steps!")
        supported = self.pause(12)
        self.hear("Actually, it fell over.")
        conflict = self.pause(12)
        self.assertEqual(len({p["question"] for p in (original, corrected, supported, conflict)}), 4)
        self.assertIn("both times", conflict["question"])
        self.assertGreater(conflict["terms"]["conflict"], 0)
        self.assertLess(conflict["terms"]["felt caution"], 0)
        self.assertGreater(conflict["terms"]["goal"], original["terms"]["goal"])

    def test_asks_about_an_eligible_goal_without_quoting_the_study_or_turns(self):
        self.hear(ROBOT)
        self.hear("I found a surprising rhythm today. SECRET_INPUT", "SECRET_OUTPUT")
        result = self.pause(12)
        self.assertEqual(result["topic"], "Music")
        self.assertIn("rhythm", result["question"])
        self.assertNotIn("SECRET", json.dumps(result))
        for topic in self.entity.view()["interests"]:
            self.assertNotIn(topic["question"], json.dumps(result))
        self.assertNotIn(result["candidate"], json.dumps(self.entity.context()))
        self.assertEqual(self.pause(1801)["action"], "hold")

    def test_no_opening_on_empty_incomplete_cut_or_stopped_session(self):
        self.assertEqual(self.pause(12)["action"], "hold")
        self.hear("Hello!")
        self.assertEqual(self.pause(12)["action"], "hold")
        for reply in ("", "Just a moment"):
            self.hear(ROBOT, reply, True)
            self.assertEqual(self.pause(12)["action"], "hold")
        self.hear(ROBOT)
        self.entity.hear("One more thing")
        self.assertEqual(self.pause(12)["action"], "hold")
        self.entity.delivered("Okay", False)
        self.entity.state["stopped"] = True
        self.assertEqual(self.pause(12)["action"], "hold")

    def test_a_request_for_quiet_persists_until_explicit_invitation(self):
        for message in ("Please don’t interrupt me.", "Stop asking questions!", "Let me finish."):
            self.hear(message)
            self.hear(ROBOT)
            self.assertEqual(self.pause(70)["action"], "hold")
            self.hear("You can ask questions again.")
            self.assertEqual(self.pause(12)["action"], "speak")

    def test_one_attempt_then_cooldown_even_if_interrupted(self):
        self.hear(ROBOT)
        self.attempt(cut=True)
        self.assertEqual(self.pause(0)["action"], "hold")
        self.hear("It worked!")
        waiting = self.pause(15)
        self.assertEqual(waiting["retry"], 45)
        self.assertLess(waiting["feedback"], 0)
        self.assertEqual(self.pause(45)["action"], "speak")

    def test_feedback_is_attributed_only_to_response_after_initiative(self):
        self.hear("Great question! " + ROBOT)
        self.assertEqual(self.pause(0)["feedback"], 0)
        self.attempt()
        self.assertEqual(self.pause(60)["action"], "hold")
        baseline = self.entity, self.turns
        results = []
        for response in ("Good question!", "It does use a motor.", "Hello", "That was too soon."):
            self.entity, self.turns = deepcopy(baseline)
            self.hear(response)
            results.append(self.pause(12, "balanced"))
        positive, engaged, other, negative = results
        self.assertGreater(positive["feedback"], engaged["feedback"])
        self.assertGreater(engaged["feedback"], other["feedback"])
        self.assertEqual(other["feedback"], 0)
        self.assertLess(negative["feedback"], 0)
        self.assertLess(positive["delay"], negative["delay"])

    def test_feedback_saturates_without_changing_beliefs(self):
        self.hear(ROBOT)
        for subject in ("the moon", "a rhythm", "a garden"):
            self.attempt()
            self.entity.advance(60)
            self.hear(f"Good question! I also noticed {subject}.")
        self.assertEqual(self.pause(12)["feedback"], .10)
        self.assertTrue(all(item["mass"] == 0 for item in self.entity.view()["interests"]))

    def test_no_verbatim_repeat_or_endless_rephrasing(self):
        self.hear(ROBOT)
        first = self.attempt()["question"]
        self.entity.advance(60)
        self.hear("I made a second robot.")
        second = self.pause(12)["question"]
        self.assertTrue(second and second != first)
        self.hear("Another robot.", reply="One thought. " + second.upper())
        self.assertEqual(self.pause(12)["action"], "hold")

    def test_promised_absence_until_due_and_no_late_prompt(self):
        self.hear(ROBOT)
        self.hear("I'll be right back.")
        self.assertEqual(self.pause(12)["action"], "hold")
        self.hear("I'll be back in 10 minutes.")
        waiting = self.pause(12)
        self.assertEqual(waiting["retry"], 588)
        due = self.pause(588, "balanced")
        self.assertEqual(due["topic"], "Follow-up")
        self.assertEqual(due["action"], "speak")
        self.assertGreater(due["terms"]["anticipation"], waiting["terms"]["anticipation"])
        self.assertEqual(self.pause(121)["action"], "hold")
        self.hear("I'll show you in 10 minutes.")
        self.hear("Cancel the follow-up.")
        self.assertEqual(self.pause(600)["action"], "hold")

    def test_a_due_update_is_not_repeated_in_the_same_window(self):
        self.hear("I'll tell you in 10 seconds.")
        self.assertEqual(self.attempt()["topic"], "Follow-up")
        self.hear("Hi.")
        self.assertEqual(self.pause(60)["action"], "hold")
