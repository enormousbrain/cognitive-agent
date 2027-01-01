from copy import deepcopy
import json
import unittest

from cognitive_agent.core import canonical
from cognitive_agent.study import DAY, HOUR, INTERVAL, TOPICS, run, week
from cognitive_agent.study_api import compare


def see(topic="sky", signal="notice"):
    return {"kind": "encounter", "topic": topic, "signal": signal}


def wait(hours):
    return {"kind": "advance", "hours": hours}


def script(*events, **options):
    return {"version": 1, "reflection": True, "temperament": "balanced",
            "events": list(events), **options}


OPEN = (see(), wait(4), see(), wait(12))
FOCUS = {"kind": "probe", "question": "focus"}
SHARE = {"kind": "share", "topic": "sky"}


class StudyTests(unittest.TestCase):
    def test_experience_determines_private_goal_without_an_assignment(self):
        for key in TOPICS:
            result, snapshot = compare(week(key))
            f = result["frames"][7]
            self.assertEqual(f["selected"], "explore-" + key)
            self.assertEqual(f["control"], "routine")
            self.assertEqual(f["topics"][key]["origin"], [4, 6])
            self.assertGreater(f["goals"][0]["terms"]["information"], 0)
            self.assertEqual(result["profile"]["name"], "Lumen")
            self.assertIsNone(snapshot["state"]["active_goal_id"])
            self.assertTrue(all(0 <= t["interest"] <= 1 for row in result["frames"]
                                for t in row["topics"].values()))

    def test_no_reflection_control_preserves_evidence_clock_and_observations(self):
        experiment = week()
        a, first = compare(experiment)
        b, second = compare({**experiment, "reflection": False})
        self.assertEqual(a["episodes"], b["episodes"])
        self.assertEqual(a["turns"], b["turns"])
        for key in ("beliefs", "time", "drives", "affect", "expectations", "receipts"):
            self.assertEqual(first["state"][key], second["state"][key])
        self.assertFalse(b["reflections"])
        self.assertFalse(any(f["topics"]["sky"]["interest"] for f in b["frames"]))
        self.assertEqual([f["control"] for f in a["frames"]], [f["selected"] for f in b["frames"]])
        self.assertTrue(any(f["selected"] != f["control"] for f in a["frames"]))

    def test_quiet_time_produces_a_plan_without_new_observations(self):
        result, snapshot = run(script(*OPEN, wait(24), wait(24)))
        last = result["reflections"][-1]
        self.assertEqual(last["action"], "review")
        self.assertEqual(last["at"], 2 * DAY)
        self.assertGreater(last["score"], 0)
        self.assertEqual(last["plan"], "Look for an independent observation")
        self.assertEqual(result["frames"][-1]["topics"]["sky"]["plan"], last["plan"])
        self.assertEqual(len(snapshot["state"]["receipts"]), 2)
        self.assertFalse(snapshot["state"]["beliefs"])
        self.assertFalse(result["turns"])
        empty, _ = run(script(wait(168)))
        self.assertFalse(empty["reflections"])

    def test_one_activity_per_boundary_and_no_burst_farming(self):
        result, _ = run(script(*([see()] * 20), wait(48)))
        self.assertEqual(len(result["reflections"]), 1)
        self.assertEqual(result["frames"][-1]["topics"]["sky"]["status"], "interested")
        result, _ = run(script(*[see(k) for k in TOPICS], wait(48)))
        times = [r["at"] for r in result["reflections"]]
        self.assertEqual(times, [INTERVAL, 2 * INTERVAL, 3 * INTERVAL])

    def test_clock_partitioning_and_stop(self):
        coarse, _ = run(script(*OPEN, wait(48)))
        fine, _ = run(script(*OPEN, *[wait(1) for _ in range(48)]))
        self.assertEqual(coarse["reflections"], fine["reflections"])
        self.assertEqual(coarse["frames"][-1]["topics"], fine["frames"][-1]["topics"])
        stop = {"kind": "stop"}
        stopped, _ = run(script(*OPEN, stop, wait(48), {"kind": "restart"},
                                {"kind": "resume"}, wait(12)))
        f = stopped["frames"][-3]
        self.assertTrue(f["stopped"])
        self.assertIsNone(f["selected"])
        self.assertEqual(f["reflections"], 2)
        self.assertTrue(all(not g["eligible"] for g in f["goals"]))
        self.assertEqual(stopped["reflections"][-1]["at"], f["time"] + INTERVAL)
        for event in (see(), SHARE, FOCUS, {"kind": "swap"}):
            with self.assertRaises(ValueError):
                run(script(*OPEN, stop, event))

    def test_independent_evidence_settles_and_conflict_reopens(self):
        supports = [see(signal="support")] * 6
        events = (*OPEN, SHARE, *supports, see(signal="repeat"), wait(12),
                  see(signal="challenge"), wait(12), FOCUS)
        result, _ = compare(script(*events))
        before_repeat, repeated, settled, challenged, reopened, reply = result["frames"][-6:]
        self.assertEqual(before_repeat["topics"], repeated["topics"])
        self.assertEqual(settled["topics"]["sky"]["mass"], 6)
        self.assertEqual(settled["topics"]["sky"]["status"], "settled")
        self.assertNotIn("explore-sky", [g["id"] for g in settled["goals"]])
        self.assertGreater(challenged["topics"]["sky"]["gap"], settled["topics"]["sky"]["gap"])
        self.assertEqual(reopened["topics"]["sky"]["status"], "open")
        self.assertEqual(result["reflections"][-1]["action"], "reopened")
        self.assertIsNone(reply["shared"])
        self.assertNotIn("Astronomy", result["turns"][-1]["reply"])

    def test_fading_retires_the_goal_and_withdraws_sharing(self):
        result, snapshot = run(script(*OPEN, SHARE, wait(168), wait(48)))
        self.assertEqual(result["reflections"][-1]["action"], "faded")
        self.assertIsNone(result["frames"][-1]["shared"])
        self.assertEqual(set(snapshot["state"]["goals"]), {"routine"})

    def test_temperament_changes_threshold_crossing(self):
        reserved, _ = run({**week(), "temperament": "reserved"})
        balanced, _ = run(week())
        self.assertEqual(reserved["episodes"], balanced["episodes"])
        self.assertEqual(reserved["frames"][-1]["topics"]["sky"]["status"], "interested")
        self.assertEqual(balanced["frames"][-1]["topics"]["sky"]["status"], "open")

    def test_disclosure_is_scoped_reversible_and_independent_of_voice(self):
        result, _ = compare(script(*OPEN, FOCUS, SHARE, {"kind": "restart"}, {"kind": "swap"},
                                   FOCUS, {"kind": "share", "topic": None}, FOCUS))
        first, shared, withdrawn = result["turns"]
        self.assertNotIn("Astronomy", first["reply"])
        self.assertIn("Astronomy", shared["reply"])
        self.assertNotIn("star", shared["reply"])
        self.assertNotIn("Astronomy", withdrawn["reply"])
        self.assertTrue(all(t["correct"] for t in result["turns"]))
        with self.assertRaises(ValueError):
            run(script(see(), SHARE))

    def test_anticipation_expiry_and_explicit_outcomes(self):
        start = {"kind": "book", "hours": 24}
        result, _ = run(script(start, wait(12), wait(12), wait(3)))
        _, booked, middle, due, expired = result["frames"]
        self.assertEqual(booked["anticipation"]["excitement"], 0)
        self.assertLess(middle["anticipation"]["excitement"], due["anticipation"]["excitement"])
        self.assertEqual(due["selected"], "prepare")
        self.assertEqual(expired["visit"]["status"], "expired")
        self.assertNotIn("prediction_error", expired["visit"])
        for verdict in ("fulfilled", "contradicted", "cancelled"):
            outcome = {"kind": "outcome", "outcome": verdict}
            result, snapshot = run(script(start, wait(24), outcome))
            self.assertEqual(result["frames"][-1]["visit"]["status"], verdict)
            self.assertNotIn("prepare", snapshot["state"]["goals"])
            self.assertIsNone(result["frames"][-1]["anticipation"])
            if verdict != "cancelled":
                with self.assertRaises(ValueError):
                    run(script(start, outcome))

    def test_restart_and_swap_keep_identity_and_promise_after_history_eviction(self):
        result, _ = run(week())
        before, after = result["frames"][30:32]
        self.assertEqual(after["restores"], 1)
        for key in ("topics", "goals", "signals", "visit", "selected"):
            self.assertEqual(before[key], after[key])
        identity, promise, resolved = result["turns"][-3:]
        self.assertEqual(identity["style"], "warm")
        self.assertIn("Lumen", identity["reply"])
        self.assertEqual(promise["history_size"], 6)
        self.assertTrue(all(t["question"] != "promise" for t in result["turns"][-8:-2]))
        self.assertIn("Day 7 at 08:00:00", promise["reply"])
        self.assertIn("pending", promise["reply"])
        self.assertIn("fulfilled", resolved["reply"])

    def test_replay_and_prefix_verification(self):
        scenario = week()
        original = deepcopy(scenario)
        result, snapshot = compare(scenario)
        self.assertEqual(result["frames"][-1]["time"], 6 * DAY + 12 * HOUR)
        self.assertEqual(scenario, original)
        self.assertEqual((result, snapshot), compare(json.loads(canonical(original))))
        _, prefix = run({**scenario, "events": scenario["events"][:15]})
        self.assertEqual((result, snapshot), compare(scenario, json.loads(canonical(prefix))))
        prefix["state"]["study"]["topics"]["sky"]["interest"] = .01
        with self.assertRaises(ValueError):
            run(scenario, prefix)

    def test_closed_journal_and_clock_bounds(self):
        for event in ({"kind": "goal"}, {"kind": "probe", "question": "private"},
                      {"kind": "encounter", "topic": "sky", "signal": "notice", "priority": 1},
                      see("unlisted"), see(signal="repeat"), wait(-1), wait(169), wait(True), None):
            with self.assertRaises(ValueError):
                run(script(event))
        for scenario in (script(version=True), script(reflection=1), script(temperament=[]),
                         script(*[wait(168)] * 5), script(*[wait(1)] * 121)):
            with self.assertRaises(ValueError):
                run(scenario)
