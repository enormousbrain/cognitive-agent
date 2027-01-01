"""The returning device must earn access before it can resume a thread."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from cognitive_agent.continuity import MAX_EVENTS, handle, scene, validate_journal
from cognitive_agent.social import empty_memory, summary


def journal(*events, **overrides):
    return {"version": 1, "story": "robot", "profile": "balanced", "person": "mira",
            "adjustment": 0, "events": list(events), **overrides}


def arrival(day=3, person="mira", proof="verified", room="private"):
    return ["arrive", day, person, proof, room, "warm"]


def step(previous, event):
    return handle({"op": "continuity", "journal": previous, "event": event})


class ContinuityTests(unittest.TestCase):
    def assert_private(self, view, phase):
        self.assertEqual(view["phase"], phase)
        for field in ("inspection", "lease", "laptop"):
            self.assertIsNone(view[field])
        self.assertIsNone(view["phone"]["question"])
        self.assertEqual(view["phone"]["choices"], {})
        self.assertEqual(view["phone"]["messages"], [])
        self.assertNotRegex(json.dumps(view).lower(), r"robot|wobbl|wider feet|confidence|candidate")

    def test_reunion_waits_for_new_silence_then_asks_once_without_a_prompt(self):
        opening = scene(journal())
        ready = scene(journal(arrival()))
        self.assertEqual(ready["laptop"], opening["laptop"])
        self.assertEqual((ready["day"], ready["elapsed"], ready["phase"]), (3, 0, "ready"))
        first = ["check", ready["lease"], 6]
        waiting = scene(journal(arrival(), first))
        self.assertEqual(waiting["phase"], "waiting")
        self.assertIsNone(waiting["phone"]["question"])
        self.assertNotIn("candidate", waiting["inspection"])
        self.assertNotIn("question", waiting["inspection"])
        self.assertEqual(waiting["inspection"]["retry"], 8)
        for quiet in (5, 6, 61):
            with self.assertRaises(ValueError):
                step(journal(arrival(), first), ["check", waiting["lease"], quiet])
        check = ["check", waiting["lease"], 14]
        asked = step(journal(arrival(), first), check)
        self.assertEqual(asked["phase"], "asked")
        self.assertIn("wider feet", asked["phone"]["question"])
        self.assertFalse(asked["phone"]["messages"])
        self.assertIsNone(asked["lease"])
        history = journal(arrival(), first, check)
        self.assertEqual(step(json.loads(json.dumps(history)), None), asked)
        with self.assertRaises(ValueError):
            step(history, ["check", 1, 15])

    def test_familiarity_wrong_person_and_shared_space_cannot_trigger_retrieval(self):
        with patch("cognitive_agent.continuity.consider") as consider:
            for proof in ("familiar", "mismatch"):
                previous = journal(arrival(person="unknown", proof=proof, room="shared"),
                                   profile="bold", adjustment=.24)
                unverified = scene(previous)
                self.assert_private(unverified, "unverified")
                self.assertNotIn("mira", json.dumps(unverified))
                self.assert_private(step(previous, ["verify", "theo"]), "other")
                self.assert_private(step(previous, ["verify", "mira"]), "shared")
                with self.assertRaises(ValueError):
                    step(previous, ["check", 1, 60])
            other = scene(journal(arrival(person="rowan")))
            self.assert_private(other, "other")
            self.assertNotIn("mira", json.dumps(other))
            consider.assert_not_called()

    def test_verification_and_private_room_issue_a_fresh_lease(self):
        previous = journal(arrival(), ["check", 1, 6], arrival(person="unknown", proof="familiar", room="shared"))
        self.assert_private(scene(previous), "unverified")
        previous["events"].extend([["verify", "mira"], ["private"]])
        ready = scene(previous)
        self.assertEqual((ready["phase"], ready["elapsed"]), ("ready", 0))
        for stale in (1, True, ready["lease"] + 1):
            with self.assertRaises(ValueError):
                step(previous, ["check", stale, 14])
        self.assertEqual(step(previous, ["check", ready["lease"], 14])["phase"], "asked")

    def test_stop_and_revoke_discard_delayed_checks_and_answers(self):
        for pause in (6, 14):
            for event, phase in (("quiet", "quiet"), ("revoke", "revoked")):
                saved = journal(arrival(), ["check", 1, pause], [event])
                self.assert_private(scene(saved), phase)
                for stale in (["check", 1, 16], ["answer", "worked"], arrival(4)):
                    with self.assertRaises(ValueError):
                        step(saved, stale)

    def test_answers_close_or_defer_only_the_selected_branch(self):
        asked = journal(arrival(), ["check", 1, 14])
        copy = deepcopy(asked)
        for choice, phase in (("worked", "resolved"), ("close", "closed"), ("later", "deferred")):
            branch = validate_journal(asked)
            branch["events"].append(["answer", choice])
            result = scene(branch)
            self.assertEqual(result["phase"], phase)
            self.assertFalse(result["phone"]["choices"])
            self.assertEqual([m["speaker"] for m in result["phone"]["messages"]], ["person", "lumen"])
            self.assertEqual(asked, copy)
            with self.assertRaises(ValueError):
                step(branch, ["answer", "worked"])
            with self.assertRaises(ValueError):
                step(branch, arrival())
            if choice == "later":
                self.assert_private(step(branch, arrival(4, person="rowan")), "other")
                self.assertEqual(step(branch, arrival(4))["phase"], "ready")
            else:
                with self.assertRaises(ValueError):
                    step(branch, arrival(4))

    def test_old_or_low_confidence_thread_can_remain_private(self):
        for trial in (journal(arrival(4)), journal(arrival(), adjustment=-.15)):
            view = step(trial, ["check", 1, 60])
            self.assertEqual(view["phase"], "reflect")
            self.assertIsNone(view["phone"]["question"])
            self.assertNotIn("candidate", view["inspection"])
            self.assertEqual(view["inspection"]["action"], "reflect")

    def test_comparison_varies_only_return_day_and_never_delivers(self):
        for profile, last_day in (("balanced", 3), ("reserved", 0), ("bold", 7)):
            saved = journal(arrival(4), ["check", 1, 6], profile=profile)
            original = deepcopy(saved)
            view = scene(saved)
            alternatives = view["inspection"]["alternatives"]
            self.assertEqual([row["day"] for row in alternatives if row["ask"]], list(range(1, last_day + 1)))
            self.assertEqual(len(alternatives), 7)
            self.assertTrue(all(set(row) == {"day", "ask", "score"} for row in alternatives))
            self.assertEqual(bool(view["phone"]["question"]), profile == "bold")
            self.assertEqual(saved, original)
        waiting = scene(journal(arrival(), ["check", 1, 6]))
        self.assertNotIn("alternatives", waiting["inspection"])
        self.assert_private(step(saved, ["revoke"]), "revoked")

    def test_saved_relationship_can_change_the_return_without_granting_access(self):
        memory = empty_memory()
        memory["people"]["mira"] = [["encouraged"], ["encouraged"]]
        prior = summary(memory)["mira"]["adjustment"]
        event = ["check", 1, 13]
        self.assertEqual(step(journal(arrival(5)), event)["phase"], "reflect")
        personalized = step(journal(arrival(5), adjustment=prior), event)
        self.assertEqual(personalized["phase"], "asked")
        self.assertAlmostEqual(personalized["inspection"]["confidence"], .55 + prior)
        self.assert_private(scene(journal(arrival(5, person="theo"), adjustment=prior)), "other")

    def test_strict_journal_and_event_shape(self):
        for malformed in (journal(version=True), journal(story="free text"), journal(extra=1),
                          journal(adjustment=True), journal(adjustment=float("nan")),
                          journal(adjustment=.26), journal(*([arrival()] * (MAX_EVENTS + 1))),
                          journal(arrival(0)), journal(arrival(8)), journal(arrival(True)),
                          journal(arrival(), arrival(2)), journal(arrival(person="unknown")),
                          journal(arrival(proof="familiar")), journal(["answer", "worked"]),
                          journal(arrival(), ["check", True, 14]), journal(["replace", "text"])):
            with self.subTest(record=malformed), self.assertRaises(ValueError):
                validate_journal(malformed)
        with self.assertRaises(ValueError):
            handle(dict(op="continuity", journal=journal(), event=None, model="mock"))
