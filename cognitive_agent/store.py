"""Local transactional reference store. Not an authenticated network service."""
from dataclasses import asdict
import json
import sqlite3

from .core import Profile, advance, canonical, initial_state, observe, rank


class Conflict(RuntimeError):
    pass


class UnknownEntity(KeyError):
    pass


class Runtime:
    """Trusted host API; each operation opens its own SQLite transaction.

    Clock returns integer logical seconds in a shared epoch. An application may
    use a virtual clock or inject wall time; backward time is rejected.
    """
    def __init__(self, path, clock):
        if str(path) == ":memory:":
            raise ValueError("use a file-backed database")
        self.path = path
        self.clock = clock
        with self._connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS entities (
                id TEXT PRIMARY KEY, profile TEXT NOT NULL, state TEXT NOT NULL
            )""")

    def _connect(self):
        # sqlite context manager commits/rolls back but does not close itself.
        return _Connection(self.path)

    @staticmethod
    def _read(db, entity_id):
        row = db.execute("SELECT profile, state FROM entities WHERE id=?", (entity_id,)).fetchone()
        if row is None:
            raise UnknownEntity(entity_id)
        profile = Profile(**json.loads(row[0]))
        state = json.loads(row[1])
        if state["schema"] != 1 or state["entity_id"] != profile.entity_id or entity_id != profile.entity_id:
            raise ValueError("incompatible or inconsistent persisted state")
        return profile, state

    def create(self, profile, goals=()):
        state = initial_state(profile, self.clock(), goals)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM entities WHERE id=?", (profile.entity_id,)).fetchone():
                raise Conflict("entity already exists; load it instead")
            db.execute("INSERT INTO entities VALUES (?, ?, ?)",
                       (profile.entity_id, canonical(asdict(profile)), canonical(state)))
        return self.snapshot(profile.entity_id)

    def snapshot(self, entity_id):
        with self._connect() as db:
            profile, state = self._read(db, entity_id)
            return {"profile": asdict(profile), "state": state}

    def _apply(self, entity_id, expected_revision, transform):
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            profile, state = self._read(db, entity_id)
            next_state = transform(profile, state)
            if next_state == state:
                return {"profile": asdict(profile), "state": state}
            if type(expected_revision) is not int or expected_revision != state["revision"]:
                raise Conflict("stale revision")
            db.execute("UPDATE entities SET state=? WHERE id=?",
                       (canonical(next_state), entity_id))
            return {"profile": asdict(profile), "state": next_state}

    def ingest(self, entity_id, event, expected_revision):
        if event["at"] > self.clock():
            raise ValueError("observation from future")
        return self._apply(entity_id, expected_revision,
                           lambda p, s: observe(p, s, event))

    def advance(self, entity_id, expected_revision):
        now = self.clock()
        return self._apply(entity_id, expected_revision, lambda p, s: advance(p, s, now))

    def propose(self, entity_id, governance):
        rows = rank(self.snapshot(entity_id)["state"], governance)
        return next((r for r in rows if r["eligible"] and r["score"] > 0), None)

    def revalidate(self, entity_id, proposal, governance):
        """Check a proposal against current state and freshly supplied host grants.

        This is a read-time check, not an atomic dispatch or an execution lease.
        The host must advance its clock and enforce authorization at dispatch.
        """
        if not isinstance(proposal, dict) or proposal.get("entity_id") != entity_id:
            return False
        return proposal == self.propose(entity_id, governance)


class _Connection(sqlite3.Connection):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        try:
            return super().__exit__(*args)
        finally:
            self.close()
