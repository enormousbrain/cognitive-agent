"""Deterministic relationship probes on isolated, editable, private journals."""
import json
from threading import Event
import unittest
from unittest.mock import patch

from cognitive_agent import personal as p, talk
from cognitive_agent.core import Profile
from cognitive_agent.study import DAY

ROBOT = "I’m printing wider feet for my robot."
NOTE = "Call me Mira. Remember that my favorite color is teal."
UNKNOWN = {"name": None, "experience": None}


def log(memory, message, *, reply="Okay.", cut=False):
    return p.record(memory, memory["next"] * 10, message, reply, cut)


class PersonalRecallTests(unittest.TestCase):
    def test_profile_survives_replay_and_return(self):
        profile = Profile("studio-1", "Comet", curiosity=.81)
        memory = log(p.empty(), ROBOT)
        resumed = json.loads(json.dumps(memory))
        now = 3 * DAY + 10
        phone = p.entity(resumed, now, profile=profile)
        self.assertEqual(phone.profile, profile)
        self.assertEqual(phone.state["entity_id"], "studio-1")
        self.assertEqual(phone.view(), p.inspect(memory, now, profile=profile)["view"])
        self.assertTrue(p.can_check(resumed, now, profile=profile))
        self.assertIn("wider feet", p.decide_return(resumed, now, 15, profile=profile)["question"])
        phone.hear("Who are you?")
        self.assertIn("I'm Comet", phone.reply())
        self.assertEqual(p.entity(memory, now).profile.name, "Lumen")
        self.assertEqual(memory, resumed)

    def test_one_person_two_entities_no_inherited_details(self):
        left = log(log(p.empty(), NOTE), ROBOT)
        right = log(p.empty(), "My name is Zoë. I’m recording a guitar solo.")
        self.assertEqual(p.recognition(left), {"name": "Mira", "experience": "my favorite color is teal"})
        self.assertEqual(p.recognition(right), {"name": "Zoë", "experience": "I’m recording a guitar solo"})
        for message in ("Do you remember me?", "What do you remember about me?", "Remember me?"):
            reply = p.recall_reply(left, message)
            self.assertIn("Mira", reply)
            self.assertIn("teal", reply)
            self.assertNotIn("Zoë", reply)
        for message in ("What’s my name?", "Who am I?", "What did I ask you to call me?"):
            reply = p.recall_reply(right, message)
            self.assertIn("Zoë", reply)
            self.assertNotIn("guitar", reply)
        for message in ("What did I tell you?", "What did we talk about last time?", "Where did we leave off?"):
            reply = p.recall_reply(right, message)
            self.assertIn("guitar", reply)
            self.assertNotIn("teal", reply)
        for message in ("What’s your name?", "Who am I talking to?", "Do you remember me from work?"):
            self.assertIsNone(p.recall_reply(left, message))
        self.assertIn("don't have", p.recall_reply(p.empty(), "Do you remember me?"))

    def test_nothing_guessed_from_the_model_or_sensitive_or_interrupted_input(self):
        for text in ("I'm Mira.", "She said call me Mira.", "Call me a taxi.", "Call me tomorrow.",
                     "What did I ask you to call me?", "Remember that my password is swordfish.",
                     "Remember that my private project is yellow.", "I'm testing a bank card.",
                     "I built this for my doctor.", "My name is Dara. Please don't share.",
                     "Remember that my email is sample@example.invalid."):
            with self.subTest(text=text):
                self.assertEqual(p.recognition(log(p.empty(), text, reply=NOTE)), UNKNOWN)
        self.assertEqual(p.recognition(log(p.empty(), NOTE, cut=True)), UNKNOWN)
        automatic = p.record(p.empty(), 4, None, NOTE, False, topic="Making")
        self.assertEqual(p.recognition(automatic), UNKNOWN)

    def test_source_changes_and_rollover_apply_without_a_second_copy(self):
        original = log(log(p.empty(), NOTE), ROBOT)
        correction = p.edit(original, "1", "Hi, my name is Anne-Marie.")
        self.assertEqual(p.recognition(correction), {"name": "Anne-Marie", "experience": ROBOT[:-1]})
        self.assertNotIn("Mira", p.recall_reply(correction, "Do you remember me?"))
        self.assertEqual(p.recognition(p.edit(correction, "2", None))["experience"], None)
        self.assertEqual(p.recognition(log(original, "Don't call me Mira."))["name"], None)
        self.assertEqual(p.recognition(log(original, "Please forget that.")), UNKNOWN)
        memory = original
        for _ in range(p.LIMIT):
            memory = log(memory, "How are you?")
        self.assertEqual(p.recognition(memory), UNKNOWN)
        self.assertEqual(p.recognition(original)["name"], "Mira")

    def test_recall_precedes_remote_generation_and_respects_quiet_and_identity(self):
        memory = log(p.empty(), NOTE)
        for message, expected in (("Do you remember me?", "teal"),
                                  ("Please stay quiet.", "wait for you"), ("Who are you?", "Comet")):
            entity = p.entity(memory, 12, profile=Profile("studio-1", "Comet"))
            entity.hear(message)
            with patch.object(talk, "stream_reply") as remote:
                frames = list(talk.records(entity, object(), {"message": message}, Event(),
                                           local_reply=p.recall_reply(memory, "Do you remember me?")))
                remote.assert_not_called()
            self.assertEqual(frames[0]["view"]["name"], "Comet")
            self.assertIn(expected, frames[1]["text"])
            self.assertEqual(frames[-1], {"done": True})
