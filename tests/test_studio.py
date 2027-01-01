"""Counterfactual tests use only synthetic input and the actual Studio route's reducer."""
import json
import unittest

from cognitive_agent.studio import DAY, LIMIT, PRESETS_STUDIO, evaluate


def run(events, **extra):
    return evaluate({"op": "studio", "version": 1, "events": events, **extra})["frames"]


def compare(frame):
    return tuple({k: v for k, v in entity.items() if k not in ("name", "label", "entity_id")}
                 for entity in frame["entities"])


class StudioTests(unittest.TestCase):
    def test_presets_are_repeatable_and_synchronized(self):
        for name, events in PRESETS_STUDIO.items():
            with self.subTest(preset=name):
                frames = run(events)
                self.assertEqual(frames, json.loads(json.dumps(run(events), allow_nan=False)))
                self.assertEqual(len(frames), len(events) + 1)
                self.assertEqual(*compare(frames[0]))
                for frame in frames:
                    self.assertEqual([e["time"] for e in frame["entities"]], [frame["at"]] * 2)

    def test_the_answer_follows_experience_and_survives_restart(self):
        original, reverse, control = [run(PRESETS_STUDIO[k]) for k in ("paths", "swapped", "matched")]
        for a, b, c in zip(original, reverse, control):
            self.assertEqual(compare(a), compare(b)[::-1])
            self.assertEqual(*compare(c))
            self.assertEqual(compare(a)[0], compare(c)[0])
        self.assertEqual(original[-1]["at"], DAY + 14)
        left, right = original[-1]["entities"]
        self.assertEqual(left["experience"]["event"], right["experience"]["event"])
        self.assertEqual(left["selected"], "explore-robot")
        self.assertEqual(right["selected"], "explore-music")
        self.assertIn("robotics", left["experience"]["reply"])
        self.assertIn("music", right["experience"]["reply"])
        self.assertGreater(left["interests"][0]["conflict"], right["interests"][0]["conflict"])

    def test_feedback_alone_changes_the_action_with_this_person(self):
        frames = run(PRESETS_STUDIO["social"])
        a, b = frames[6]["entities"]
        self.assertEqual(a["goals"], b["goals"])
        self.assertEqual(a["interests"], b["interests"])
        self.assertGreater(a["confidence"], b["confidence"])
        self.assertEqual([e["experience"]["decision"]["action"] for e in (a, b)], ["speak", "wait"])
        self.assertNotIn("reply", a["experience"])
        self.assertEqual(*compare(frames[10]))
        self.assertEqual([e["confidence"] for e in frames[11]["entities"]],
                         [a["confidence"], b["confidence"]])

    def test_anticipation_survives_capability_loss_but_cancellation_sticks(self):
        frames = run(PRESETS_STUDIO["promise"])
        self.assertEqual(*compare(frames[2]))
        for step in (4, 5):
            a, b = frames[step]["entities"]
            self.assertEqual(a["selected"], "listen")
            self.assertIn("capability", next(g for g in a["goals"] if g["id"] == "prepare")["reasons"])
            self.assertEqual(b["follow_up"]["status"], "cancelled")
        a, b = frames[7]["entities"]
        self.assertEqual([a["selected"], b["selected"]], ["prepare", "listen"])
        self.assertGreater(a["signals"]["excitement"], b["signals"]["excitement"])
        self.assertEqual([e["follow_up"]["status"] for e in frames[-1]["entities"]],
                         ["fulfilled", "cancelled"])

    def test_shared_and_private_names_have_different_audiences(self):
        frames = run(PRESETS_STUDIO["names"])
        for step, expected in ((4, ["Pip", "Pip"]), (6, ["Pip", "Sol"]),
                               (8, ["Pip", "Pip"]), (10, ["Lumen", "Sol"])):
            for e, name in zip(frames[step]["entities"], expected):
                self.assertEqual(e["name"], name)
                self.assertIn("I'm " + name + ".", e["experience"]["reply"])
        self.assertNotIn("Pip", json.dumps(frames[6]["entities"][1]))
        # Even a deliberately inconvenient custom journal is safe to replay.
        offer = ["pair", "offer", "idle"]
        confirm = ["pair", "adopt", "idle"]
        frames = run([offer, offer, ["restart"], confirm, ["person", "rowan"], offer, confirm])
        self.assertIsNone(frames[3]["entities"][0]["naming"]["pending"])
        self.assertIn("approval", frames[-1]["entities"][0]["experience"]["event"])
        self.assertTrue(all(f["entities"][0]["name"] == "Lumen" for f in frames))

    def test_away_relationship_catches_up_without_learning_the_other_history(self):
        events = [["pair", "plan", "robot"], ["person", "rowan"], ["pair", "music", "sky"],
                  *([["time", 3 * DAY]] * 3), ["restart"], ["person", "mira"]]
        a, b = run(events)[-1]["entities"]
        self.assertEqual(a["follow_up"]["status"], "expired")
        self.assertFalse(a["interests"])
        self.assertEqual([item["label"] for item in b["interests"]], ["Robotics"])
        self.assertEqual(a["time"], 9 * DAY)

    def test_rewind_does_not_edit_the_past_or_reapply_feedback(self):
        prefix = [["pair", "interrupted", "idle"], ["pause", 14]]
        left, right = run(prefix)[-1]["entities"]
        self.assertEqual(left["experience"]["decision"]["action"], "hold")
        self.assertEqual(left["relationship"]["sessions"], 1)
        self.assertEqual(right["relationship"]["sessions"], 0)
        self.assertEqual(run(prefix), run(prefix + [["pair", "encouraged", "identity"]])[:-1])
        self.assertEqual(run(prefix), run(prefix + [["restart"]])[:-1])

    def test_only_bounded_synthetic_events_can_enter_studio(self):
        for event in (None, {}, [], ["pair", "idle", "idle"], ["pair", "secret", "robot"],
                      ["pair", [], "identity"], ["pause", 1], ["time", True], ["time", 60.0],
                      ["body", "other"], ["person", "other"], ["restart", {}], ["load", {}]):
            with self.subTest(event=event), self.assertRaises(ValueError):
                run([event])
        for events in ([["restart"]] * (LIMIT + 1), [["time", 3 * DAY]] * 11):
            with self.assertRaises(ValueError):
                run(events)
        for extra in ({"version": True}, {"op": "talk"}, {"snapshot": {}}, {"model": "third-party"}):
            with self.assertRaises(ValueError):
                run([], **extra)
        self.assertEqual(len(run([["pair", "robot", "music"]] * LIMIT)), LIMIT + 1)
