from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from cognitive_agent.social_store import handle
from cognitive_agent.store import Conflict
from cognitive_agent.study_store import StudyStore


def sample(reaction="encouraged"):
    return {"version": 1, "people": {"mira": [[reaction]], "rowan": [], "theo": [[], ["neutral"]]}}


class SocialStoreTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "nested" / "study.sqlite3"

    def test_survives_another_process_without_touching_study_slots(self):
        self.assertEqual(handle({"op": "load"}, self.path), {"revision": 0, "memory": None})
        store = StudyStore(self.path)
        store.save("a", {"day": 1}, 0)
        saved = handle({"op": "save", "revision": 0, "memory": sample()}, self.path)
        self.assertEqual(saved, {"revision": 1, "memory": sample()})
        saved["memory"]["people"]["mira"].clear()
        code = """import json, sys
from cognitive_agent.social_store import handle
print(json.dumps(handle({"op": "load"}, sys.argv[1])))
"""
        output = subprocess.check_output([sys.executable, "-B", "-c", code, str(self.path)],
                                         cwd=Path(__file__).resolve().parents[1])
        self.assertEqual(json.loads(output), {"revision": 1, "memory": sample()})
        self.assertEqual(store.load("a"), (1, {"day": 1}))
        self.assertEqual(store.load("b"), (0, None))

    def test_delete_and_stale_writer(self):
        handle({"op": "save", "revision": 0, "memory": sample()}, self.path)
        with self.assertRaises(Conflict):
            handle({"op": "delete", "revision": 0}, self.path)
        empty = handle({"op": "delete", "revision": 1}, self.path)
        self.assertEqual(empty, {"revision": 2, "memory": None})
        for stale in (0, 1):
            with self.assertRaises(Conflict):
                handle({"op": "save", "revision": stale, "memory": sample()}, self.path)
        self.assertEqual(handle({"op": "load"}, self.path), empty)
        self.assertEqual(handle({"op": "save", "revision": 2, "memory": sample()}, self.path)["revision"], 3)

    def test_concurrent_writers(self):
        def attempt(label):
            try:
                return handle({"op": "save", "revision": 0, "memory": sample(label)}, self.path)
            except Conflict:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            winners = [saved for saved in pool.map(attempt, ("engaged", "interrupted")) if saved]
        self.assertEqual(len(winners), 1)
        self.assertEqual(winners[0]["revision"], 1)
        self.assertEqual(handle({"op": "load"}, self.path), winners[0])

    def test_rejects_unexpected_fields_and_unvalidated_data(self):
        save = {"op": "save", "revision": 0, "memory": sample()}
        for bad in (None, {}, {"op": "load", "revision": 0}, {"op": "delete", "revision": True},
                    {"op": "delete", "revision": 0, "memory": None}, {**save, "revision": -1},
                    {**save, "revision": 0.0}, {**save, "text": "Synthetic transcript"},
                    {**save, "memory": sample("Synthetic transcript")},
                    {**save, "memory": {**sample(), "transcript": []}}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                handle(bad, self.path)
        self.assertEqual(handle({"op": "load"}, self.path), {"revision": 0, "memory": None})
        handle(save, self.path)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE social_memory SET outcomes = ?", (json.dumps(sample("invalid")),))
        with self.assertRaises(ValueError):
            handle({"op": "load"}, self.path)
