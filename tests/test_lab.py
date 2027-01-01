import json
import threading
import unittest
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer

from cognitive_agent.lab import evaluate, PROFILE, GOALS, Handler, MAX_COMMANDS
from cognitive_agent.core import initial_state, observe, advance


def scenario(*commands):
    return {"version": 1, "commands": list(commands)}


class LabTests(unittest.TestCase):
    def test_real_reducer_and_replay(self):
        stimulus = {"kind": "stimulus", "novelty": 1, "relevance": 1}
        tick = {"kind": "tick", "seconds": 120}
        journal = scenario(stimulus, tick)
        result = evaluate(journal)
        s = observe(PROFILE, initial_state(PROFILE, 0, GOALS), {
            "id": "event-0", "entity_id": PROFILE.entity_id, "at": 0,
            "kind": "stimulus", "data": {"topic": "synthetic-claim", "novelty": 1, "relevance": 1}})
        self.assertEqual(result["state"], advance(PROFILE, s, 120))
        self.assertEqual(evaluate(json.loads(json.dumps(journal))), result)
        self.assertEqual(result["timeline"][0]["selected"], "routine")
        self.assertEqual(result["timeline"][1]["selected"], "investigate")

    def test_evidence_and_habituation(self):
        stimulus = {"kind": "stimulus", "novelty": 1, "relevance": 1}
        support = {"kind": "evidence", "mode": "correlated", "quality": 1}
        oppose = {"kind": "evidence", "mode": "oppose", "quality": 1}
        first = evaluate(scenario(stimulus, support))
        again = evaluate(scenario(stimulus, support, support))
        self.assertEqual(first["belief"], again["belief"])
        self.assertGreater(evaluate(scenario(stimulus, support, support, oppose))["belief"]["gap"], again["belief"]["gap"])
        one = evaluate(scenario(stimulus))["state"]["drives"]["curiosity"]
        two = evaluate(scenario(stimulus, stimulus))["state"]["drives"]["curiosity"]
        self.assertAlmostEqual(two-one, .09)

    def test_expectation_window_and_governance(self):
        expect = {"kind": "expect", "delay": 60, "window": 30, "confidence": .8, "desirability": 1, "importance": 1}
        tick = {"kind": "tick", "seconds": 60}
        outcome = {"kind": "resolve", "index": 0, "outcome": "fulfilled"}
        result = evaluate(scenario(expect, tick))
        self.assertEqual(result["selected"], "prepare")
        self.assertAlmostEqual(result["anticipation"]["expect-0"]["excitement"], .8)
        self.assertEqual(evaluate(scenario(expect, tick, outcome))["state"]["expectations"]["expect-0"]["status"], "fulfilled")
        self.assertEqual(evaluate(scenario(expect, {"kind": "tick", "seconds": 91}))["state"]["expectations"]["expect-0"]["status"], "expired")
        with self.assertRaises(ValueError):
            evaluate(scenario(expect, outcome))
        self.assertIsNone(evaluate(scenario(expect, tick, {"kind": "stop"}))["selected"])
        self.assertIsNone(evaluate(scenario(expect, tick, {"kind": "governance", "clear": False}))["selected"])

    def test_perturbation_and_decay(self):
        p = {"kind": "perturb", "channel": "interest", "value": 1}
        result = evaluate(scenario(p, {"kind": "tick", "seconds": 120}))
        self.assertEqual(result["state"]["affect"]["interest"], .5)
        self.assertEqual(result["timeline"][1]["label"], "Lab perturbation: interest")
        self.assertEqual(result["state"]["receipts"], {})

    def test_rejects_invalid_journals(self):
        for bad in [scenario({"kind": "tick", "seconds": -1}),
                    scenario({"kind": "stimulus", "novelty": 2, "relevance": 1}),
                    scenario({"kind": "perturb", "channel": "identity", "value": 1}),
                    scenario({"kind": "stop", "text": "private input"}),
                    scenario(*[{"kind": "stop"}]*(MAX_COMMANDS+1)),
                    {"version": True, "commands": []}]:
            with self.subTest(bad=str(bad)[:80]), self.assertRaises(ValueError):
                evaluate(bad)

    def test_http_assets_and_api(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_port}"
            try:
                for asset in ("/", "/style.css", "/app.js"):
                    with urlopen(base+asset) as response:
                        self.assertEqual(response.status, 200)
                req = Request(base+"/api/evaluate", json.dumps(scenario()).encode(), {"Content-Type": "application/json"})
                with urlopen(req) as response:
                    self.assertEqual(json.load(response)["selected"], "routine")
                bad = Request(base+"/api/evaluate", b'{}', {"Content-Type": "application/json"})
                with self.assertRaises(HTTPError) as exc:
                    urlopen(bad)
                self.assertEqual(exc.exception.code, 400)
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    unittest.main()
