"""Reduce a synthetic Talk journal to one reaction label per answered initiative."""
from copy import deepcopy
import unittest

from cognitive_agent.initiative import PRESETS, decide, durable_feedback
from cognitive_agent.social import RESPONSES
from cognitive_agent.talk import restore


def exchange(at, message):
    return {"at": at, "done": at + 1, "message": message, "reply": "Understood.", "cut": False}


def attempt(at, reply="How did it balance?", cut=False):
    return {"at": at, "done": at + 1, "initiative": "Robotics", "traits": PRESETS["bold"],
            "quiet": 12, "reply": reply, "cut": cut}


class SocialOutcomesTest(unittest.TestCase):
    def setUp(self):
        self.opening = exchange(0, "A walking robot. SYNTHETIC-MARKER")

    def inspect(self, turns):
        entity, _ = restore(turns)
        entity.advance(60)
        return decide(entity, turns, PRESETS["bold"], 60)

    def test_direct_responses_share_classification_with_live_feedback(self):
        for text, label, adjustment in (
                ("Great question!", "encouraged", .06),
                ("Thanks, that's a good question!", "encouraged", .06),
                ("It uses two motors.", "engaged", .03),
                ("The robot fell over too soon.", "engaged", .03),
                ("Okay.", "neutral", 0.),
                ("I noticed a rhythm.", "neutral", 0.),
                ("That wasn't a great question.", "neutral", 0.),
                ("Not a bad question.", "neutral", 0.),
                ("That was too soon.", "discouraged", -.08),
                ("You interrupted me.", "discouraged", -.08),
                ("Great question, but please stop asking!", "quiet", -.08)):
            with self.subTest(text=text):
                turns = [self.opening, attempt(13), exchange(15, text)]
                self.assertEqual(durable_feedback(turns), [label])
                self.assertEqual(self.inspect(turns)["feedback"], adjustment)

    def test_scripted_reactions_and_live_dialogue_agree(self):
        for label, phrase in RESPONSES.items():
            with self.subTest(label=label):
                turns = [self.opening, attempt(13, cut=label == "interrupted"), exchange(15, phrase)]
                self.assertEqual(durable_feedback(turns), [label])

    def test_duplicates_and_replays_never_add_extra_feedback(self):
        turns = [self.opening, attempt(13), exchange(15, "Nice question!"),
                 exchange(17, "Nice question!"), exchange(62, "The robot takes a step."),
                 attempt(75), exchange(77, "That was too soon.")]
        original = deepcopy(turns)
        self.inspect(turns)
        first = durable_feedback(turns)
        self.assertEqual(first, ["encouraged", "discouraged"])
        first.clear()
        self.assertEqual(durable_feedback(turns), ["encouraged", "discouraged"])
        self.assertEqual(turns, original)

    def test_silence_ordinary_replies_and_cancelled_output_give_no_evidence(self):
        self.assertEqual(durable_feedback([]), [])
        self.assertEqual(durable_feedback([self.opening, exchange(3, "Great question!")]), [])
        self.assertEqual(durable_feedback([self.opening, attempt(13)]), [])
        self.assertEqual(durable_feedback([self.opening, attempt(13, "…"), exchange(15, "Nice question!")]), [])
        for reply in ("", "…"):
            turns = [self.opening, attempt(13, reply, True), exchange(15, "Good question!")]
            self.assertEqual(durable_feedback(turns), [])
            self.assertEqual(self.inspect(turns)["feedback"], -.07)

    def test_cut_after_words_counts_once_even_with_a_subsequent_reply(self):
        turns = [self.opening, attempt(13, "How did", True), exchange(15, "Great question!")]
        self.assertEqual(durable_feedback(turns), ["interrupted"])
        self.assertEqual(self.inspect(turns)["feedback"], -.07)

    def test_quiet_boundary_outlasts_the_first_response(self):
        turns = [self.opening, attempt(13), exchange(15, "Please do not interrupt me."),
                 exchange(20, "Great question!")]
        self.assertEqual(self.inspect(turns)["action"], "hold")
        turns.append(exchange(21, "You can ask questions again."))
        self.assertEqual(self.inspect(turns)["action"], "speak")
        self.assertEqual(durable_feedback(turns), ["quiet"])
