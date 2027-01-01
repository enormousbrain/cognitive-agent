"""Trusted, in-process host for persistent, body-independent conversations.

Use one runtime as the writer. The host authenticates people and bodies, supplies
opaque event IDs, and owns the clock, transcripts, adapters and snapshot storage.
Snapshots are private checkpoints, never client inputs or authorization.
"""
from __future__ import annotations

from contextlib import contextmanager
from copy import copy
from dataclasses import asdict, dataclass, field, replace
from hashlib import sha256
import re
from threading import RLock

from . import becoming, initiative, social
from .core import Governance, Profile, canonical, identifier, unit
from .lumen import Conversation
from .models import text_field


def _name(value):
    """Accept one short name from the host, never a prompt, bio or transcript."""
    if (not isinstance(value, str) or not 1 <= len(value) <= 32
            or not all(part.isalpha() for part in re.split("[-'’]", value))):
        raise ValueError("Expected one name of up to 32 letters with optional hyphens or apostrophes")
    return value


@dataclass(frozen=True)
class _Proposal:
    event_id: str
    digest: str
    name: str


@dataclass
class _Relationship:
    conversation: Conversation
    receipts: dict[str, str] = field(default_factory=dict)
    outcomes: list[str] = field(default_factory=list)
    preferred_name: str | None = None
    development: becoming.Development = field(default_factory=becoming.Development)

    def presentation(self, entity):
        """Read-only speech projection. Neither the profile nor memory is renamed."""
        name = self.preferred_name or entity.preferred_name
        if name is None:
            return self.conversation, "canonical"
        voice = copy(self.conversation)
        voice.profile = replace(entity.profile, name=name)
        return voice, "relationship" if self.preferred_name else "entity"

    def estimate(self, baseline):
        # One explicit assessment per encounter. Never infer approval from a
        # delivery, silence, or a report about the world.
        return social._estimate([[outcome] for outcome in self.outcomes], baseline)

    def snapshot(self):
        return {"conversation": self.conversation.snapshot(),
                "receipts": self.receipts.copy(), "outcomes": self.outcomes.copy(),
                "preferred_name": self.preferred_name, "development": self.development.snapshot()}

    @classmethod
    def restore(cls, data, profile):
        if (not isinstance(data, dict)
                or set(data) - {"preferred_name", "development"} != {"conversation", "receipts", "outcomes"}):
            raise ValueError("Invalid relationship checkpoint")
        conversation = Conversation.restore(data["conversation"], Governance())
        receipts, outcomes = data["receipts"], data["outcomes"]
        if (conversation.profile != profile or not isinstance(receipts, dict)
                or not all(identifier(k) and isinstance(v, str) and len(v) == 64
                           for k, v in receipts.items())
                or not isinstance(outcomes, list) or len(outcomes) > social.MAX_SESSIONS
                or not all(isinstance(o, str) and o in social.WEIGHTS for o in outcomes)):
            raise ValueError("Invalid relationship checkpoint")
        name = data.get("preferred_name")
        development = becoming.Development.restore(data.get("development"), conversation.state["time"])
        return cls(conversation, receipts.copy(), outcomes.copy(), _name(name) if name is not None else None,
                   development)


@dataclass
class _Entity:
    profile: Profile
    confidence: float
    relationships: dict[str, _Relationship] = field(default_factory=dict)
    preferred_name: str | None = None
    preferred_voice: str = becoming.DEFAULT
    # Only the trusted host can set the following. Never serialize these.
    people: frozenset[str] = frozenset()
    naming_people: frozenset[str] = frozenset()
    bodies: dict[str, Governance] = field(default_factory=dict)
    active: Attachment | None = None
    pending: _Proposal | None = None

    def handoff(self, attachment=None):
        self.active = attachment
        self.pending = None


def _ids(values):
    if isinstance(values, str):
        raise ValueError("Expected a collection of identifiers")
    return frozenset(identifier(value) for value in values)


class EntityRuntime:
    """A single writer with one revocable attachment per entity.

    Each (entity, person) has its own logical seconds, starting at zero. A host
    using a shared clock should advance the scope on return by the time away.
    """

    def __init__(self):
        self._entities = {}
        self._lock = RLock()

    def profile(self, entity_id):
        with self._lock:
            return self._entities[entity_id].profile

    def register(self, profile: Profile, *, people, bodies, governance: Governance, confidence=None,
                 naming_people=()):
        """Create or reauthorize an identity. New grants invalidate old handles.

        Each body's supported capabilities can only narrow the host grant.
        The profile and baseline confidence are fixed at first registration.
        Only naming_people can approve or clear a name shared with other people.
        """
        if not isinstance(profile, Profile) or not isinstance(governance, Governance):
            raise ValueError("Expected an entity profile and host governance")
        people = _ids(people)
        naming_people = _ids(naming_people)
        if not naming_people <= people:
            raise ValueError("Naming authority requires access to this entity")
        grants = {identifier(body): replace(governance, allowed=governance.allowed & _ids(caps))
                  for body, caps in bodies.items()}
        with self._lock:
            entity = self._entities.get(profile.entity_id)
            if confidence is None:
                confidence = entity.confidence if entity else initiative.PRESETS["balanced"]["confidence"]
            confidence = unit(confidence)
            if entity is None:
                entity = self._entities[profile.entity_id] = _Entity(profile, confidence)
            elif (entity.profile, entity.confidence) != (profile, confidence):
                raise ValueError("Cannot overwrite an identity or change its baseline")
            entity.people, entity.bodies, entity.naming_people = people, grants, naming_people
            entity.handoff()

    def revoke(self, entity_id):
        """Withdraw access and output ownership without erasing memory."""
        with self._lock:
            entity = self._entities[entity_id]
            entity.people, entity.bodies, entity.naming_people = frozenset(), {}, frozenset()
            entity.handoff()

    def attach(self, entity_id, person_id, body_id) -> Attachment:
        """Only a successful handoff supersedes the previous attachment."""
        with self._lock:
            entity = self._entities.get(identifier(entity_id))
            grant = entity.bodies.get(identifier(body_id)) if entity else None
            if (grant is None or identifier(person_id) not in entity.people or grant.stop
                    or not (grant.privacy_clear and grant.safety_clear and grant.wellbeing_clear)
                    or "routine" not in grant.allowed):
                raise PermissionError("Attachment not authorized")
            scope = entity.relationships.get(person_id)
            if scope is None:
                scope = _Relationship(Conversation(entity.profile, grant))
                entity.relationships[person_id] = scope
            scope.conversation.governance = grant
            entity.handoff(Attachment(self, entity_id, person_id, body_id, grant.allowed))
            return entity.active

    def snapshot(self):
        with self._lock:
            return {"version": 1, "entities": {
                key: {"profile": asdict(e.profile), "confidence": e.confidence,
                      "preferred_name": e.preferred_name, "preferred_voice": e.preferred_voice,
                      "relationships": {person: scope.snapshot()
                                        for person, scope in e.relationships.items()}}
                for key, e in self._entities.items()}}

    @classmethod
    def restore(cls, data):
        """Load a trusted JSON checkpoint. Call register again before attaching."""
        runtime = cls()
        if (not isinstance(data, dict) or set(data) != {"version", "entities"}
                or type(data["version"]) is not int or data["version"] != 1
                or not isinstance(data["entities"], dict)):
            raise ValueError("Unsupported runtime checkpoint")
        for key, record in data["entities"].items():
            if (not isinstance(record, dict)
                    or set(record) - {"preferred_name", "preferred_voice"} != {"profile", "confidence", "relationships"}
                    or not isinstance(record["relationships"], dict)):
                raise ValueError("Invalid entity checkpoint")
            try:
                profile = Profile(**record["profile"])
            except TypeError:
                raise ValueError("Invalid profile in entity checkpoint") from None
            if profile.entity_id != key:
                raise ValueError("Checkpoint identity mismatch")
            entity = _Entity(profile, unit(record["confidence"]))
            entity.preferred_voice = becoming.preset(record.get("preferred_voice", becoming.DEFAULT))
            if record.get("preferred_name") is not None:
                entity.preferred_name = _name(record["preferred_name"])
            for person, scope in record["relationships"].items():
                entity.relationships[identifier(person)] = _Relationship.restore(scope, profile)
            runtime._entities[key] = entity
        return runtime


@dataclass(frozen=True, eq=False)
class Attachment:
    """Ephemeral handle. Only the current handle may inspect or change a scope.

    Each mutation takes a stable, opaque event ID unique to this relationship.
    It returns True on success, False on an exact retry and raises ValueError
    on conflicting reuse. Finish a pending turn with delivered(), passing the
    actual heard prefix and cut=True for interruption or cancellation.
    """

    _runtime: EntityRuntime
    entity_id: str
    person_id: str
    body_id: str
    capabilities: frozenset[str]

    @contextmanager
    def _current(self):
        # Keep ownership checks and state transitions atomic across handoffs.
        with self._runtime._lock:
            entity = self._runtime._entities[self.entity_id]
            if entity.active is not self:
                raise PermissionError("Attachment is no longer active")
            yield entity, entity.relationships[self.person_id]

    def detach(self):
        with self._current() as (entity, _):
            entity.handoff()

    def view(self):
        """Private host inspector. Give a speech adapter context() instead."""
        with self._current() as (entity, scope):
            relationship = scope.estimate(entity.confidence)
            voice, source = scope.presentation(entity)
            return {**voice.view(), "entity_id": self.entity_id,
                    "naming": {"scope": source, "pending": entity.pending.name if entity.pending else None},
                    "person_id": self.person_id, "body_id": self.body_id,
                    "capabilities": sorted(self.capabilities), "awaiting": scope.conversation.awaiting,
                    "relationship": relationship, "confidence": relationship["confidence"]}

    def sense_self(self):
        """Private interoception for the host. Never forward this to a speech adapter."""
        with self._current() as (entity, scope):
            return scope.development.sense(self.view(), entity.preferred_voice, self.capabilities)

    def voice(self):
        """Audition the current choice without updating it or starting playback."""
        with self._current() as (entity, scope):
            return scope.development.voice(entity.preferred_voice, self.capabilities)

    def consider(self, turns, traits, quiet):
        """Evaluate a pause with the host's scoped session history. No dispatch."""
        with self._current() as (entity, scope):
            confidence = scope.estimate(entity.confidence)["confidence"]
            return initiative.decide(scope.conversation, turns, dict(traits, confidence=confidence), quiet)

    def context(self):
        with self._current() as (entity, scope):
            if not scope.conversation.awaiting:
                raise ValueError("No pending reply")
            voice, _ = scope.presentation(entity)
            return voice.context()

    def reply(self):
        """Preview the offline faculty. Only delivered() records playback."""
        with self._current() as (entity, scope):
            if not scope.conversation.awaiting:
                raise ValueError("No pending reply")
            voice, _ = scope.presentation(entity)
            return voice.reply()

    def _apply(self, event_id, kind, *args):
        """A retry remains a no-op across a handoff, clock change or restart."""
        identifier(event_id)
        digest = sha256(canonical([kind, *args]).encode()).hexdigest()
        with self._current() as (entity, scope):
            if kind in ("confirm_name", "forget_name"):
                if args[0] not in ("relationship", "entity"):
                    raise ValueError("Expected relationship or entity naming scope")
                if args[0] == "entity" and self.person_id not in entity.naming_people:
                    raise PermissionError("Shared naming requires host approval")
            # Even the proposal receipt stays out of checkpoints until confirmed.
            pending = entity.pending
            prior = pending.digest if pending and pending.event_id == event_id else scope.receipts.get(event_id)
            if prior is not None:
                if prior != digest:
                    raise ValueError("Event ID reused with different payload")
                return False
            conversation = scope.conversation
            if kind == "hear":
                if conversation.awaiting:
                    raise ValueError("Finish or cancel the pending delivery first")
                conversation.hear(*args)
            elif kind == "delivered":
                if not conversation.awaiting:
                    raise ValueError("No pending reply")
                text_field(args[0], empty=True)
                conversation.delivered(*args)
                if ("develop" in self.capabilities and "investigate" in self.capabilities
                        and args[0].strip() and not args[1]):
                    entity.preferred_voice = scope.development.reflect(
                        conversation, entity.preferred_voice, self.capabilities)
            elif kind == "advance":
                conversation.advance(*args)
                scope.development.expire(conversation.state["time"])
            elif kind == "listener":
                if "develop" not in self.capabilities:
                    raise PermissionError("Development disabled")
                scope.development.listener = None if args[0] is None else becoming.preset(args[0])
            elif kind == "feedback":
                outcome, = args
                if not isinstance(outcome, str) or outcome not in social.WEIGHTS:
                    raise ValueError("Unknown social outcome")
                scope.outcomes.append(outcome)
                del scope.outcomes[:-social.MAX_SESSIONS]
            elif kind == "propose_name":
                if pending:
                    raise ValueError("A name is already awaiting confirmation")
                entity.pending = _Proposal(event_id, digest, _name(args[0]))
                return True
            elif kind in ("confirm_name", "forget_name"):
                target = entity if args[0] == "entity" else scope
                if kind == "confirm_name":
                    if not pending:
                        raise ValueError("No name proposed during this visit")
                    target.preferred_name = pending.name
                    scope.receipts[pending.event_id] = pending.digest
                else:
                    target.preferred_name = None
                entity.pending = None
            scope.receipts[event_id] = digest
            return True

    def hear(self, event_id, message):
        return self._apply(event_id, "hear", message)

    def delivered(self, event_id, text, cut=False):
        return self._apply(event_id, "delivered", text, cut)

    def advance(self, event_id, seconds):
        return self._apply(event_id, "advance", seconds)

    def feedback(self, event_id, outcome):
        return self._apply(event_id, "feedback", outcome)

    def listener_preference(self, event_id, preset):
        """One person's opinion. Clear with None. Only future deliberations can use it."""
        return self._apply(event_id, "listener", preset)

    def propose_name(self, event_id, name):
        """Stage one host-approved candidate for this visit only."""
        return self._apply(event_id, "propose_name", name)

    def confirm_name(self, event_id, scope="relationship"):
        """Confirm an explicit choice. Sharing requires a separate naming grant."""
        return self._apply(event_id, "confirm_name", scope)

    def forget_name(self, event_id, scope="relationship"):
        """Remove this preference and discard any outstanding proposal."""
        return self._apply(event_id, "forget_name", scope)
