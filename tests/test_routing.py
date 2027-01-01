import json
import unittest

from cognitive_agent.core import Governance, Profile, Goal, initial_state
from cognitive_agent.lab import evaluate
from cognitive_agent.routing import Need, FacultySpec, RoutingPolicy, SYNTHETIC_FACULTIES, recommend


def scenario(*commands):
    return {"version": 1, "commands": list(commands)}


def request(**overrides):
    return {"kind": "route_request", "task": "reasoning", "complexity": .3,
            "urgency": .3, "private": False, "budget": .5,
            "deadline_ms": 3000, "remote_allowed": True, **overrides}


class RoutingTests(unittest.TestCase):
    def selected(self, *commands):
        return evaluate(scenario(*commands))["routing"]["recommendation"]["selected"]

    def test_complexity_latency_and_privacy(self):
        self.assertEqual(self.selected(request()), "fast-local")
        deep = request(complexity=1, urgency=0, deadline_ms=10000)
        self.assertEqual(self.selected(deep), "deep-remote")
        self.assertEqual(self.selected({**deep, "private": True}), "deep-local")
        self.assertEqual(self.selected({**deep, "remote_allowed": False}), "deep-local")
        self.assertEqual(self.selected({**deep, "urgency": 1, "deadline_ms": 300}), "fast-local")
        self.assertIsNone(self.selected({**deep, "deadline_ms": 10}))
        self.assertIsNone(self.selected({**deep, "budget": 0}))

    def test_non_llm_faculties(self):
        for task, expected in (("retrieval", "memory-local"), ("perception", "vision-local"),
                               ("expression", "voice-local")):
            self.assertEqual(self.selected(request(task=task)), expected)

    def test_gates_and_no_state_mutation(self):
        baseline = evaluate(scenario())
        result = evaluate(scenario(request()))
        self.assertEqual(baseline["state"], result["state"])
        self.assertEqual(baseline["rank"], result["rank"])
        for gate in ({"kind": "stop"}, {"kind": "governance", "clear": False}):
            rec = evaluate(scenario(request(), gate))["routing"]["recommendation"]
            self.assertIsNone(rec["selected"])
            self.assertTrue(all(not r["eligible"] for r in rec["candidates"]))
        state = initial_state(Profile("id", "Test"), 0, [Goal("task", "routine", .5)])
        gov = Governance(frozenset({"routine"}), False, True, True, True)
        policy = RoutingPolicy(frozenset(), True, 1)
        rec = recommend(state, gov, Need(), SYNTHETIC_FACULTIES, policy)
        self.assertIsNone(rec["selected"])
        self.assertTrue(all("faculty_not_granted" in r["reasons"] for r in rec["candidates"]))
        rec = recommend(state, gov, Need(budget=1), SYNTHETIC_FACULTIES,
                        RoutingPolicy(frozenset({"deep-remote"}), True, .1))
        self.assertIsNone(rec["selected"])
        remote = next(r for r in rec["candidates"] if r["id"] == "deep-remote")
        self.assertIn("budget", remote["reasons"])

    def test_kernel_signals_and_replay(self):
        commands = [request(), {"kind": "stimulus", "novelty": 1, "relevance": 1}]
        result = evaluate(scenario(*commands))
        self.assertEqual(result["routing"]["recommendation"]["goal"], "investigate")
        initial = evaluate(scenario(request()))["routing"]["recommendation"]
        after = result["routing"]["recommendation"]
        def terms(rec):
            return next(r["terms"] for r in rec["candidates"] if r["id"] == "fast-local")
        self.assertGreater(terms(after)["capacity"], terms(initial)["capacity"])
        low = evaluate(scenario(*commands, {"kind": "perturb", "channel": "energy", "value": 0}))
        self.assertLess(terms(low["routing"]["recommendation"])["energy"], terms(after)["energy"])
        self.assertEqual(evaluate(json.loads(json.dumps(scenario(*commands)))), result)
        self.assertEqual(evaluate(result["redacted_scenario"]), result)

    def test_anticipation_can_raise_urgency(self):
        expect = {"kind": "expect", "delay": 60, "window": 30,
                  "confidence": .8, "desirability": 1, "importance": 1}
        result = evaluate(scenario(request(urgency=0), expect, {"kind": "tick", "seconds": 60}))
        rec = result["routing"]["recommendation"]
        self.assertEqual(rec["goal"], "prepare")
        self.assertAlmostEqual(rec["effective_urgency"], .8)

    def test_stable_tie_and_validation(self):
        state = initial_state(Profile("id", "Test"), 0, [Goal("task", "routine", .5)])
        gov = Governance(frozenset({"routine"}), False, True, True, True)
        specs = [FacultySpec(k, "model", frozenset({"conversation"}), True, .5, .8, 100, .05, .1)
                 for k in ("b", "a")]
        policy = RoutingPolicy(frozenset({"a", "b"}), False, .1)
        self.assertEqual(recommend(state, gov, Need(), specs, policy)["selected"], "a")
        with self.assertRaises(ValueError):
            recommend(state, gov, Need(), [specs[0], specs[0]], policy)
        for bad in (request(complexity=1.1), request(urgency=float("nan")), request(deadline_ms=0),
                    request(task="delete"), request(remote_allowed=1), request(extra="invalid")):
            with self.assertRaises(ValueError):
                evaluate(scenario(bad))


if __name__ == "__main__":
    unittest.main()
