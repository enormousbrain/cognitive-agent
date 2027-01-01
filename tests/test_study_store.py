from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from cognitive_agent.store import Conflict
from cognitive_agent.study_store import StudyStore


class StudyStoreTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "study.sqlite"
        self.store = StudyStore(self.path)

    def test_slots_and_objects_are_independent(self):
        data = {"topics": ["orbit"]}
        self.assertEqual(self.store.load("a"), (0, None))
        self.assertEqual(self.store.save("a", data, 0), 1)
        data["topics"].append("light")
        self.assertEqual(self.store.save("b", data, 0), 1)
        self.store.load("a")[1]["topics"].clear()
        self.assertEqual(self.store.load("a"), (1, {"topics": ["orbit"]}))
        self.assertEqual(self.store.load("b"), (1, data))

    def test_stale_delete_and_save_including_after_tombstone(self):
        self.store.save("a", {"day": 2}, 0)
        with self.assertRaises(Conflict):
            self.store.delete("a", 0)
        self.assertEqual(self.store.load("a"), (1, {"day": 2}))
        self.assertEqual(self.store.delete("a", 1), 2)
        for stale in (0, 1):
            with self.assertRaises(Conflict):
                self.store.save("a", {"day": 3}, stale)
        self.assertEqual(StudyStore(self.path).load("a"), (2, None))
        self.assertEqual(self.store.save("a", {"day": 1}, 2), 3)

    def test_concurrent_writers(self):
        def attempt(number):
            try:
                self.store.save("b", {"number": number}, 0)
                return number
            except Conflict:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            winners = [n for n in pool.map(attempt, (1, 2)) if n is not None]
        self.assertEqual(len(winners), 1)
        self.assertEqual(self.store.load("b"), (1, {"number": winners[0]}))

    def test_reopen_in_another_process(self):
        snapshot = {"time": 86400, "pending": [{"topic": "orbit", "due": 95000}]}
        self.store.save("b", snapshot, 0)
        code = """import json, sys
from cognitive_agent.study_store import StudyStore
print(json.dumps(StudyStore(sys.argv[1]).load("b")))
"""
        output = subprocess.check_output([sys.executable, "-B", "-c", code, str(self.path)],
                                         cwd=Path(__file__).resolve().parents[1])
        self.assertEqual(json.loads(output), [1, snapshot])

    def test_invalid_inputs_leave_data_intact(self):
        self.store.save("a", {}, 0)
        for invalid in ("c", 1, None):
            with self.assertRaises(ValueError):
                self.store.load(invalid)
            with self.assertRaises(ValueError):
                self.store.save(invalid, {}, 0)
        for snapshot, version in ((None, 1), ({"bad": float("nan")}, 1), ({}, True), ({}, -1)):
            with self.assertRaises(ValueError):
                self.store.save("a", snapshot, version)
        self.assertEqual(self.store.load("a"), (1, {}))
