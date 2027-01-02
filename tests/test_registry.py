"""Private Studio storage contracts. No account or external service required."""
from copy import deepcopy
from dataclasses import asdict
import json
import unittest

from cognitive_agent import personal, registry, retention, voice_memory
from cognitive_agent.models import ChatCompletionsFaculty
from cognitive_agent.private_store import Fault
from cognitive_agent.registry import Registry, Settings

NOW = 1_800_000_000
PENDING = dict(at=NOW, device="12345678-abcd-4000-8000-123456789012",
               topic="Robotics", question="Did the robot walk?")


def create(book, name, **changes):
    data = dict(name=name, curiosity=.5, energy=.6, settings=asdict(Settings()))
    book.create({**data, **changes}, {})
    return book.active


def restore(data):
    return Registry.restore({"data": json.loads(json.dumps(data)), "now": NOW})


def size(value):
    return len(json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8"))


def full_memory(budget):
    memory = personal.empty()
    for i in range(32):
        memory = personal.record(memory, NOW - 32 + i, f"Rhythm {i} 🎵", "Interesting.", False)
    # Fill to the exact UTF-8 limit, including JSON separators and field names.
    padding, remainder = divmod(budget - size(memory), 64)
    for i, entry in enumerate(memory["entries"]):
        for j, field in enumerate(("message", "reply")):
            entry[field] += "x" * (padding + (2 * i + j < remainder))
    return personal.validate(memory)


def learned_voice():
    voice = None
    for turn in range(1, 33):
        fast = (turn - 1) % 16 >= 8
        heard = dict(durationMs=920 if fast else 1800, medianHz=124.4, range=8 if fast else 3,
                     finalChange=3 if fast else -1, voiced=.67, pauseMs=0, brightness=.18)
        reading = dict(version=1, renderer="Reference", recipe=voice_memory.inspect(voice)["recipe"],
                       heard=heard, words=5, statement=True)
        voice = voice_memory.learn(voice, reading, now=NOW - 33 + turn, turn_id=str(turn),
                                   view=dict(delivery="cautious" if fast else "curious"))
    return voice


class RegistryTests(unittest.TestCase):
    def test_legacy_round_trip_with_and_without_voice_and_pending(self):
        self.assertEqual(restore(None).pack(), dict(version=1, memory=personal.empty(), pending=None))
        memory = personal.record(personal.empty(), NOW - 50, "I'm building a robot.", "Good.", False)
        for extra in ({}, {"voice": learned_voice()}):
            for pending in (None, PENDING):
                data = dict(version=1, memory=memory, pending=pending, **extra)
                self.assertEqual(restore(data).pack(), data)
        with self.assertRaises(ValueError):
            restore(dict(data, active="other"))

    def test_only_a_valid_return_reservation_can_survive_reattachment(self):
        for extra in (dict(at=-1), dict(at=True), dict(at=NOW + 1), dict(topic="Unknown"),
                      dict(device="wrong"), dict(question=""), dict(audio=[])):
            pending = {**PENDING, **extra}
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                restore(dict(version=1, memory=personal.empty(), pending=pending))

    def test_delete_custom_entities_restores_original_lumen_and_journal(self):
        original = dict(version=1, memory=full_memory(90_000), pending=None, voice=learned_voice())
        book = restore(original)
        lumen = book.active
        first = create(book, "Iris")
        book.current.memory = personal.record(personal.empty(), NOW, "Call me Mira.", "Hello.", False)
        second = create(book, "Nico")
        self.assertEqual(len({first, second, lumen}), 3)
        book = restore(book.pack())
        self.assertEqual(book.active, second)
        self.assertNotIn("Mira", json.dumps(book.inspect()))
        book.select(first)
        self.assertEqual(book.inspect()["recognition"]["name"], "Mira")
        book.remove()
        self.assertEqual(book.active, lumen)
        with self.assertRaises(Fault) as missing:
            book.select(first)
        self.assertEqual(missing.exception.code, "stale")
        with self.assertRaises(ValueError):
            book.remove()
        book.select(second)
        book.remove()
        self.assertEqual(book.pack(), original)

    def test_profile_constraints_and_capacity_fail_without_mutation(self):
        book = Registry()
        for changes in (dict(name=""), dict(name="0ne"), dict(name="X" * 33), dict(name="A\nB"),
                        dict(name="<script>"), dict(curiosity=True), dict(curiosity=1.01),
                        dict(energy=-1), dict(energy=float("nan"))):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                create(book, **{"name": "Iris", **changes})
        self.assertTrue(book.legacy)
        create(book, "  A\u0301ster  ")
        self.assertEqual(book.current.profile.name, "Áster")
        for name in ("LUMEN", "áster"):
            before = deepcopy(book.pack())
            with self.subTest(name=name), self.assertRaises(Fault) as error:
                create(book, name)
            self.assertEqual((error.exception.status, error.exception.code), (409, "name"))
            self.assertEqual(book.pack(), before)
        create(book, "Sol")
        before = deepcopy(book.pack())
        with self.assertRaises(Fault) as error:
            create(book, "Fourth")
        self.assertEqual((error.exception.status, error.exception.code), (409, "limit"))
        self.assertEqual(book.pack(), before)

    def test_model_configuration_requires_a_host_binding_but_restore_can_be_offline(self):
        model = ChatCompletionsFaculty("small", "https://provider.invalid/chat", "test-model")
        raw = dict(model="small", voice="Giant", rate=1.05)
        for faculties in ({}, {"small": object()}):
            with self.assertRaises(ValueError):
                Settings.parse(raw, faculties)
        book = Registry()
        book.current.settings = Settings.parse(raw, {"small": model})
        data = book.pack()
        self.assertEqual(data["version"], 2)
        self.assertNotIn("provider.invalid", json.dumps(data))
        resumed = restore(data)
        self.assertEqual(asdict(resumed.current.settings), raw)
        resumed.current.settings = Settings()
        self.assertEqual(resumed.pack()["version"], 1)

    def test_restore_rejects_forged_identity_or_settings_even_on_an_inactive_member(self):
        book = Registry()
        first = create(book, "Iris")
        create(book, "Nico")
        saved = book.pack()
        for path, patch in (
            ((), {"version": True}), ((), {"active": "absent"}), ((), {"owner": "other"}),
            ((), {"entities": []}), ((), {"entities": saved["entities"][1:]}),
            (("entities", 0, "profile"), {"name": "Replaced"}),
            (("entities", 0, "profile"), {"energy": 0}),
            (("entities", 2, "profile"), {"entity_id": first}),
            (("entities", 1, "profile"), {"entity_id": "unknown"}),
            (("entities", 1, "profile"), {"name": "NICO"}),
            (("entities", 1, "profile"), {"version": 2}),
            (("entities", 1, "profile"), {"goals": []}),
            (("entities", 1), {"body": "fake"}),
            (("entities", 1), {"voice": {"samples": []}}),
            (("entities", 1, "memory"), {"next": True}),
            (("entities", 1, "settings"), {"endpoint": "https://other.invalid"}),
            (("entities", 1, "settings"), {"model": "vendor/model"}),
            (("entities", 1, "settings"), {"voice": "unknown"}),
            (("entities", 1, "settings"), {"rate": 1.03}),
            (("entities", 1, "settings"), {"rate": True}),
            (("entities", 1, "settings"), {"rate": 2}),
        ):
            data = deepcopy(saved)
            target = data
            for key in path:
                target = target[key]
            target.update(patch)
            with self.subTest(path=path, patch=patch), self.assertRaises(ValueError):
                restore(data)

    def test_full_journals_and_voice_histories_fit_existing_jsonb_cap(self):
        book = Registry()
        book.current.memory = full_memory(90_000)
        book.current.voice = learned_voice()
        for name in ("Iris", "Sol"):
            create(book, name)
            book.current.memory = full_memory(15_000)
            book.current.voice = learned_voice()
        book.pending = PENDING
        saved = deepcopy(book.pack())
        self.assertEqual([size(e["memory"]) for e in saved["entities"]], [90_000, 15_000, 15_000])
        self.assertEqual([len(e["voice"]["history"]) for e in saved["entities"]], [6, 6, 6])
        self.assertLessEqual(size(saved), 131_072)
        self.assertEqual(restore(saved).pack(), saved)
        oversized = deepcopy(saved)
        oversized["entities"][1]["memory"]["entries"][0]["reply"] += "x"
        with self.assertRaises(ValueError):
            restore(oversized)
        book.pending = None
        book.current.memory = personal.record(book.current.memory, NOW, "New detail", "答" * 1000, False)
        updated = book.pack()
        self.assertEqual(updated["entities"][:2], saved["entities"][:2])
        self.assertLessEqual(size(book.current.memory), registry.JOURNAL_BYTES)
        self.assertEqual(book.current.memory["entries"][-1]["id"], "33")
        self.assertEqual(restore(updated).pack(), updated)

    def test_retention_round_trip_validates_sources_including_inactive_members(self):
        book = Registry()
        book.current.memory = personal.record(personal.empty(), NOW, "Call me Mira.", "Hello.", False)
        entry = book.current.memory["entries"][0]
        book.current.retention = retention.learn(retention.empty(), entry, personal.entity(
            book.current.memory, NOW).view())
        create(book, "Sol")
        data = book.pack()
        self.assertEqual(data["version"], 3)
        self.assertEqual(restore(data).pack(), data)
        self.assertNotIn("Mira", json.dumps(restore(data).inspect(NOW)))
        for field, value in (("source", "2"), ("at", NOW + 1), ("kind", "identity")):
            invalid = deepcopy(data)
            invalid["entities"][0]["retention"]["items"][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                restore(invalid)
        with self.assertRaises(ValueError):
            restore(dict(data, version=2))

    def test_ledger_shares_only_its_own_journal_budget(self):
        book = Registry()
        book.current.memory = full_memory(90_000)
        book.current.voice = learned_voice()
        old = deepcopy(book.pack())
        for name in ("Sol", "Nova"):
            create(book, name)
            member = book.current
            member.voice = learned_voice()
            member.memory = full_memory(15_000)
            member.retention = retention.empty()
            view = personal.entity(personal.empty(), NOW).view()
            for n in range(retention.LIMIT):
                member.memory = personal.record(member.memory, NOW, f"Remember that {n} " + "蘭" * 116,
                                                "Okay.", False)
                member.retention = retention.learn(member.retention, member.memory["entries"][-1], view)
            book.pack()
            self.assertEqual(len(member.retention["items"]), retention.LIMIT)
            self.assertLessEqual(size(member.memory) + size(member.retention), registry.JOURNAL_BYTES)
            member.memory = personal.record(member.memory, NOW, "🍎" * 1600, "🍐" * 1600, False)
            book.pack()
            self.assertEqual(len(member.memory["entries"]), 1)
            self.assertEqual(member.memory["entries"][0]["message"], "🍎" * 1600)
        book.pending = PENDING
        saved = book.pack()
        self.assertLessEqual(size(saved), 131_072)
        self.assertEqual(saved["entities"][0]["memory"], old["memory"])
        self.assertEqual(restore(saved).pack(), saved)
