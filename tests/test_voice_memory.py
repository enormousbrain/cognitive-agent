"""Private speech policy. All observations here are synthetic."""
from copy import deepcopy
import json
import unittest

from cognitive_agent import voice_memory as voice


def observation(profile=None, **changes):
    heard = dict(durationMs=1800, medianHz=124.4, range=3, finalChange=-1,
                 voiced=.67, pauseMs=0, brightness=.18)
    return {**dict(version=1, renderer="Reference", recipe=voice.inspect(profile)["recipe"],
                   heard=heard, words=5, statement=True), **changes}


def take(profile=None, delivery="curious", **changes):
    turn = profile["turn"] + 1 if profile else 1
    return voice.learn(profile, observation(profile, **changes), now=turn * 10,
                       turn_id=str(turn), view=dict(delivery=delivery))


class VoiceMemoryTests(unittest.TestCase):
    def test_restart_pending_vote_and_hear_the_actual_changed_voice(self):
        first = take()
        self.assertEqual(voice.inspect(first)["recipe"], voice.inspect(None)["recipe"])
        self.assertEqual(voice.inspect(first)["last"]["action"], "considering")
        frozen = deepcopy(first)
        second = take(json.loads(json.dumps(first)))
        self.assertEqual(first, frozen)
        self.assertEqual(second, take(first))
        projected = voice.inspect(second)
        self.assertEqual(projected["recipe"], dict(preset="Velvet", rate=1.45,
                                                   expression="livelier", ending="rising"))
        self.assertEqual(projected["last"]["recipe"], voice.inspect(None)["recipe"])
        self.assertEqual(projected["last"]["action"], "changed")
        self.assertEqual(projected["history"][0]["count"], 2)
        # New sound meets the acoustic target. No further change is needed.
        heard = dict(observation()["heard"], durationMs=1220, range=7, finalChange=2)
        third = voice.inspect(take(second, heard=heard))
        self.assertEqual(third["last"]["action"], "kept")
        self.assertEqual(third["last"]["recipe"], projected["recipe"])
        self.assertEqual(third["recipe"], projected["recipe"])
        projected["recipe"]["rate"] = 99
        projected["history"].clear()
        projected["last"]["heard"].clear()
        self.assertEqual(voice.validate(second), take(first))

    def test_same_intent_different_sound_and_same_sound_different_intent(self):
        fast = dict(observation()["heard"], durationMs=920, range=8, finalChange=2)
        result = take(take(heard=fast), heard=fast)
        self.assertEqual(result["style"], [-1, 0, 0])
        self.assertEqual(take(take())["style"], [1, 1, 1])
        self.assertEqual(take(take(delivery="cautious"), "cautious")["style"], [0, 0, -1])
        self.assertEqual(take(take(), heard=fast)["style"], [0, 0, 0])

    def test_pause_question_fragment_and_renderer_are_not_votes_for_a_change(self):
        paused = dict(observation()["heard"], durationMs=2100, pauseMs=900, range=7)
        kwargs = dict(heard=paused, statement=False)
        p = take(take(**kwargs), **kwargs)
        self.assertEqual(p["style"], [0, 0, 0])
        self.assertIsNone(voice.inspect(p)["last"]["target"]["ending"])
        self.assertEqual(take(take(words=1, statement=False), words=1, statement=False)["style"], [0, 0, 0])
        different = take(take(), renderer="Chimera")
        self.assertEqual(different["style"], [0, 0, 0])
        self.assertEqual(take(different, renderer="Chimera")["style"], [1, 1, 1])

    def test_idempotent_and_stale_receipts(self):
        p = take(take())
        for turn in ("1", "2"):
            self.assertEqual(voice.learn(p, observation(p), now=30, turn_id=turn, view={}), p)
        self.assertEqual(voice.learn(p, observation(), now=40, turn_id="3", view={}), p)
        with self.assertRaises(ValueError):
            voice.learn(p, observation(p), now=2, turn_id="3", view={"delivery": "warm"})

    def test_closed_profile_and_evidence_schemas(self):
        p = take()
        for extra in [dict(version=True), dict(renderer="browser"), dict(samples=[]), dict(words=0),
                      dict(statement=1), dict(words=True), dict(recipe={}), dict(recipe=dict(
                          observation()["recipe"], rate=1.7)), dict(heard={"transcript": "private"}),
                      dict(heard=dict(observation()["heard"], medianHz=float("nan"))),
                      dict(heard=dict(observation()["heard"], brightness=True))]:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                take(p, **extra)
        for extra in [dict(count=0), dict(version=2), dict(turn=True), dict(votes=[True, 0, 1]),
                      dict(style=[3, 0, 0]), dict(history=[{}]), dict(last=dict(p["last"], text="x")),
                      dict(last=dict(p["last"], delivery="unknown")), dict(audio=[])]:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                voice.validate({**p, **extra})

    def test_bounded_over_many_restarts_and_reversals(self):
        p = None
        fast = dict(observation()["heard"], durationMs=920, range=8, finalChange=3)
        for i in range(256):
            if i % 16 < 8:
                p = take(p)
            else:
                p = take(p, "cautious", heard=fast)
            p = json.loads(json.dumps(p))
            self.assertLess(len(json.dumps(p)), 1500)
            if i % 8 == 7:
                self.assertEqual(p["style"], [2, 1, 1] if i % 16 == 7 else [-2, -1, -1])
        self.assertEqual(len(p["history"]), 6)
        self.assertEqual(voice.inspect(p)["count"], 256)
