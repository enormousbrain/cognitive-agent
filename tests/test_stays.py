import unittest

from cognitive_agent import stays


def trial(**overrides):
    data = dict(op="stays", paths="different", days=3, quiet=False, story="stage")
    return stays.evaluate({**data, **overrides})["entities"]


class WhatStaysTests(unittest.TestCase):
    def test_same_experience_different_retention_and_history_controls(self):
        for story, topics in (("stage", ["Robotics", "Music"]), ("garden", ["Nature", "Astronomy"])):
            with self.subTest(story=story):
                pair = trial(story=story)
                swapped = trial(story=story, paths="swap")
                matched = trial(story=story, paths="same")
                self.assertEqual([e["name"] for e in pair], ["Sol", "Nova"])
                self.assertEqual([e["decision"]["topic"] for e in pair], topics)
                for i, e in enumerate(pair):
                    # The binding and identity stay put as experience moves.
                    self.assertNotEqual(e["before"], e["after"])
                    self.assertEqual(e["before"], swapped[i]["before"])
                    self.assertEqual(e["name"], swapped[i]["name"])
                    for key in ("history", "stages", "choices", "decision", "recall"):
                        self.assertEqual(e[key], swapped[1-i][key])
                        self.assertEqual(matched[0][key], matched[1][key])
                    self.assertEqual([s["count"] for s in e["stages"]], [3, 4, 32, 32])
                    kept, passed = e["choices"]
                    self.assertTrue(kept["kept"])
                    self.assertFalse(passed["kept"])
                    self.assertEqual(kept["source"], "4")
                    self.assertIn(kept["text"], e["recall"])
                    self.assertNotIn(passed["text"], e["recall"])
                    self.assertEqual(e["decision"]["action"], "speak")
                    self.assertLessEqual(e["decision"]["delay"], 20)
                    before, after = [s["memories"][0] for s in e["stages"][2:]]
                    self.assertEqual(before["text"], after["text"])
                    self.assertLess(after["strength"], before["strength"])
                    self.assertEqual(before["confidence"], after["confidence"])

    def test_memory_without_a_strong_enough_reason_to_initiate(self):
        sol, nova = trial(paths="unrelated", days=5)
        self.assertEqual(sol["recall"], nova["recall"])
        self.assertEqual(sol["decision"]["action"], "speak")
        self.assertEqual(nova["decision"]["action"], "reflect")
        self.assertEqual(nova["decision"]["question"], "")
        self.assertLess(nova["decision"]["score"], nova["decision"]["threshold"])
        self.assertEqual(trial(paths="unrelated", days=3)[1]["decision"]["action"], "speak")

    def test_retention_does_not_require_initiative_or_authorize_contact(self):
        for options in ({"quiet": True}, {"days": 7}, {"days": 8}):
            for e in trial(**options):
                self.assertEqual(e["decision"]["action"], "hold")
                self.assertEqual(e["decision"]["question"], "")
                self.assertIn(e["choices"][0]["text"], e["recall"])

    def test_endpoints_accept_only_bounded_controls(self):
        for update in ({"days": False}, {"days": 0}, {"days": 9}, {"days": 3.5},
                       {"quiet": "false"}, {"op": None}, {"story": "My own text"},
                       {"paths": "load"}, {"account": "other"}, {"history": []}):
            with self.subTest(**update), self.assertRaises(ValueError):
                trial(**update)
