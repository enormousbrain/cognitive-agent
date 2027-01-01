"""Real signals go through the same deterministic lab operation as the example."""
import copy
import json
import unittest

from cognitive_agent.rehearsal import (FEEDBACK_DAY, REFERENCE, Practice, evaluate,
                                       fit, intention, presentation)


def replay(history="different", listener="none", bank=None):
    return evaluate(dict(op="rehearsal", version=1, history=history, listener=listener,
                         measurements={} if bank is None else bank))


def private(day):
    return [e["personal"] for e in day["entities"]]


class RehearsalTests(unittest.TestCase):
    def test_different_experiences_same_start_with_same_and_swapped_controls(self):
        different, same, swap = (replay(history)["days"] for history in ("different", "same", "swap"))
        self.assertEqual(len(different), 31)
        for i, (d, m, s) in enumerate(zip(different, same, swap, strict=True)):
            self.assertEqual(d["day"], i)
            self.assertEqual(private(d), private(s)[::-1])
            self.assertEqual(private(m), [private(d)[0]] * 2)
            self.assertEqual([e["public"] for e in d["entities"]], [p["preferred"] for p in private(d)])
        self.assertEqual(*private(different[0]))
        self.assertEqual([p["preferred"] for p in private(different[-1])], ["Giant-down", "Moth-up"])
        self.assertTrue(all(p["action"] == "rest" for p in private(different[-1])))
        self.assertEqual([p["last"] for p in private(different[-1])],
                         [p["last"] for p in private(different[-2])])

    def test_listener_changes_only_the_public_performance(self):
        alone = replay()["days"]
        for listener in ("Velvet", "Moth", "Giant"):
            company = replay(listener=listener)["days"]
            self.assertEqual(alone[:FEEDBACK_DAY], company[:FEEDBACK_DAY])
            self.assertEqual(list(map(private, alone)), list(map(private, company)))
        a, b = replay(listener="Velvet")["days"][-1]["entities"]
        self.assertEqual(a["public"], a["personal"]["preferred"])
        self.assertNotEqual(b["public"], b["personal"]["preferred"])
        for e in (a, b):
            before = copy.deepcopy(e)
            for choice in ("none", "Moth", "Giant", "Velvet") * 3:
                presentation(e["personal"], choice)
            self.assertEqual(e, before)

    def test_failed_correction_is_learned_once_and_unheard_takes_are_hidden(self):
        bad = copy.deepcopy(REFERENCE)
        bad["Moth-up"]["finalChange"] = -8
        a = replay(bank=REFERENCE)["days"]
        b = replay(bank=bad)["days"]
        self.assertEqual(a[:4], b[:4])
        after = private(b[4])[1]
        self.assertEqual(after["action"], "reject")
        self.assertGreater(after["last"]["predicted"], after["last"]["measured"])
        self.assertNotEqual(private(a[-1])[1]["preferred"], private(b[-1])[1]["preferred"])
        self.assertFalse(any(private(d)[1]["action"] == "reject" for d in b[5:]))
        self.assertEqual(replay(bank=bad)["days"], b)

    def test_no_acoustic_difference_gives_no_reason_to_change_presets(self):
        flat = {name: REFERENCE["Velvet"] for name in REFERENCE}
        for d in replay(bank=flat)["days"]:
            self.assertTrue(all(p["preferred"] == "Velvet" for p in private(d)))

    def test_two_stable_evaluations_and_a_bounded_objective(self):
        p = Practice()
        goal = intention(.72, REFERENCE["Velvet"])
        self.assertEqual(p.reflect(1, goal, REFERENCE), "try")
        self.assertEqual(p.reflect(1, goal, REFERENCE), "rest")
        self.assertEqual(p.preferred, "Velvet")
        self.assertEqual(p.reflect(2, goal, REFERENCE), "adopt")
        self.assertEqual(p.preferred, "Moth")
        for m in REFERENCE.values():
            self.assertTrue(0 <= fit(goal, m) <= 1)
        self.assertEqual(fit(goal, goal), 1)

    def test_all_or_nothing_measurements_and_closed_input(self):
        self.assertEqual(replay()["source"], "example")
        result = replay(bank=json.loads(json.dumps(REFERENCE)))
        self.assertEqual(result["source"], "measured")
        self.assertEqual(result["days"], replay()["days"])
        self.assertEqual(len(result["recipes"]), 9)
        for k, v in (("durationMs", True), ("medianHz", float("nan")), ("range", 5.2),
                     ("voiced", .05), ("pauseMs", 2000), ("brightness", float("inf")),
                     ("finalChange", -15), ("wave", [0]), ("words", "private")):
            with self.subTest(k=k), self.assertRaises(ValueError):
                replay(bank={**REFERENCE, "Velvet": {**REFERENCE["Velvet"], k:v}})
        for invalid in ({"bank":{"Velvet":REFERENCE["Velvet"]}}, {"bank":[]}, {"listener":"set"},
                        {"bank":{**REFERENCE, "Pip":{}}}, {"history":"upload"}, {"listener":{}}):
            with self.assertRaises(ValueError):
                replay(**invalid)
