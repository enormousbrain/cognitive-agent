"""The host and the Studio replay must agree without a model or browser."""
from dataclasses import replace
import json
import unittest

from cognitive_agent import Profile
from cognitive_agent.becoming import REQUIRED
from cognitive_agent.entities import EntityRuntime
from cognitive_agent.studio import CAPS, MONTH, PRESETS_STUDIO, evaluate
from cognitive_agent.study import DAY, GOV


def frames(events):
    return evaluate({"op": "studio", "version": 1, "events": events})["frames"]


def minds(frame):
    return [e["self"] for e in frame["entities"]]


def matched(*codes):
    return [["day", code, code] for code in codes]


class BecomingExperiment(unittest.TestCase):
    def test_counterfactuals_at_every_step(self):
        regular, reversed_, identical = [frames(PRESETS_STUDIO[p]) for p in ("becoming", "reverse", "together")]
        self.assertEqual(regular[-1]["at"], 30 * DAY)
        self.assertEqual(minds(regular[0])[0]["voice"], {"preset": "Velvet", "rate": 1.30, "delivery": "neutral"})
        for f, r, same in zip(regular, reversed_, identical, strict=True):
            self.assertEqual(minds(f), minds(r)[::-1])
            self.assertEqual(minds(same), [minds(f)[0]] * 2)
        self.assertEqual(minds(regular[-3]), minds(regular[-2]))  # restart
        a, b = minds(regular[-1])
        self.assertEqual((a["preferred"], b["preferred"]), ("Giant", "Moth"))
        self.assertEqual((a["listener"], b["listener"]), ("Velvet", "Velvet"))
        self.assertEqual((a["affinity"], b["affinity"]), ("Robotics", "Music"))
        self.assertIn("robotics", a["portrait"])
        self.assertIn("music", b["portrait"])
        self.assertLess(a["voice"]["rate"], b["voice"]["rate"])
        self.assertTrue(any(minds(f)[0]["decision"] == "release" for f in regular))
        self.assertEqual(frames(MONTH[:12]), regular[:13])

    def test_same_subject_different_evidence_can_lead_to_opposite_choices(self):
        for subject, support, conflict in (("music", "rhythm", "failed"), ("robot", "walked", "fell")):
            events = matched(subject, support) + [["day", conflict, subject]] + matched(*([subject]*9))
            a, b = minds(frames(events)[-1])
            self.assertEqual(a["affinity"], b["affinity"])
            self.assertEqual(a["preferred"], "Giant")
            self.assertEqual(b["preferred"], "Moth")
            self.assertLess(a["terms"]["conflict"], 0)
            self.assertEqual(b["terms"]["conflict"], 0)

    def test_forgetting_is_clock_based_and_private(self):
        before = matched(*(["robot"] * 10))
        events = before + [["person", "rowan"], ["restart"]] + [["time", DAY * 3]] * 5
        other = minds(frames(events)[-1])[0]
        self.assertIsNone(other["affinity"])
        self.assertFalse(other["memories"])
        self.assertNotIn("robot", json.dumps(other).lower())
        self.assertEqual(other["preferred"], "Moth")
        returned = minds(frames(events + [["person", "mira"]])[-1])[0]
        self.assertFalse(returned["memories"])
        self.assertIsNone(returned["affinity"])
        self.assertEqual(returned["preferred"], "Moth")

    def test_journal_caps_include_days_and_forbid_injected_preferences(self):
        for ev in (["day", "Moth", "music"], ["day", "robot", "music", "Velvet"],
                   ["day", "idle", "idle"], ["voice", "Giant"], ["set_self", {}]):
            with self.assertRaises(ValueError):
                frames([ev])
        for ev in (["time", 60], ["pause", 14], ["day", "music", "music"]):
            with self.assertRaises(ValueError):
                frames(MONTH + [ev])


class DevelopmentHost(unittest.TestCase):
    def setUp(self):
        self.host = EntityRuntime()
        self.profile = Profile("lab", "Pilu")
        self.grants = dict(people={"mira", "rowan"}, bodies={"desk": CAPS, "speaker": {"routine"}},
                           governance=replace(GOV, allowed=CAPS))
        self.host.register(self.profile, **self.grants)
        self.h = self.host.attach("lab", "mira", "desk")

    def learn(self, index, text="A song.", *, elapsed=DAY, cut=False):
        h, eid = self.h, str(index)
        h.advance(eid+"-clock", elapsed)
        h.hear(eid+"-in", text)
        reply = h.reply()
        h.delivered(eid+"-out", reply if not cut else "", cut=cut)
        self.assertFalse(h.delivered(eid+"-out", reply if not cut else "", cut=cut))
        return h.sense_self()

    def test_one_vote_per_day_and_no_learning_from_auditions(self):
        for i in range(10):
            result = self.learn(i)
            if result["trial"]:
                break
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["preferred"], "Velvet")
        before = self.host.snapshot()
        self.assertEqual(self.h.voice(), result["voice"])
        self.h.sense_self()["memories"].clear()
        self.h.voice()["preset"] = "unknown"
        self.assertEqual(self.host.snapshot(), before)
        for j in range(4):
            self.assertEqual(self.learn(20+j, elapsed=0)["count"], 1)
        self.assertEqual(self.learn(30, cut=True)["count"], 1)
        for win in range(2, REQUIRED + 1):
            state = self.learn(30+win)
            if win < REQUIRED:
                self.assertEqual(state["count"], win)
        self.assertEqual(state["decision"], "adopt")
        self.assertEqual(state["preferred"], "Moth")
        self.assertEqual(self.host.profile("lab"), self.profile)

    def test_trial_expires_and_a_listener_cannot_write_identity(self):
        for i in range(10):
            if self.learn(i)["trial"]:
                break
        self.assertEqual(self.h.voice()["preset"], "Moth")
        self.h.listener_preference("opinion", "Giant")
        self.assertEqual(self.h.voice()["preset"], "Moth")
        self.h.advance("away", 7 * DAY)
        self.assertEqual(self.h.voice()["preset"], "Velvet")
        self.assertIsNone(self.h.sense_self()["trial"])
        with self.assertRaises(ValueError):
            self.h.listener_preference("bad", "unlisted")
        self.h.listener_preference("retract", None)
        self.assertIsNone(self.h.sense_self()["listener"])

    def test_capabilities_gate_trial_and_adoption(self):
        narrowed = replace(GOV, allowed=CAPS - {"adopt-voice"})
        self.host.register(self.profile, **dict(self.grants, governance=narrowed))
        with self.assertRaises(PermissionError):
            self.h.sense_self()
        self.h = self.host.attach("lab", "mira", "desk")
        for i in range(10):
            self.learn(i)
        self.assertEqual(self.h.voice()["preset"], "Moth")
        self.assertEqual(self.h.sense_self()["preferred"], "Velvet")
        speaker = self.host.attach("lab", "mira", "speaker")
        self.assertEqual(speaker.voice(), {"preset":"Velvet", "rate":1.30, "delivery":"neutral"})
        with self.assertRaises(PermissionError):
            speaker.listener_preference("bad", "Moth")
        with self.assertRaises(PermissionError):
            self.h.voice()

    def test_snapshot_reauthorizes_without_raw_text_or_prompt_leaks(self):
        for i in range(10):
            self.learn(i, "A song about PRIVATE_SENTINEL.")
        raw = json.dumps(self.host.snapshot(), allow_nan=False)
        self.assertNotIn("PRIVATE_SENTINEL", raw)
        saved = json.loads(raw)
        restored = EntityRuntime.restore(saved)
        with self.assertRaises(PermissionError):
            restored.attach("lab", "mira", "desk")
        restored.register(self.profile, **self.grants)
        current = restored.attach("lab", "mira", "desk")
        self.assertEqual(self.h.sense_self(), current.sense_self())
        current.hear("query", "Who are you?")
        self.assertNotRegex(json.dumps(current.context()), "Moth|Music|temperament|memories")
        self.assertEqual(set(current.voice()), {"preset","rate","delivery"})
        self.assertIn("Pilu", current.reply())

    def test_old_checkpoints_load_and_malformed_new_fields_fail(self):
        data = self.host.snapshot()
        entity = data["entities"]["lab"]
        rel = entity["relationships"]["mira"]
        del entity["preferred_voice"]
        saved = rel.pop("development")
        EntityRuntime.restore(data)
        for changes in ({"count":1}, {"at": 1}, {"listener":"abc"}, {"temperament":2}, {"notes":"text"},
                        {"terms": {"raw": .7}}, {"memories":[{"topic":"Other", "strength":.1, "at":0}]}):
            rel["development"] = dict(saved, **changes)
            with self.assertRaises(ValueError):
                EntityRuntime.restore(data)
