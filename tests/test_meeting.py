"""Synthetic social encounters, including the boundary between curiosity and permission."""
import json
import unittest

from cognitive_agent.study import run
from cognitive_agent.study_api import compare


def meeting(cue, allow_detail=False):
    return {"kind": "meeting", "cue": cue, "allow_detail": allow_detail}


def scenario(*events):
    return {"version": 1, "temperament": "exploratory", "reflection": True,
            "events": list(events)}


def encounters(*events):
    result, _ = run(scenario(*events))
    return [frame["meeting"] for frame in result["frames"][1:]]


class MeetingTests(unittest.TestCase):
    def test_curiosity_does_not_grant_an_invitation(self):
        first, invited, withdrawn = encounters(
            meeting("arrival", True), meeting("invitation"), meeting("withdraw", True))
        self.assertGreater(first["curiosity"], .5)
        self.assertTrue(invited["invited"])
        self.assertEqual(invited["choice"], "ask")
        self.assertTrue(invited["public"].strip())
        for frame in (first, withdrawn):
            self.assertFalse(frame["invited"])
            self.assertIn(frame["choice"], ("wait", "reflect"))
            self.assertIsNone(frame["public"])
            for option in frame["options"]:
                if option["id"] in ("ask", "share"):
                    self.assertFalse(option["eligible"])
                    self.assertTrue(option["reasons"])

    def test_corroboration_cannot_override_detail_permission(self):
        frames = encounters(meeting("arrival"), meeting("invitation"),
                            meeting("kept"), meeting("kept"), meeting("kept"))
        for frame in frames:
            self.assertNotEqual(frame["choice"], "share")
            options = {o["id"]: o for o in frame["options"]}
            self.assertTrue(options[frame["choice"]]["eligible"])
            self.assertFalse(options["share"]["eligible"])
            self.assertTrue(options["share"]["reasons"])

    def test_evidence_tracks_outcomes_and_discounts_repetition(self):
        _, start, kept, repeated, broken, quiet = encounters(
            *(meeting(cue) for cue in ("arrival", "invitation", "kept", "repeat", "broken", "quiet")))
        self.assertGreater(kept["mass"], start["mass"])
        self.assertGreater(kept["probability"], start["probability"])
        self.assertLess(broken["probability"], repeated["probability"])
        self.assertGreater(broken["caution"], repeated["caution"])
        for old, new in ((kept, repeated), (broken, quiet)):
            self.assertEqual(old["mass"], new["mass"])
            self.assertEqual(old["probability"], new["probability"])

    def test_input_is_closed_and_stop_blocks_encounters(self):
        arrival = meeting("arrival")
        for bad in ({"kind": "meeting", "cue": "invitation"},
                    meeting("invitation", 1), meeting("unknown"),
                    {**meeting("invitation"), "choice": "share"},
                    meeting("repeat"), meeting("arrival")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                run(scenario(arrival, bad))
        with self.assertRaises(ValueError):
            run(scenario(arrival, {"kind": "stop"}, meeting("invitation", True)))

    def test_restart_replay_and_matching_control(self):
        prefix = (meeting("arrival"), meeting("invitation"), meeting("kept"))
        journal = scenario(*prefix, {"kind": "restart"}, meeting("repeat"),
                           meeting("broken"), meeting("withdraw", True))
        original, expected = run(journal)
        _, checkpoint = run(scenario(*prefix))
        restored = json.loads(json.dumps(checkpoint))
        self.assertEqual((original, expected), run(journal, restored))
        self.assertEqual((original, expected), run(json.loads(json.dumps(journal))))
        compared, snapshot = compare(journal)
        self.assertEqual(snapshot, expected)
        for actual, control in zip(original["frames"][1:], compared["frames"][1:], strict=True):
            self.assertEqual(actual.get("meeting"), control.get("meeting"))
            self.assertIn("control", control)

    def test_future_learning_can_outweigh_immediate_curiosity(self):
        first, invitation = meeting("arrival"), meeting("invitation")
        full = encounters(first, invitation)[-1]
        low = encounters(first, {**invitation, "reserve": "limited"})[-1]
        now = encounters(first, {**invitation, "reserve": "limited", "future_value": 0})[-1]
        for key in ("mass", "probability", "curiosity", "caution", "invited"):
            self.assertEqual(full[key], low[key])
            self.assertEqual(low[key], now[key])
        self.assertEqual(full["choice"], low["full_charge"])
        self.assertEqual(full["choice"], "ask")
        self.assertEqual(low["low_curiosity"], "wait")
        self.assertEqual(low["choice"], "wait")
        self.assertTrue(low["can_observe_later"])
        self.assertEqual(now["choice"], low["immediate"])
        self.assertEqual(now["choice"], "ask")
        self.assertFalse(now["can_observe_later"])
        for bad in ({"reserve": "remote"}, {"future_value": True}, {"future_value": 101}):
            with self.assertRaises(ValueError):
                encounters(first, {**invitation, **bad})

    def test_example_discloses_once_and_only_with_both_grants(self):
        from cognitive_agent.meeting import DETAIL, opening
        journal = opening(True)
        frames = encounters(*journal["events"])
        self.assertEqual([f["choice"] for f in frames],
                         ["reflect", "ask", "ask", "reflect", "share", "reflect", "wait"])
        self.assertEqual(frames[0]["low_curiosity"], "wait")
        self.assertEqual(frames[1]["low_curiosity"], "wait")
        self.assertEqual(frames[4]["public"], DETAIL)
        self.assertIsNone(frames[-1]["public"])
        for f in frames:
            eligible = [o for o in f["options"] if o["eligible"]]
            self.assertEqual(f["choice"], max(eligible, key=lambda o: o["score"])["id"])
            self.assertTrue(all(o["score"] == sum(o["terms"].values()) for o in f["options"]))
            if f["choice"] == "share":
                self.assertTrue(f["invited"] and f["allowed"])

    def test_reader_access_changes_the_next_observation_after_restart(self):
        from cognitive_agent.loan import LESSON
        from cognitive_agent.meeting import opening

        def result(item, outcome):
            return {**meeting("result"), "item": item, "outcome": outcome, "allow_loan": True}

        lesson = meeting("lesson")
        prefix = opening()
        prefix["events"].extend([{**meeting("offer"), "allow_loan": True},
                                 result("record", "returned"), result("card", "returned")])
        before, saved = compare(prefix)
        self.assertEqual(before["frames"][-1]["meeting"]["pending"], "reader")
        for observed in ("returned", "late"):
            journal = scenario(*prefix["events"], result("reader", observed), lesson)
            run_result, snapshot = compare(journal, json.loads(json.dumps(saved)))
            self.assertEqual((run_result, snapshot), compare(journal))
            decision = run_result["frames"][-1]["meeting"]
            self.assertEqual(decision["choice"], "lesson")
            self.assertFalse(decision["lesson_ready"])
            self.assertIsNone(decision["public"])
            self.assertFalse(decision["invited"])
            self.assertEqual(LESSON in snapshot["state"]["beliefs"], observed == "returned")
            with self.assertRaises(ValueError):
                run(scenario(*journal["events"], lesson))
        for invalid in (lesson, result("card", "returned")):
            with self.assertRaises(ValueError):
                run(scenario(*prefix["events"], invalid))

    def test_retaining_the_reader_preserves_learning(self):
        from cognitive_agent.loan import LESSON
        result, snapshot = run(scenario(meeting("arrival"), {**meeting("offer"), "resources": "none"},
                                        meeting("lesson")))
        self.assertEqual(result["frames"][-1]["meeting"]["reader"], "retained")
        self.assertIn(LESSON, snapshot["state"]["beliefs"])
