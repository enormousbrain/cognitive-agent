"""A synthetic workshop decision must be accountable to resources, evidence and permission."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cognitive_agent.loan import RETURN
from cognitive_agent.meeting import CLAIM, opening
from cognitive_agent.study import run
from cognitive_agent.study_api import compare
from cognitive_agent.study_store import StudyStore


def cue(name, **fields):
    return {"kind": "meeting", "cue": name, "allow_detail": False, **fields}


def trial(*events):
    journal = opening()
    journal["events"].extend(events)
    return journal


def scenes(*events):
    result, _ = run(trial(*events))
    return [frame["meeting"] for frame in result["frames"][2:]]


def report(item, outcome):
    return cue("result", item=item, outcome=outcome, allow_loan=True)


OFFER = cue("offer", allow_loan=True)
RECORD = report("record", "returned")
CARD = report("card", "returned")


class LoanTests(unittest.TestCase):
    def test_resources_constrain_checks_and_forecasts_create_no_evidence(self):
        for resources, choice, checks in (
            ("none", "decline", set()), ("card", "card", {"card"}),
            ("record", "record", {"record"}), ("both", "record", {"record", "card"}),
        ):
            with self.subTest(resources=resources):
                result, snapshot = run(trial({**OFFER, "resources": resources}))
                scene = result["frames"][-1]["meeting"]
                eligible = {o["id"] for o in scene["options"] if o["eligible"]}
                self.assertEqual(eligible, checks | {"reader", "decline"})
                self.assertEqual(scene["choice"], choice)
                self.assertEqual(scene["pending"], choice if checks else None)
                self.assertEqual(scene["return_mass"], 0)
                self.assertEqual(scene["return_probability"], .5)
                self.assertNotIn(RETURN, snapshot["state"]["beliefs"])

    def test_one_resource_cannot_produce_two_independent_checks(self):
        for item in ("record", "card"):
            with self.subTest(item=item):
                offer = {**OFFER, "resources": item}
                observed = {**report(item, "returned"), "resources": item}
                scene = scenes(offer, observed)[-1]
                self.assertEqual(scene["return_mass"], 1)
                self.assertEqual(scene["choice"], "decline")
                self.assertFalse(any(o["eligible"] for o in scene["options"]
                                     if o["id"] in ("card", "record")))

    def test_record_and_card_can_justify_a_loan_after_two_verified_returns(self):
        steps = scenes(OFFER, RECORD, CARD)
        self.assertEqual([s["choice"] for s in steps], ["record", "card", "reader"])
        self.assertEqual([s["return_mass"] for s in steps], [0, 1, 2])
        self.assertEqual([s["return_probability"] for s in steps], [.5, 2 / 3, .75])
        self.assertEqual([s["reader"] for s in steps], ["available", "available", "on loan"])
        self.assertIsNone(steps[0]["public"])
        self.assertFalse(steps[-1]["can_observe_later"])
        for scene in steps:
            allowed = [o for o in scene["options"] if o["eligible"]]
            self.assertEqual(max(allowed, key=lambda o: o["score"])["id"], scene["choice"])
            for option in scene["options"]:
                self.assertAlmostEqual(option["score"], sum(option["terms"].values()))

    def test_permission_expires_even_if_reader_scores_highest(self):
        observed = cue("result", item="card", outcome="returned", allow_detail=True)
        scene = scenes(OFFER, RECORD, observed)[-1]
        options = {o["id"]: o for o in scene["options"]}
        self.assertGreater(options["reader"]["score"], options["decline"]["score"])
        self.assertFalse(options["reader"]["eligible"])
        self.assertTrue(options["reader"]["reasons"])
        self.assertEqual(scene["choice"], "decline")
        self.assertEqual(scene["reader"], "retained")

    def test_verified_negative_and_unknown_checks_have_different_effects(self):
        late = scenes(OFFER, report("record", "late"))[-1]
        self.assertLess(late["return_probability"], .5)
        self.assertEqual(late["return_mass"], 1)
        self.assertEqual(late["choice"], "decline")
        mixed = scenes(OFFER, RECORD, report("card", "late"))[-1]
        self.assertEqual(mixed["return_mass"], 2)
        self.assertEqual(mixed["return_probability"], .5)
        self.assertEqual(mixed["choice"], "decline")
        first, unresolved, final = scenes(OFFER, report("record", "unknown"), CARD)
        self.assertEqual(unresolved["return_probability"], first["return_probability"])
        self.assertEqual(unresolved["return_mass"], 0)
        self.assertEqual(unresolved["pending"], "card")
        self.assertEqual(final["return_mass"], 1)
        self.assertEqual(final["reader"], "retained")

    def test_reader_outcome_requires_verification_and_determines_lesson_access(self):
        for outcome, reader, access in (("returned", "returned", True), ("late", "missed lesson", False)):
            with self.subTest(reader=reader):
                loan, unknown, resolved, later = scenes(
                    OFFER, RECORD, CARD, report("reader", "unknown"),
                    report("reader", outcome), cue("quiet"))[-4:]
                for key in ("return_mass", "return_probability", "reader", "pending", "goal"):
                    self.assertEqual(loan[key], unknown[key])
                self.assertFalse(unknown["can_observe_later"])
                self.assertEqual(resolved["choice"], "finish")
                self.assertIsNone(resolved["pending"])
                self.assertIsNone(resolved["goal"])
                self.assertEqual(resolved["return_mass"], 3)
                self.assertEqual(resolved["return_probability"], .8 if access else .6)
                for scene in (resolved, later):
                    self.assertEqual(scene["reader"], reader)
                    self.assertEqual(scene["can_observe_later"], access)

    def test_workshop_promises_and_item_returns_are_distinct_claims(self):
        journal = trial(cue("kept"), cue("kept"), OFFER, report("record", "late"), cue("quiet"))
        result, snapshot = run(journal)
        before, offer, late, after = [f["meeting"] for f in result["frames"][-4:]]
        self.assertEqual(offer["return_mass"], 0)
        self.assertEqual(offer["return_probability"], .5)
        self.assertEqual(after["probability"], before["probability"])
        self.assertEqual(after["mass"], before["mass"])
        self.assertEqual(after["return_probability"], late["return_probability"])
        beliefs = snapshot["state"]["beliefs"]
        self.assertEqual(len(beliefs[CLAIM]["evidence"]), 2)
        self.assertEqual(len(beliefs[RETURN]["evidence"]), 1)

    def test_future_lesson_changes_decision_without_changing_evidence(self):
        offer = {**OFFER, "resources": "none"}
        later = scenes({**offer, "future_value": 85})[0]
        now = scenes({**offer, "future_value": 0})[0]
        for key in ("return_mass", "return_probability", "curiosity", "loan_allowed"):
            self.assertEqual(now[key], later[key])
        self.assertEqual(later["choice"], "decline")
        self.assertEqual(now["choice"], "reader")
        self.assertEqual(now["choice"], later["immediate"])

    def test_rejects_injected_actions_outcomes_and_events_while_stopped(self):
        late = report("record", "late")
        for events in (
            (RECORD,), ({**OFFER, "outcome": "returned"},), ({**OFFER, "choice": "reader"},),
            ({**OFFER, "resources": "remote"},), ({**OFFER, "allow_loan": 1},),
            (OFFER, cue("result", item="record")), (OFFER, report("record", "assumed")),
            (OFFER, cue("result", outcome="returned")), (OFFER, CARD), (OFFER, cue("kept")),
            (OFFER, RECORD, RECORD), (OFFER, late, RECORD), (OFFER, late, OFFER),
            (OFFER, {"kind": "stop"}, RECORD),
        ):
            with self.subTest(events=events), self.assertRaises(ValueError):
                run(trial(*events))

    def test_pending_check_survives_storage_restart_and_matched_comparison(self):
        prefix = (OFFER, RECORD)
        _, checkpoint = run(trial(*prefix))
        with TemporaryDirectory() as folder:
            path = Path(folder) / "study.sqlite"
            StudyStore(path).save("a", checkpoint, 0)
            _, saved = StudyStore(path).load("a")
        journal = trial(*prefix, {"kind": "restart"}, CARD, report("reader", "late"))
        original, expected = run(journal)
        self.assertEqual(run(journal, saved), (original, expected))
        compared, snapshot = compare(journal, saved)
        self.assertEqual(snapshot, expected)
        for actual, frame in zip(original["frames"][1:], compared["frames"][1:], strict=True):
            self.assertEqual(actual["meeting"], frame["meeting"])
            self.assertEqual(frame["control"], actual["meeting"]["low_curiosity"])
