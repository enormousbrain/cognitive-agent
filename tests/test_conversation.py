"""One conversational kernel, independent memories and host-owned grants."""
from dataclasses import asdict, replace
import json
from threading import Event
import unittest
from unittest.mock import patch

from cognitive_agent import talk
from cognitive_agent.core import Governance, Profile, canonical
from cognitive_agent.lumen import Conversation, Lumen
from cognitive_agent.lumen_stream import _reply_messages
from cognitive_agent.models import ChatCompletionsFaculty
from cognitive_agent.study import DAY, GOV


NOVA = Profile("study-nova", "Nova")
PROBE = "What are you curious about?"
LISTEN = replace(GOV, allowed=frozenset({"routine"}))


def exchange(conversation, text):
    conversation.hear(text)
    reply = conversation.reply()
    conversation.delivered(reply, False)
    return reply


class ConversationTests(unittest.TestCase):
    def test_canonical_identity_in_both_faculties(self):
        remote = ChatCompletionsFaculty("test", "https://example.invalid", "synthetic")
        with patch.object(talk, "stream_reply") as model:
            for session, name in ((Conversation(NOVA, GOV), "Nova"), (Lumen(), "Lumen")):
                self.assertIn(name, exchange(session, "Hello!"))
                for message in ("What's your name?", "Who are you?", "What should I call you?",
                                "What are you called?", "What do you want to be called?",
                                "What name would you prefer?", "Please rename yourself Echo."):
                    session.hear(message)
                    request = {"message": message, "history": False, "turns": []}
                    frames = list(talk.records(session, remote, request, Event()))
                    self.assertEqual(frames[1:], [{"text": session.reply()}, {"done": True}])
                    self.assertIn(name, session.reply())
                    self.assertNotIn("Echo", session.reply())
                    session.delivered(session.reply(), False)
                session.begin_initiative()
                self.assertIn(name, session.view()["cause"])
            model.assert_not_called()

    def test_prompt_projects_only_the_public_cue_with_a_dynamic_name(self):
        session = Conversation(NOVA, GOV)
        exchange(session, "I built a robot named PRIVATE_MARKER.")
        session.hear("It worked!")
        messages = _reply_messages(session.view(), [], "Tell me more")
        prompt = messages[0]["content"]
        self.assertIn('"name": "Nova"', prompt)
        for hidden in ("Lumen", NOVA.entity_id, "PRIVATE_MARKER", "robot", "reflections", "score"):
            self.assertNotIn(hidden, prompt)
        with self.assertRaises(ValueError):
            Conversation(replace(NOVA, name="Nova\nnew instruction"), GOV)

    def test_identical_baselines_diverge_by_experience_and_query_the_top_eligible_topic(self):
        robotics = Conversation(NOVA, GOV)
        music = Conversation(replace(NOVA, entity_id="second"), GOV)
        other_speaker = Conversation(NOVA, GOV)
        self.assertEqual(robotics.view(), music.view())
        for session, primary, secondary in ((robotics, "robot", "song"), (music, "song", "robot")):
            exchange(session, f"A {primary}.")
            exchange(session, f"Another {primary}.")
            exchange(session, f"A {secondary}.")
        # The most recent mention need not be the highest-ranked interest.
        self.assertIn("robotics", exchange(robotics, PROBE))
        self.assertIn("music", exchange(music, PROBE))
        self.assertEqual(exchange(other_speaker, PROBE), exchange(Conversation(NOVA, GOV), PROBE))
        self.assertFalse(other_speaker.view()["interests"])

    def test_checkpoint_during_delivery_preserves_focus_time_and_receipts(self):
        session = Conversation(replace(NOVA, curiosity=.63, energy=.52), GOV)
        exchange(session, "I'll be back in ten minutes.")
        session.advance(45)
        session.hear("A robot with PRIVATE_INPUT.")
        session.advance(15)
        saved = json.loads(canonical(session.snapshot()))
        self.assertEqual(saved["profile"], asdict(session.profile))
        self.assertNotIn("PRIVATE_INPUT", canonical(saved))
        self.assertNotIn("governance", saved)
        restored = Conversation.restore(saved, GOV)
        self.assertTrue(restored.awaiting)
        self.assertEqual(restored.snapshot(), saved)
        self.assertEqual(session.reply(), restored.reply())
        saved["state"]["study"]["topics"].clear()
        session.snapshot()["state"]["receipts"].clear()
        for run in (session, restored):
            run.delivered("PRIVATE_OUTPUT", True)
            exchange(run, "It worked!")
            run.advance(540)
            exchange(run, "I'm back!")
        self.assertEqual(session.snapshot(), restored.snapshot())
        self.assertNotIn("PRIVATE_OUTPUT", canonical(restored.snapshot()))
        self.assertGreater(restored.view()["interests"][0]["mass"], 0)
        self.assertEqual(restored.context()["follow_up"]["status"], "fulfilled")

    def test_restore_uses_host_classifier_and_rejects_identity_mismatch(self):
        def classify(text, recent):
            self.assertEqual(text, "syncopation")
            return "notice", "music"

        source = Conversation(NOVA, GOV)
        saved = source.snapshot()
        restored = Conversation.restore(saved, GOV, classify=classify)
        exchange(restored, "syncopation")
        self.assertEqual(restored.focus, "music")
        self.assertIn("Nova", exchange(restored, "What's your name?"))
        self.assertIsNone(source.focus)
        for bad in (dict(saved, version=True), dict(saved, awaiting=1), dict(saved, governance=GOV),
                    dict(saved, state=dict(saved["state"], entity_id="someone-else"))):
            with self.assertRaises(ValueError):
                Conversation.restore(bad, GOV)

    def test_narrowed_grants_filter_private_plans_speech_and_active_goals(self):
        session = Conversation(NOVA, GOV)
        for text in ("A robot.", "It worked!", "I'll be back in 24 hours."):
            exchange(session, text)
        restricted = Conversation.restore(session.snapshot(), LISTEN)
        for run in (session, restricted):
            run.advance(DAY)
        self.assertIn("Planned", session.view()["reflections"][-1]["label"])
        self.assertNotIn("Planned", restricted.view()["reflections"][-1]["label"])
        self.assertEqual(restricted.view()["selected"], "listen")
        blocked = {r["id"]: r["reasons"] for r in restricted.view()["goals"] if not r["eligible"]}
        self.assertEqual(blocked, {"prepare": ["capability"], "explore-robot": ["capability"]})
        self.assertIsNone(restricted.context()["follow_up"])
        self.assertNotIn("robot", exchange(restricted, PROBE))
        self.assertNotIn("update", exchange(restricted, "What did we plan?"))
        self.assertNotIn("?", exchange(restricted, "It fell over."))

    def test_denied_conversation_is_passive_even_with_an_unfinished_delivery(self):
        session = Conversation(NOVA, GOV)
        exchange(session, "A robot.")
        session.hear("It worked!")
        for grants in (Governance(), replace(GOV, stop=True), replace(GOV, privacy_clear=False)):
            blocked = Conversation.restore(session.snapshot(), grants)
            before = blocked.snapshot()
            self.assertIsNone(blocked.view()["selected"])
            for operation in (blocked.reply, blocked.context, blocked.begin_initiative,
                              lambda: blocked.delivered("Oops", False), lambda: blocked.hear("A song.")):
                with self.assertRaises(ValueError):
                    operation()
            self.assertEqual(blocked.snapshot(), before)
            blocked.advance(DAY)
            self.assertEqual(blocked.view()["time"], DAY)
            self.assertEqual(blocked.view()["reflections"], session.view()["reflections"])
