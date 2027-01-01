"""Scoped follow-ups from the same laptop exchange, after simulated absence."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from cognitive_agent.initiative import PRESETS, decide
from cognitive_agent.lumen import Lumen
from cognitive_agent.reactions import _exchange
from cognitive_agent.recall import STORIES, consider
from cognitive_agent.study import DAY


def trial(**changes):
    options = dict(story="robot", days=3, profile="balanced", adjustment=0, quiet=14, style="warm")
    return consider(**{**options, **changes})


class RecallTests(TestCase):
    def test_silence_starts_on_return_not_at_the_last_laptop_turn(self):
        for story, word in (("robot", "wider feet"), ("garden", "seedlings"), ("music", "drums")):
            with self.subTest(story=story):
                arrival = trial(story=story, quiet=0)["decision"]
                self.assertEqual((arrival["action"], arrival["retry"], arrival["question"]), ("wait", 14, ""))
                self.assertEqual(trial(story=story, quiet=13)["decision"]["retry"], 1)
                result = trial(story=story)
                self.assertEqual((result["entity_id"], result["name"]), ("study-lumen", "Lumen"))
                self.assertEqual(result["decision"]["action"], "speak")
                self.assertIn(word, result["decision"]["question"])
                self.assertGreaterEqual(result["decision"]["score"], result["decision"]["threshold"])
                self.assertAlmostEqual(result["decision"]["score"], sum(result["decision"]["terms"].values()))

    def test_return_adds_no_dialogue_evidence_or_persistent_mutation(self):
        prior = deepcopy(STORIES)
        with patch("cognitive_agent.recall.decide", wraps=decide) as policy:
            result = trial()
        entity, turns, _, quiet = policy.call_args.args
        self.assertEqual(entity.turn, 2)
        self.assertEqual([t["message"] for t in turns], [m["text"] for m in prior["robot"]["opening"][::2]])
        self.assertEqual(entity.state["time"], turns[-1]["done"] + 3 * DAY + quiet)
        self.assertEqual(entity.state["beliefs"], {})
        self.assertEqual(entity.view()["interests"][0]["status"], "open")
        self.assertEqual(trial(), result)
        self.assertEqual(STORIES, prior)

    def test_age_temperament_and_adjustment_influence_the_same_policy(self):
        first, third, later = trial(days=1), trial(), trial(days=4)
        self.assertGreater(first["interest"], third["interest"])
        self.assertGreater(third["interest"], later["interest"])
        self.assertEqual([item["gap"] for item in (first, third, later)], [.75] * 3)
        self.assertEqual(later["decision"]["action"], "reflect")
        self.assertEqual(trial(profile="reserved", quiet=60)["decision"]["question"], "")
        self.assertEqual(trial(adjustment=-.14, quiet=60)["decision"]["action"], "reflect")
        self.assertEqual(trial(adjustment=.18, quiet=12)["decision"]["action"], "speak")
        self.assertEqual(trial(days=7, profile="bold", adjustment=.18)["confidence"], 1.)
        self.assertEqual(trial(profile="reserved", adjustment=-.25)["confidence"], 0.)

    def test_wording_cannot_change_scores_or_authority(self):
        for story in STORIES:
            a, b = [trial(story=story, style=style) for style in ("warm", "concise")]
            for key in ("question", "candidate"):
                self.assertNotEqual(a["decision"].pop(key), b["decision"].pop(key))
            self.assertEqual(a, b)

    def test_no_implicit_recall_or_escape_from_other_boundaries(self):
        entity = Lumen()
        turns = [_exchange(entity, "A little robot.", "Go on.")]
        entity.advance(DAY)
        traits = PRESETS["bold"]
        proposal = ("robot", "Did wider feet help?")
        self.assertEqual(decide(entity, turns, traits, 15, recall=proposal)["action"], "hold")
        turns.append(_exchange(entity, "A walking robot.", "Thanks."))
        entity.advance(DAY)
        self.assertEqual(decide(entity, turns, traits, 15)["action"], "hold")
        self.assertEqual(decide(entity, turns, traits, 15, recall=("music", "How was it?"))["action"], "hold")
        self.assertEqual(decide(entity, turns, traits, 15, recall=proposal)["action"], "speak")
        turns.append(_exchange(entity, "Do not interrupt me.", "Understood."))
        entity.advance(DAY)
        held = decide(entity, turns, traits, 15, recall=proposal)
        self.assertEqual((held["action"], held["candidate"], held["question"]), ("hold", "", ""))

    def test_reject_invalid_or_unbounded_conditions(self):
        for key, bad in {"profile": ("invented", []), "days": (True, 0, 8, 3.5),
                         "adjustment": (None, True, float("nan"), .3, -.3),
                         "quiet": (False, -1, 61, "14"), "style": ("invented", []),
                         "story": ("unknown", {})}.items():
            for value in bad:
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    trial(**{key: value})
