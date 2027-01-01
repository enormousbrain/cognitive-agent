import dataclasses
import json
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
import tempfile
import unittest
from pathlib import Path

from cognitive_agent import (
    Profile, Goal, Governance, Runtime, Conflict, UnknownEntity,
    initial_state, observe, advance, rank, belief_metrics, anticipation,
)


class Clock:
    now = 0

    def __call__(self):
        return self.now


def event(id, kind, data, at=0, entity_id="sample"):
    return dict(id=id, entity_id=entity_id, at=at, kind=kind, data=data)


def evidence(id, group, supports=True, at=0, source=None, quality=1):
    return event(id, "evidence", dict(topic="sample-claim", source=source or group,
                 group=group, supports=supports, quality=quality), at)


def expectation(id="expectation"):
    return event("create-"+id, "expect", dict(id=id, prediction="test result",
                 start=100, end=120, confidence=.75, desirability=.9,
                 importance=1, goal_id="prepare"))


ALLOW = Governance(frozenset({"investigate", "routine", "prepare"}),
                   safety_clear=True, privacy_clear=True, wellbeing_clear=True)
GOALS = (Goal("routine", "routine", .35),
         Goal("investigate", "investigate", .15, "sample-claim"),
         Goal("prepare", "prepare", .22))


class CoreTest(unittest.TestCase):
    def setUp(self):
        self.profile = Profile("sample", "Sample", curiosity=.65)
        self.s = initial_state(self.profile, 0, GOALS)

    def apply(self, e):
        self.s = observe(self.profile, self.s, e)

    def metrics(self):
        return belief_metrics(self.s["beliefs"]["sample-claim"])

    def test_identity_frozen(self):
        with self.assertRaises(dataclasses.FrozenInstanceError):
            self.profile.name = "new name"
        with self.assertRaises(ValueError):
            self.apply(event("rename", "rename", {"name": "new name"}))

    def test_pure_and_idempotent(self):
        before = json.dumps(self.s, sort_keys=True)
        e = evidence("one", "sensor")
        updated = observe(self.profile, self.s, e)
        self.assertEqual(before, json.dumps(self.s, sort_keys=True))
        self.assertEqual(updated, observe(self.profile, updated, e))
        with self.assertRaises(ValueError):
            observe(self.profile, updated, evidence("one", "changed"))

    def test_evidence_independence_and_contradiction(self):
        self.apply(evidence("one", "sensor"))
        first = self.metrics()
        self.apply(evidence("two", "sensor", source="mirror"))
        self.assertEqual(first, self.metrics())
        with self.assertRaises(ValueError):
            self.apply(evidence("relabel", "different", source="mirror"))
        for i in range(3, 12):
            self.apply(evidence(str(i), str(i)))
        strong = self.metrics()
        self.assertGreater(strong["probability"], first["probability"])
        self.assertGreater(strong["mass"], first["mass"])
        self.assertLess(strong["gap"], first["gap"])
        self.apply(evidence("contradiction", "other", False))
        contradicted = self.metrics()
        self.assertLess(contradicted["probability"], strong["probability"])
        self.assertGreater(contradicted["gap"], strong["gap"])

    def test_group_mass_bounded_even_with_conflict(self):
        self.apply(evidence("a", "same"))
        self.apply(evidence("b", "same", False))
        self.assertEqual(self.metrics()["mass"], 1)
        self.assertEqual(self.metrics()["probability"], .5)

    def test_information_priority_decreases_as_learning_accumulates(self):
        self.assertEqual(rank(self.s, ALLOW)[0]["goal_id"], "investigate")
        for i in range(35):
            self.apply(evidence(str(i), str(i)))
        self.assertEqual(rank(self.s, ALLOW)[0]["goal_id"], "routine")

    def test_profile_changes_initial_priority(self):
        low = Profile("sample", "Sample", curiosity=.1)
        self.assertEqual(rank(initial_state(low, 0, GOALS), ALLOW)[0]["goal_id"], "routine")

    def test_anticipation_and_resolution(self):
        self.apply(expectation())
        self.assertEqual(anticipation(self.s)["expectation"]["excitement"], 0)
        self.s = advance(self.profile, self.s, 100)
        self.assertGreater(anticipation(self.s)["expectation"]["excitement"], .5)
        self.assertEqual(rank(self.s, ALLOW)[0]["goal_id"], "prepare")
        resolved = event("res", "resolve", {"id":"expectation","outcome":"fulfilled"}, 120)
        self.apply(resolved)
        self.assertAlmostEqual(self.s["expectations"]["expectation"]["prediction_error"], .25)
        self.assertEqual(self.s, observe(self.profile, self.s, resolved))
        with self.assertRaises(ValueError):
            self.apply(event("res2", "resolve", {"id":"expectation","outcome":"fulfilled"}, 120))

    def test_expiry_with_no_coverage_not_evidence(self):
        self.apply(expectation())
        self.s = advance(self.profile, self.s, 121)
        self.assertEqual(self.s["expectations"]["expectation"]["status"], "expired")
        self.assertEqual(self.s["beliefs"], {})
        self.assertEqual(anticipation(self.s), {})

    def test_cancel_and_contradicted_distinct(self):
        self.apply(expectation())
        self.apply(expectation("second"))
        self.apply(event("cancel", "resolve", {"id":"expectation","outcome":"cancelled"}, 2))
        self.apply(event("miss", "resolve", {"id":"second","outcome":"contradicted","covered":True}, 100))
        self.assertEqual(self.s["expectations"]["expectation"]["status"], "cancelled")
        self.assertEqual(self.s["expectations"]["second"]["prediction_error"], -.75)

    def test_negative_expectation_needs_explicit_coverage(self):
        self.apply(expectation())
        at = advance(self.profile, self.s, 100)
        for covered in (None, False, 1):
            data = {"id":"expectation","outcome":"contradicted"}
            if covered is not None:
                data["covered"] = covered
            with self.assertRaises(ValueError):
                observe(self.profile, at, event("miss", "resolve", data, 100))
        verified = observe(self.profile, at, event("checked", "resolve",
                           {"id":"expectation","outcome":"contradicted","covered":True}, 100))
        self.assertTrue(verified["expectations"]["expectation"]["covered"])
        self.assertEqual(verified["beliefs"], {})

    def test_novelty_is_topic_specific_and_habituates(self):
        s = initial_state(self.profile, 0, (
            Goal("alpha", "investigate", .15, "alpha"),
            Goal("beta", "investigate", .15, "beta"),
        ))
        self.assertEqual(rank(s, ALLOW)[0]["goal_id"], "alpha")
        data = {"topic":"beta", "novelty":1, "relevance":1}
        once = observe(self.profile, s, event("novel", "stimulus", data))
        self.assertEqual(rank(once, ALLOW)[0]["goal_id"], "beta")
        twice = observe(self.profile, once, event("repeat", "stimulus", data))
        self.assertEqual(once["topics"]["beta"]["salience"], twice["topics"]["beta"]["salience"])
        self.assertLess(twice["affect"]["interest"] - once["affect"]["interest"],
                        once["affect"]["interest"] - s["affect"]["interest"])
        self.assertAlmostEqual(advance(self.profile, twice, 120)["topics"]["beta"]["salience"], .4)
        # Topic salience is deterministic across differently sized clock steps.
        direct = advance(self.profile, twice, 240)
        stepped = advance(self.profile, advance(self.profile, twice, 120), 240)
        self.assertEqual(direct["topics"], stepped["topics"])

    def test_active_goal_switch_cost_and_stop_latch(self):
        self.apply(event("start", "goal_started", {"goal_id":"routine"}))
        rows = {r["goal_id"]:r for r in rank(self.s, ALLOW)}
        self.assertEqual(rows["routine"]["components"]["switching"], 0)
        self.assertEqual(rows["investigate"]["components"]["switching"], -.08)
        self.apply(event("stop", "stop", {}))
        self.assertTrue(self.s["stopped"])
        self.assertIsNone(self.s["active_goal_id"])
        self.assertFalse(any(r["eligible"] for r in rank(self.s, ALLOW)))
        with self.assertRaises(ValueError):
            self.apply(event("start2", "goal_started", {"goal_id":"routine"}))
        self.apply(event("resume", "resume", {}))
        self.assertFalse(self.s["stopped"])
        self.assertFalse(any(r["eligible"] for r in rank(self.s, Governance())))
        self.assertTrue(any(r["eligible"] for r in rank(self.s, ALLOW)))

    def test_older_snapshot_without_additive_fields_remains_readable(self):
        for key in ("topics", "stopped", "active_goal_id"):
            del self.s[key]
        self.assertTrue(any(r["eligible"] for r in rank(self.s, ALLOW)))
        self.apply(event("s", "stimulus", {"topic":"sample-claim", "novelty":.5, "relevance":1}))
        self.assertEqual(self.s["topics"]["sample-claim"]["count"], 1)

    def test_decay_step_invariance_and_bounds(self):
        for i in range(50):
            self.apply(evidence(str(i), str(i), bool(i % 2)))
        direct = advance(self.profile, self.s, 600)
        stepped = advance(self.profile, advance(self.profile, self.s, 300), 600)
        for domain in ("drives","affect"):
            for key, val in direct[domain].items():
                self.assertTrue(0 <= val <= 1)
                self.assertAlmostEqual(val, stepped[domain][key], places=12)
        self.assertEqual(direct, advance(self.profile, direct, 600))
        with self.assertRaises(ValueError):
            advance(self.profile, direct, 599)

    def test_progress_feedback(self):
        self.apply(event("p", "progress", {"goal_id":"routine","progress":1}))
        self.assertGreater(self.s["affect"]["satisfaction"], 0)
        self.assertFalse(next(r for r in rank(self.s, ALLOW) if r["goal_id"] == "routine")["eligible"])
        self.apply(event("regress", "progress", {"goal_id":"routine","progress":.5}))
        self.assertGreater(self.s["affect"]["frustration"], 0)

    def test_governance_hard_gates_and_no_implicit_caps(self):
        for field in ("safety_clear","privacy_clear","wellbeing_clear","stop"):
            gate = dataclasses.replace(ALLOW, **{field: field == "stop"})
            self.assertFalse(any(r["eligible"] for r in rank(self.s, gate)))
        self.assertFalse(any(r["eligible"] for r in rank(self.s, Governance())))
        sneaky = initial_state(self.profile, 0, (Goal("g", "retention", 1),))
        self.assertFalse(rank(sneaky, dataclasses.replace(ALLOW, allowed=frozenset({"retention"})))[0]["eligible"])

    def test_invalid_input_does_not_mutate(self):
        for e in (evidence("nan","s",quality=float("nan")),
                  evidence("infinite","s",quality=float("inf")),
                  evidence("too-high","s",quality=2),
                  event("cross","progress",{"goal_id":"routine","progress":1},entity_id="other"),
                  event("extra","progress",{"goal_id":"routine","progress":1,"name":"no"})):
            with self.assertRaises(ValueError):
                self.apply(e)
        self.assertEqual(self.s["revision"], 0)

    def test_repeatable_replay(self):
        events = [evidence("one","s"), expectation(), evidence("two","s2",False,100)]
        def play():
            s = initial_state(self.profile, 0, GOALS)
            for e in events:
                s = observe(self.profile, s, e)
            return advance(self.profile, s, 121)
        self.assertEqual(play(), play())


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "entities.sqlite"
        self.clock = Clock()
        self.runtime = Runtime(self.path, self.clock)
        self.profile = Profile("sample", "Sample")
        self.runtime.create(self.profile, GOALS)

    def test_restart_continuity_isolation_and_duplicate(self):
        self.runtime.ingest("sample", expectation(), 0)
        before = self.runtime.ingest("sample", evidence("e","s"), 1)
        restarted = Runtime(self.path, self.clock)
        self.assertEqual(before, restarted.snapshot("sample"))
        self.assertEqual(before, restarted.ingest("sample", evidence("e","s"), 1))
        restarted.create(Profile("other", "Other"), GOALS)
        self.assertEqual(restarted.snapshot("other")["state"]["beliefs"], {})
        self.assertEqual(before, restarted.snapshot("sample"))
        self.assertEqual(before["profile"]["name"], "Sample")

    def test_actual_process_restart(self):
        before = self.runtime.ingest("sample", expectation(), 0)
        code = ("import json,sys; from cognitive_agent import Runtime; "
                "print(json.dumps(Runtime(sys.argv[1], lambda: 0).snapshot('sample')))")
        data = subprocess.check_output([sys.executable, "-c", code, str(self.path)])
        self.assertEqual(before, json.loads(data))

    def test_concurrent_writers_only_one_commits(self):
        def write(i):
            try:
                Runtime(self.path, self.clock).ingest("sample", evidence(str(i), str(i)), 0)
                return "committed"
            except Conflict:
                return "conflict"
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(write, (1, 2)), ["committed", "conflict"])
        self.assertEqual(self.runtime.snapshot("sample")["state"]["revision"], 1)

    def test_stale_writer_and_identity_collision(self):
        other = Runtime(self.path, self.clock)
        self.runtime.ingest("sample", evidence("one","s"), 0)
        with self.assertRaises(Conflict):
            other.ingest("sample", evidence("two","s"), 0)
        with self.assertRaises(Conflict):
            other.create(Profile("sample", "Imposter"))
        self.assertEqual(other.snapshot("sample")["state"]["revision"], 1)
        with self.assertRaises(UnknownEntity):
            self.runtime.snapshot("missing")

    def test_failed_write_rolls_back_receipt_and_state(self):
        with sqlite3.connect(self.path) as db:
            db.execute("CREATE TRIGGER fail_write BEFORE UPDATE ON entities BEGIN SELECT RAISE(ABORT,'test failure'); END")
        before = self.runtime.snapshot("sample")
        with self.assertRaises(sqlite3.IntegrityError):
            self.runtime.ingest("sample", evidence("one","s"), 0)
        self.assertEqual(before, self.runtime.snapshot("sample"))
        with sqlite3.connect(self.path) as db:
            db.execute("DROP TRIGGER fail_write")
        self.assertEqual(self.runtime.ingest("sample", evidence("one","s"), 0)["state"]["revision"], 1)

    def test_stop_and_identity_survive_restart_and_revalidation(self):
        proposal = self.runtime.propose("sample", ALLOW)
        self.assertTrue(self.runtime.revalidate("sample", proposal, ALLOW))
        self.assertFalse(self.runtime.revalidate("sample", proposal, Governance()))
        self.runtime.ingest("sample", event("stop", "stop", {}), 0)
        restarted = Runtime(self.path, self.clock)
        self.assertEqual(restarted.snapshot("sample")["profile"]["name"], "Sample")
        self.assertTrue(restarted.snapshot("sample")["state"]["stopped"])
        self.assertIsNone(restarted.propose("sample", ALLOW))
        self.assertFalse(restarted.revalidate("sample", proposal, ALLOW))
        restarted.ingest("sample", event("resume", "resume", {}), 1)
        self.assertFalse(restarted.revalidate("sample", proposal, ALLOW))
        self.assertIsNone(restarted.propose("sample", Governance()))
        self.assertIsNotNone(restarted.propose("sample", ALLOW))

    def test_nonpositive_goal_is_not_proposed(self):
        self.runtime.create(Profile("costly", "Costly"), [Goal("expensive", "routine", .05, cost=1)])
        self.assertIsNone(self.runtime.propose("costly", ALLOW))

    def test_clock_resume_and_proposal(self):
        self.runtime.ingest("sample", expectation(), 0)
        self.clock.now = 121
        resumed = Runtime(self.path, self.clock)
        self.assertEqual(resumed.advance("sample", 1)["state"]["expectations"]["expectation"]["status"], "expired")
        self.assertIsNone(resumed.propose("sample", Governance()))
        self.assertIsNotNone(resumed.propose("sample", ALLOW))
        with self.assertRaises(ValueError):
            resumed.ingest("sample", evidence("future","s",at=122), 2)


if __name__ == "__main__":
    unittest.main()
