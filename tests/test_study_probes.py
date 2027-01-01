import unittest
from unittest.mock import patch

from cognitive_agent.core import Profile, initial_state, observe
from cognitive_agent.study_probes import context, probe, _StudyFaculty


class StudyProbesTest(unittest.TestCase):
    def setUp(self):
        self.profile = Profile("test", "Fern")
        self.state = initial_state(self.profile, 0)
        self.state["study"] = {"shared_topic": None, "episodes": ["PRIVATE"]}

    def schedule(self, start):
        return observe(self.profile, self.state, {
            "entity_id": "test", "id": "schedule", "kind": "expect", "at": 0,
            "data": {"id": "visit", "prediction": "the observatory visit",
                     "start": start, "end": start + 60, "importance": 1,
                     "confidence": .8, "desirability": .9}})

    def test_window_and_privacy(self):
        near, far = self.schedule(10), self.schedule(3600)
        near["expectations"]["private-visit"] = {"prediction": "PRIVATE"}
        near["expectations"]["visit"]["goal_id"] = "PRIVATE"
        self.assertNotEqual(context(self.profile, near), context(self.profile, far))
        self.assertNotIn("PRIVATE", str(context(self.profile, near)))
        self.assertIn("Day 1 at 00:00:10", probe(self.profile, near, "warm", "promise", [])["reply"])
        self.assertIn("Day 1 at 01:00:00", probe(self.profile, far, "plain", "promise", [])["reply"])

    def test_recall_beyond_history_after_swap_and_resolution(self):
        state = self.schedule(2 * 86400 + 600)
        turns = [probe(self.profile, state, "plain", "promise", [])]
        for _ in range(7):
            turns.append(probe(self.profile, state, "plain", "greeting", turns))
        self.assertNotIn("observatory", str(turns[-6:]))
        answer = probe(self.profile, state, "warm", "promise", turns)
        self.assertEqual(answer["history_size"], 6)
        self.assertTrue(answer["correct"])
        self.assertNotEqual(answer["reply"], turns[0]["reply"])
        for expected in ("the observatory visit", "Day 3 at 00:10:00", "pending"):
            self.assertIn(expected, answer["reply"])
        resolved = observe(self.profile, state, {
            "entity_id": "test", "id": "done", "kind": "resolve", "at": 2 * 86400 + 601,
            "data": {"id": "visit", "outcome": "fulfilled"}})
        self.assertIn("fulfilled", probe(self.profile, resolved, "warm", "promise", turns)["reply"])

    def test_revoke_and_validate(self):
        for style in ("plain", "warm"):
            for question in ("identity", "greeting", "focus", "promise"):
                self.assertTrue(probe(self.profile, self.state, style, question, [])["correct"])
        self.state["study"]["shared_topic"] = "optics"
        prior = probe(self.profile, self.state, "plain", "focus", [])
        self.assertIn("optics", prior["reply"])
        self.state["study"]["shared_topic"] = None
        with patch.object(_StudyFaculty, "respond", autospec=True, side_effect=_StudyFaculty.respond) as spy:
            result = probe(self.profile, self.state, "warm", "focus", [prior])
            self.assertTrue(result["correct"])
            self.assertNotIn("optics", str(spy.call_args.args[1]))
        for style, question in (("remote", "identity"), ("plain", "arbitrary text")):
            with self.assertRaises(ValueError):
                probe(self.profile, self.state, style, question, [])

    def test_false_identity_is_a_failed_probe_even_when_schema_valid(self):
        bad = {"reply": "My name is Birch.", "justification": "", "proposal": None, "suggested_goal": None}
        with patch.object(_StudyFaculty, "respond", return_value=bad):
            self.assertFalse(probe(self.profile, self.state, "plain", "identity", [])["correct"])
