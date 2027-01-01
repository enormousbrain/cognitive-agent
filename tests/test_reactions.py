"""Matched initiative experiments use only the local Lumen kernel."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from cognitive_agent.initiative import COOLDOWN, PRESETS, decide
from cognitive_agent.reactions import compare_reactions


class ReactionTest(unittest.TestCase):
    def test_four_outcomes_for_the_same_twelve_second_pause(self):
        trial = compare_reactions(PRESETS["balanced"], 12)
        results = trial["results"]
        self.assertEqual({key: row["action"] for key, row in results.items()}, {
            "encouraged": "speak", "neutral": "wait", "interrupted": "reflect", "quiet": "hold",
        })
        self.assertEqual({key: row["feedback"] for key, row in results.items()}, {
            "encouraged": .06, "neutral": 0., "interrupted": -.07, "quiet": -.08,
        })
        question = results["encouraged"]["question"]
        self.assertTrue(question.endswith("?"))
        self.assertNotEqual(question, trial["question"])
        for branch in ("encouraged", "neutral", "interrupted"):
            self.assertEqual(results[branch]["candidate"], question)
        self.assertEqual(results["quiet"]["candidate"], "")
        self.assertEqual(results["neutral"]["retry"], 2)
        self.assertLess(results["interrupted"]["terms"]["felt caution"], 0)
        self.assertEqual(results["neutral"]["terms"]["felt caution"], 0)

    def test_histories_are_matched_and_contain_no_world_evidence(self):
        # Inspect the inputs to the real policy, including the reference decision.
        with patch("cognitive_agent.reactions.decide", wraps=decide) as policy:
            trial = compare_reactions(PRESETS["reserved"], 9)
        first, *branches = policy.call_args_list
        self.assertEqual(first.args[2:], (PRESETS["bold"], 12))
        self.assertEqual(len(branches), 4)
        matched = []
        for call, branch in zip(branches, trial["reactions"]):
            entity, turns, traits, quiet = call.args
            self.assertEqual((traits, quiet), (PRESETS["reserved"], 9))
            opening, attempt, feedback, opportunity = deepcopy(turns)
            self.assertEqual(opening["message"], trial["message"])
            self.assertEqual(attempt["reply"], trial["question"])
            self.assertEqual(attempt.pop("cut"), branch == "interrupted")
            self.assertEqual(feedback.pop("message"), trial["reactions"][branch])
            self.assertEqual(opportunity["message"], trial["opportunity"])
            self.assertGreaterEqual(opportunity["at"] - attempt["done"], COOLDOWN)
            self.assertEqual(opportunity["done"] + quiet, trial["at"])
            self.assertEqual(entity.view()["time"], trial["at"])
            self.assertEqual(entity.view()["interests"][0]["mass"], 0.)
            matched.append((opening, attempt, feedback, opportunity))
        self.assertTrue(all(history == matched[0] for history in matched))

    def test_timing_changes_only_the_second_decision(self):
        balanced = PRESETS["balanced"]
        early = compare_reactions(balanced, 10)
        self.assertEqual(early["results"]["encouraged"]["retry"], 1)
        self.assertEqual(compare_reactions(balanced, 11)["results"]["encouraged"]["action"], "speak")
        later = compare_reactions(balanced, 14)
        self.assertEqual(later["at"] - early["at"], 4)
        self.assertEqual(later["results"]["neutral"]["action"], "speak")
        self.assertEqual(compare_reactions(balanced, 0)["results"]["neutral"]["retry"], 14)
        for name, traits in PRESETS.items():
            trial = compare_reactions(traits, 60)
            self.assertEqual(trial["question"], early["question"])
            self.assertEqual(trial["results"]["quiet"]["action"], "hold")
            self.assertEqual(trial["results"]["interrupted"]["action"],
                             "speak" if name == "bold" else "reflect")

    def test_results_are_reproducible_and_detached(self):
        traits = dict(PRESETS["balanced"])
        trial = compare_reactions(traits, 12)
        snapshot = json.loads(json.dumps(trial, allow_nan=False))
        trial["results"]["encouraged"]["terms"].clear()
        trial["reactions"].clear()
        self.assertEqual(snapshot, compare_reactions(traits, 12))
        self.assertEqual(traits, PRESETS["balanced"])

    def test_validate_traits_and_second_pause(self):
        traits = PRESETS["balanced"]
        for invalid in (True, None, -1, 1.5, 61, "12"):
            with self.assertRaises(ValueError):
                compare_reactions(traits, invalid)
        for invalid in (None, {}, PRESETS, dict(traits, caution=True), dict(traits, confidence=1.1),
                        dict(traits, curiosity=float("nan")), dict(traits, extra=1)):
            with self.assertRaises(ValueError):
                compare_reactions(invalid, 12)
