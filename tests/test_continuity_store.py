"""Restart, isolation and stale delivery checks for synthetic continuity."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from cognitive_agent.continuity_store import handle
from cognitive_agent.social import empty_memory
from cognitive_agent.social_store import handle as social
from cognitive_agent.store import Conflict


def seed(person="mira"):
    return dict(version=1, person=person, story="robot", profile="balanced", adjustment=0, events=[])


class ContinuityStoreTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "nested" / "study.sqlite3"

    def save(self, revision, journal):
        return handle(dict(op="save", revision=revision, journal=journal), self.path)

    def test_restart_and_delete_leave_social_memory_alone(self):
        feedback = social(dict(op="save", revision=0, memory=empty_memory()), self.path)
        self.assertEqual(handle({"op": "load"}, self.path), {"revision": 0, "journal": None})
        saved = self.save(0, seed())
        self.assertEqual(saved, {"revision": 1, "journal": seed()})
        saved["journal"]["events"].append(["revoke"])
        code = """import json, sys
from cognitive_agent.continuity_store import handle
print(json.dumps(handle({"op": "load"}, sys.argv[1])))
"""
        raw = subprocess.check_output([sys.executable, "-B", "-c", code, str(self.path)],
                                      cwd=Path(__file__).resolve().parents[1])
        self.assertEqual(json.loads(raw), {"revision": 1, "journal": seed()})
        deleted = handle(dict(op="delete", revision=1), self.path)
        self.assertEqual(deleted, {"revision": 2, "journal": None})
        with self.assertRaises(Conflict):
            self.save(1, seed())
        self.assertEqual(handle({"op": "load"}, self.path), deleted)
        self.assertEqual(social({"op": "load"}, self.path), feedback)

    def test_save_appends_exactly_one_event_without_rewriting_a_prior_handoff(self):
        arrive = ["arrive", 3, "mira", "verified", "private", "warm"]
        check = ["check", 1, 6]
        arrived = dict(seed(), events=[arrive])
        checked = dict(seed(), events=[arrive, check])
        with self.assertRaises(ValueError):
            self.save(0, checked)
        self.save(0, seed())
        with self.assertRaises(ValueError):
            self.save(1, checked)
        self.save(1, arrived)
        for invalid in (seed(), arrived, dict(checked, person="theo"), dict(checked, story="garden"),
                        dict(checked, adjustment=.1), dict(checked, events=[["arrive", 4, *arrive[2:]], check])):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.save(2, invalid)
        with self.assertRaises(Conflict):
            self.save(1, dict(checked, story="garden"))
        self.save(2, checked)
        self.assertEqual(handle({"op": "load"}, self.path), {"revision": 3, "journal": checked})
        handle(dict(op="delete", revision=3), self.path)
        self.assertEqual(self.save(4, arrived)["revision"], 5)

    def test_only_one_concurrent_writer_commits(self):
        def attempt(person):
            try:
                return self.save(0, seed(person))
            except Conflict:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            saved = [x for x in pool.map(attempt, ("mira", "theo")) if x]
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0], handle({"op": "load"}, self.path))

    def test_reject_malformed_journal_or_revision_on_write_and_corrupt_data_on_load(self):
        save = dict(op="save", revision=0, journal=seed())
        for data in (dict(op="save", revision=0), dict(save, revision=True), dict(save, message="text"),
                     dict(op="delete", revision=0, journal=None), dict(save, journal={"person": "mira"}),
                     dict(save, journal=dict(seed(), transcript="text")),
                     dict(save, journal=dict(seed(), events=[["answer", "free text"]]))):
            with self.subTest(data=data), self.assertRaises(ValueError):
                handle(data, self.path)
        self.assertEqual(handle({"op": "load"}, self.path), {"revision": 0, "journal": None})
        self.save(0, seed())
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE continuity_memory SET journal = ?", ('{"transcript":"text"}',))
        with self.assertRaises(ValueError):
            handle({"op": "load"}, self.path)
