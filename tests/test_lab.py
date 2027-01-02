import json
import threading
import unittest
from unittest.mock import patch
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer

from cognitive_agent.lab import evaluate, decision_frame, decision_record, PROFILE, GOALS, Handler, MAX_COMMANDS
from cognitive_agent.core import initial_state, observe, advance, Goal, Governance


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

    def test_decision_explains_actual_rank_change(self):
        stimulus = {"kind": "stimulus", "novelty": 1, "relevance": 1}
        initial = evaluate(scenario())
        result = evaluate(scenario(stimulus))
        d = result["decision"]
        self.assertIsNone(initial["decision"]["previous"])
        self.assertEqual(d["previous"], initial["decision"]["current"])
        self.assertEqual(d["current"]["rank"], result["rank"])
        self.assertEqual(d["command"], stimulus)
        self.assertEqual(d["previous"]["selected"], "routine")
        self.assertEqual(d["selection"]["winner"], "investigate")
        for g in d["goals"]:
            self.assertAlmostEqual(sum(t["delta"] for t in g["terms"].values()), g["after"] - g["before"])
        eligible = [r for r in result["rank"] if r["eligible"]]
        self.assertAlmostEqual(d["selection"]["margin"], eligible[0]["score"] - eligible[1]["score"])

    def test_decision_records_gate_and_replay_without_revision_change(self):
        stimulus = {"kind": "stimulus", "novelty": 1, "relevance": 1}
        gate = {"kind": "governance", "clear": False}
        before = evaluate(scenario(stimulus))
        result = evaluate(scenario(stimulus, gate))
        d = result["decision"]
        self.assertEqual(d["previous"], before["decision"]["current"])
        self.assertEqual(d["previous"]["revision"], d["current"]["revision"])
        self.assertEqual(d["selection"]["rule"], "all_goals_blocked")
        self.assertIsNone(d["selection"]["winner"])
        self.assertEqual(d["step"], 2)
        for g in d["goals"]:
            self.assertTrue(g["eligible_before"])
            self.assertFalse(g["eligible_after"])
            self.assertEqual(g["reasons_after"], ["safety"])
            self.assertAlmostEqual(g["before"], g["after"])
        resumed = evaluate(scenario(stimulus, gate, {"kind": "governance", "clear": True}))
        self.assertEqual(resumed["decision"]["previous"], d["current"])
        self.assertEqual(resumed["decision"]["selection"]["winner"], "investigate")
        self.assertEqual(evaluate(json.loads(json.dumps(scenario(stimulus, gate)))), result)

    def test_decision_clock_outcome_and_completed_goals(self):
        expectation = {"kind": "expect", "delay": 10, "window": 5,
                       "confidence": .8, "desirability": 1, "importance": 1}
        result = evaluate(scenario(expectation, {"kind": "tick", "seconds": 10}, {"kind": "tick", "seconds": 6}))
        d = result["decision"]
        self.assertEqual(d["previous"]["expectations"]["expect-0"], "pending")
        self.assertEqual(d["current"]["expectations"]["expect-0"], "expired")
        self.assertIn("expect-0", d["previous"]["anticipation"])
        self.assertEqual(d["current"]["anticipation"], {})
        completed = evaluate(scenario(*[{"kind": "progress", "goal_id": g.id, "progress": 1} for g in GOALS]))
        self.assertEqual(completed["decision"]["selection"]["rule"], "all_goals_blocked")
        self.assertIsNone(completed["decision"]["selection"]["margin"])

    def test_decision_stable_tie_and_nonpositive_threshold(self):
        gov = Governance(frozenset({"routine"}), False, True, True, True)
        s = initial_state(PROFILE, 0, [Goal("b", "routine", .4), Goal("a", "routine", .4)])
        tie = decision_record(None, decision_frame(s, gov), None, 0)["selection"]
        self.assertEqual(tie["winner"], "a")
        self.assertTrue(tie["tie_break"])
        self.assertEqual(tie["margin"], 0)
        s = initial_state(PROFILE, 0, [Goal("zero", "routine", 0)])
        zero = decision_record(None, decision_frame(s, gov), None, 0)["selection"]
        self.assertEqual(zero["rule"], "no_positive_eligible_score")
        self.assertIsNone(zero["winner"])

    def lab_server(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, args=(.01,), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_port}"

    def test_http_assets_and_api(self):
        base = self.lab_server()
        for asset in ("/", "/style.css", "/app.js", "/talk"):
            with urlopen(base+asset) as response:
                self.assertEqual(response.status, 200)
                if asset in ("/", "/talk"):
                    self.assertIn(b'href="/studio"', response.read())
        req = Request(base+"/api/evaluate", json.dumps(scenario()).encode(), {"Content-Type": "application/json"})
        with urlopen(req) as response:
            self.assertEqual(json.load(response)["selected"], "routine")
        bad = Request(base+"/api/evaluate", b'{}', {"Content-Type": "application/json"})
        with self.assertRaises(HTTPError) as exc:
            urlopen(bad)
        self.assertEqual(exc.exception.code, 400)

    def test_private_registry_routes(self):
        base = self.lab_server()
        for route, mime in (("/private#entities", "text/html"), ("/registry.css", "text/css"),
                            ("/registry.mjs", "application/javascript")):
            with urlopen(base + route) as response:
                self.assertEqual(response.headers.get_content_type(), mime)
                self.assertIn("no-store", response.headers["Cache-Control"])
                self.assertTrue(response.read())
        with self.assertRaises(HTTPError) as exc:
            urlopen(base + "/registry.py")
        self.assertEqual(exc.exception.code, 404)

    def test_private_voice_assets_and_worker_policy(self):
        base = self.lab_server()
        with urlopen(base + "/private") as response:
            self.assertIn("worker-src 'self';", response.headers["Content-Security-Policy"])
        for name in ("development", "tap", "analysis", "worklet"):
            with urlopen(base + f"/voice-{name}.mjs") as response:
                self.assertEqual(response.headers.get_content_type(), "application/javascript")
                self.assertIn("no-store", response.headers["Cache-Control"])
                policy = response.headers["Content-Security-Policy"]
                self.assertIn("script-src 'self';", policy)
                if name == "analysis":
                    self.assertIn("connect-src 'none'", policy)
                self.assertTrue(response.read())
        for path in ("/voice_memory.py", "/voice.json", "/voice.wav"):
            with self.assertRaises(HTTPError) as exc:
                urlopen(base + path)
            self.assertEqual(exc.exception.code, 404)

    def test_studio_assets_and_stateless_replay(self):
        base = self.lab_server()
        for asset, mime in (("/studio", "text/html"), ("/studio.css", "text/css"),
                            ("/studio.mjs", "application/javascript"), ("/becoming.css", "text/css"),
                            ("/stays.mjs", "application/javascript"), ("/stays.css", "text/css"),
                            ("/becoming.mjs", "application/javascript"),
                            ("/becoming-audio.mjs", "application/javascript"),
                            ("/rehearsal.css", "text/css"), ("/rehearsal.mjs", "application/javascript"),
                            ("/rehearsal-worker.mjs", "application/javascript"),
                            ("/rehearsal-render.mjs", "application/javascript"),
                            ("/rehearsal-ear.mjs", "application/javascript")):
            with urlopen(base+asset) as response:
                self.assertEqual(response.headers.get_content_type(), mime)
                self.assertIn("no-store", response.headers["Cache-Control"])
                policy = response.headers["Content-Security-Policy"]
                wasm = asset in ("/studio", "/rehearsal-worker.mjs")
                scripts = "script-src 'self' 'wasm-unsafe-eval';" if wasm else "script-src 'self';"
                self.assertIn(scripts, policy)
                self.assertIn("connect-src 'self';", policy)
                self.assertIn("frame-ancestors 'none'", policy)
                if asset == "/studio":
                    self.assertEqual(response.headers["Permissions-Policy"], "microphone=()")
                    self.assertIn("worker-src 'self';", policy)
                self.assertTrue(response.read())
        for path in ("/becoming.py", "/becoming.json", "/organism/becoming.mjs", "/rehearsal.py", "/rehearsal.wav"):
            with self.assertRaises(HTTPError) as exc:
                urlopen(base+path)
            self.assertEqual(exc.exception.code, 404)

        def replay(origin=base, **changes):
            trial = {"op": "studio", "version": 1, "events": [], **changes}
            request = Request(base+"/api/lumen", json.dumps(trial).encode(),
                              {"Content-Type": "application/json", "Origin": origin})
            with urlopen(request) as response:
                self.assertEqual(response.headers.get_content_type(), "application/json")
                return json.load(response)

        with patch("cognitive_agent.lab.talk.respond") as talk, patch("sqlite3.connect") as database:
            result = replay()
            self.assertEqual(result["frames"][0]["at"], 0)
            self.assertEqual(len(result["frames"][0]["entities"]), 2)
            self.assertEqual(replay(events=[["time", 60]])["frames"][-1]["at"], 60)
            events = result["presets"]["becoming"]
            self.assertEqual(sum(event[0] == "day" for event in events), 30)
            self.assertEqual(len(replay(events=events)["frames"]), len(events) + 1)
            self.assertEqual(replay(), result)
            for extra, status in (({"events": None}, 400), ({"model": "mock"}, 400),
                                  ({"voice": "Moth"}, 400),
                                  ({"events": [["day", {"preset": "Moth"}, "robot"]]}, 400),
                                  ({"origin": "https://elsewhere.invalid"}, 403)):
                with self.subTest(extra=extra):
                    with self.assertRaises(HTTPError) as exc:
                        replay(**extra)
                    self.assertEqual(exc.exception.code, status)
            talk.assert_not_called()
            database.assert_not_called()

    def test_stays_replays_the_story_without_external_services(self):
        base = self.lab_server()
        trial = dict(op="stays", paths="different", story="stage", days=3, quiet=False)
        req = Request(base + "/api/lumen", json.dumps(trial).encode(),
                      {"Content-Type": "application/json", "Origin": base})
        with patch("cognitive_agent.lab.talk.respond") as talk, patch("sqlite3.connect") as database:
            with urlopen(req) as response:
                sol, nova = json.load(response)["entities"]
            self.assertIn("robot", sol["decision"]["question"])
            self.assertIn("guitar", nova["decision"]["question"])
            talk.assert_not_called()
            database.assert_not_called()

    def test_rehearsal_routes_only_synthetic_requests(self):
        base = self.lab_server()
        trial = dict(op="rehearsal", version=1, history="different", listener="none", measurements={})

        def post(origin=base, **updates):
            req = Request(base+"/api/lumen", json.dumps({**trial, **updates}).encode(),
                          {"Content-Type": "application/json", "Origin": origin})
            with urlopen(req) as response:
                self.assertIn("no-store", response.headers["Cache-Control"])
                return json.load(response)

        with patch("cognitive_agent.lab.talk.respond") as talk, patch("sqlite3.connect") as database:
            self.assertTrue(post()["recipes"])
            for extra, status in (({"audio": [0]}, 400), ({"measurements": {"pcm": [0]}}, 400),
                                  ({"transcript": "synthetic"}, 400), ({"model": "mock"}, 400),
                                  ({"origin": "https://elsewhere.invalid"}, 403)):
                with self.subTest(extra=extra), self.assertRaises(HTTPError) as exc:
                    post(**extra)
                self.assertEqual(exc.exception.code, status)
            talk.assert_not_called()
            database.assert_not_called()


if __name__ == "__main__":
    unittest.main()
