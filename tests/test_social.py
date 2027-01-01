"""The experiment varies a synthetic partner's reception of the same opportunities."""
from copy import deepcopy
import json
import unittest

from cognitive_agent.initiative import PRESETS
from cognitive_agent.social import (append_session, empty_memory, simulate, summary,
                                    validate_memory)
from cognitive_agent.talk import compare


PATTERNS = {"mira": "warm", "rowan": "mixed", "theo": "brusque"}
BALANCED = PRESETS["balanced"]


class RelationshipTests(unittest.TestCase):
    def test_one_partner_only_and_no_aliases(self):
        original = empty_memory()
        outcomes = ["encouraged"]
        saved = append_session(original, "mira", outcomes)
        outcomes.clear()
        before = summary(original)
        after = summary(saved)
        self.assertEqual(original, empty_memory())
        self.assertGreater(after["mira"]["confidence"], before["mira"]["confidence"])
        for other in ("rowan", "theo"):
            self.assertEqual(after[other], before[other])
        copy = validate_memory(saved)
        saved["people"]["mira"][0].clear()
        self.assertEqual(summary(copy), after)

    def test_one_visit_has_bounded_weight(self):
        def measure(outcomes):
            return summary(append_session(empty_memory(), "mira", outcomes))["mira"]
        once = measure(["encouraged"])
        self.assertEqual(once, measure(["encouraged"] * 40))
        self.assertEqual(once["evidence"], 1)
        self.assertEqual(measure(["encouraged", "discouraged"])["adjustment"], 0)
        self.assertLess(0, measure(["engaged"])["adjustment"])
        self.assertLess(measure(["engaged"])["adjustment"], once["adjustment"])
        self.assertLess(measure(["discouraged"])["adjustment"], measure(["interrupted"])["adjustment"])
        self.assertLess(measure(["interrupted"])["adjustment"], 0)
        self.assertEqual(measure(["neutral", "quiet"]), measure([]))

    def test_many_visits_roll_forward_and_can_recover(self):
        memory = empty_memory()
        memory["people"]["mira"] = [["encouraged"]] * 90
        before = summary(memory)["mira"]
        self.assertGreater(before["adjustment"], .15)
        self.assertLess(before["adjustment"], .25)
        # A quiet visit can age a prior, without adding directional evidence.
        memory = append_session(memory, "mira", [])
        now = summary(memory)["mira"]
        self.assertLess(now["evidence"], before["evidence"])
        self.assertGreater(now["adjustment"], 0)
        for _ in range(12):
            memory = append_session(memory, "mira", ["discouraged"])
        self.assertLess(summary(memory)["mira"]["adjustment"], 0)
        self.assertEqual(len(memory["people"]["mira"]), 90)
        self.assertEqual(memory["people"]["mira"][-13], [])

    def test_rejects_non_categories_overlong_histories_and_unexpected_keys(self):
        base = empty_memory()
        for invalid in (None, {}, dict(base, version=True), dict(base, version=2),
                        dict(base, note="text"), dict(base, people=[]),
                        dict(base, people={"mira": []}), dict(base, people=dict(base["people"], unknown=[]))):
            with self.assertRaises(ValueError):
                validate_memory(invalid)
        for bad in (None, {}, "quiet", ["unrecognized"], [[]], [True], [{"label": "engaged"}],
                    ["neutral"] * 41):
            with self.assertRaises(ValueError):
                append_session(base, "mira", bad)
        with self.assertRaises(ValueError):
            append_session(base, "unknown", [])
        with self.assertRaises(ValueError):
            validate_memory(dict(base, people=dict(base["people"], theo=[[]] * 91)))


class SocialExperimentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.people = simulate(empty_memory(), PATTERNS, BALANCED)["people"]

    def test_different_decisions_from_the_same_start_and_matched_clock(self):
        mira, rowan, theo = [self.people[p] for p in PATTERNS]
        self.assertEqual(mira[0], rowan[0])
        self.assertEqual(mira[0], theo[0])
        self.assertEqual(mira[0]["confidence"], BALANCED["confidence"])
        self.assertEqual(mira[0]["probe"]["action"], "wait")
        self.assertEqual(mira[-1]["probe"]["action"], "speak")
        self.assertEqual(rowan[-1]["probe"]["action"], "wait")
        self.assertEqual(theo[-1]["probe"]["action"], "reflect")
        self.assertGreater(mira[-1]["asked"], rowan[-1]["asked"])
        self.assertGreater(rowan[-1]["asked"], theo[-1]["asked"])
        self.assertGreater(theo[1]["caution"], mira[1]["caution"])
        self.assertEqual(theo[2]["caution"], 0)
        self.assertEqual(len(mira), 31)
        for day, frames in enumerate(zip(mira, rowan, theo, strict=True)):
            self.assertEqual({f["day"] for f in frames}, {day})
            self.assertEqual(len({f["pause"] for f in frames}), 1)
            for frame in frames:
                asked = frame["decision"] == "speak"
                self.assertEqual(asked, bool(frame["outcome"]))
                self.assertEqual(asked, bool(frame["question"]))
                self.assertEqual(frame["probe"]["feedback"], 0)
        # Check the final probes against the actual Compare profiles kernel.
        profiles = {key: dict(BALANCED, confidence=frames[-1]["confidence"])
                    for key, frames in zip(PRESETS, (mira, rowan, theo), strict=True)}
        result = compare(dict(op="compare", profiles=profiles, quiet=12, turns=[], sample=True))
        self.assertEqual(list(result["decisions"].values()), [f[-1]["probe"] for f in (mira, rowan, theo)])

    def test_no_evidence_from_unasked_questions(self):
        trial = simulate(empty_memory(), PATTERNS, PRESETS["reserved"])
        for frames in trial["people"].values():
            for frame in frames:
                self.assertEqual(frame["confidence"], PRESETS["reserved"]["confidence"])
                self.assertEqual(frame["evidence"], 0)
                self.assertEqual(frame["asked"], 0)
                self.assertIsNone(frame["outcome"])

    def test_identity_never_encodes_reaction_and_reversal_is_possible(self):
        run = simulate(empty_memory(), dict(PATTERNS, mira="brusque", theo="warming"), BALANCED)
        people = run["people"]
        self.assertEqual(people["mira"], self.people["theo"])
        self.assertEqual(people["rowan"], self.people["rowan"])
        self.assertEqual(people["theo"][:16], people["mira"][:16])
        self.assertLess(people["theo"][15]["confidence"], BALANCED["confidence"])
        self.assertGreater(people["theo"][30]["confidence"], BALANCED["confidence"])

    def test_completed_encounters_alone_reconstruct_each_next_start(self):
        memory = empty_memory()
        for day in range(1, 31):
            for person, frames in self.people.items():
                previous, current = frames[day - 1:day + 1]
                self.assertEqual(current["before"], previous["confidence"])
                outcome = current["outcome"]
                memory = append_session(memory, person, [outcome] if outcome else [])
                for key, value in summary(memory)[person].items():
                    self.assertEqual(current[key], value)
        snapshot = deepcopy(memory)
        restored = json.loads(json.dumps(memory))
        run = simulate(restored, PATTERNS, BALANCED)
        self.assertEqual(restored, snapshot)
        for person, frames in run["people"].items():
            prior = self.people[person][-1]
            self.assertEqual(frames[0]["confidence"], prior["confidence"])
            self.assertEqual(frames[0]["probe"], prior["probe"])
            self.assertEqual(frames[0]["asked"], 0)

    def test_reject_invalid_trial_inputs(self):
        for invalid in (None, {}, dict(PATTERNS, rowan="guess"), dict(PATTERNS, mira=[]),
                        dict(PATTERNS, extra="warm")):
            with self.assertRaises(ValueError):
                simulate(empty_memory(), invalid, BALANCED)
        with self.assertRaises(ValueError):
            simulate(empty_memory(), PATTERNS, dict(BALANCED, confidence=float("nan")))
