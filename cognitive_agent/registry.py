"""One signed-in owner's private Studio. The existing RPC leases the whole row.

A profile belongs to exactly one conversation. The host alone chooses IDs
and resolves models. Editing a binding never rebuilds or copies a journal.
"""
from dataclasses import asdict, dataclass, field
import json
import re
import unicodedata
from uuid import uuid4

from . import personal, voice_memory
from .core import Profile
from .models import ChatCompletionsFaculty, exact, text_field
from .private_store import Fault
from .study import study_profile

DEFAULT = study_profile("balanced")
LIMIT = 3
# The existing JSONB column allows 128 KiB. Reserve the original 90 KB
# Lumen budget and space for all three voice profiles, settings and a return.
JOURNAL_BYTES = 15_000
VOICES = ("own", "Velvet", "Moth", "Giant", "Goblin", "Ghost", "Android")


def _require(ok):
    if not ok:
        raise ValueError("Invalid entity registry")


def _size(value):
    return len(json.dumps(value, ensure_ascii=False, allow_nan=False).encode())


def _name(raw):
    name = unicodedata.normalize("NFC", text_field(raw, 32).strip())
    _require(name and name[0].isalpha() and all(c.isalpha() or c in " .-'’" for c in name))
    return name


@dataclass(frozen=True)
class Settings:
    model: str = "mock"
    voice: str = "own"
    rate: float = 1.35

    def __post_init__(self):
        _require(re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", self.model))
        _require(self.voice in VOICES)
        _require(type(self.rate) in (int, float) and .75 <= self.rate <= 1.75
                 and round(self.rate * 20) / 20 == self.rate)

    @classmethod
    def parse(cls, raw, faculties=None):
        exact(raw, {"model", "voice", "rate"})
        cfg = cls(**raw)
        # A temporarily unavailable model must not prevent reattachment.
        if faculties is not None and cfg.model != "mock":
            _require(isinstance(faculties.get(cfg.model), ChatCompletionsFaculty))
        return cfg


@dataclass
class Member:
    profile: Profile
    settings: Settings = field(default_factory=Settings)
    memory: dict = field(default_factory=personal.empty)
    voice: dict | None = None

    def summary(self):
        rows = self.memory["entries"]
        return dict(id=self.profile.entity_id, name=self.profile.name,
                    curiosity=self.profile.curiosity, energy=self.profile.energy,
                    settings=asdict(self.settings), count=len(rows),
                    lastAt=rows[-1]["at"] if rows else None)

    def store(self):
        return dict(profile=asdict(self.profile), settings=asdict(self.settings),
                    memory=self.memory, voice=self.voice)

    def trim(self):
        if self.profile != DEFAULT:
            while len(self.memory["entries"]) > 1 and _size(self.memory) > JOURNAL_BYTES:
                self.memory["entries"].pop(0)
            _require(_size(self.memory) <= JOURNAL_BYTES)


class Registry:
    def __init__(self):
        self.members = {DEFAULT.entity_id: Member(DEFAULT)}
        self.active = DEFAULT.entity_id
        self.pending = None

    @property
    def current(self):
        return self.members[self.active]

    @property
    def legacy(self):
        return len(self.members) == 1 and self.current.settings == Settings()

    def inspect(self):
        return dict(active=self.active, limit=LIMIT,
                    entities=[e.summary() for e in self.members.values()],
                    recognition=personal.recognition(self.current.memory))

    def create(self, data, faculties):
        if len(self.members) >= LIMIT:
            raise Fault(409, "limit")
        name = _name(data["name"])
        if any(m.profile.name.casefold() == name.casefold() for m in self.members.values()):
            raise Fault(409, "name")
        profile = Profile(uuid4().hex, name, data["curiosity"], data["energy"])
        self.members[profile.entity_id] = Member(profile, Settings.parse(data["settings"], faculties))
        self.active = profile.entity_id

    def select(self, entity_id):
        if entity_id not in self.members:
            raise Fault(409, "stale")
        self.active = entity_id

    def remove(self):
        _require(self.active != DEFAULT.entity_id)
        del self.members[self.active]
        self.active = DEFAULT.entity_id

    def pack(self):
        self.current.trim()
        if self.legacy:
            result = dict(version=1, memory=self.current.memory, pending=self.pending)
            if self.current.voice is not None:
                result["voice"] = self.current.voice
        else:
            result = dict(version=2, active=self.active, pending=self.pending,
                          entities=[e.store() for e in self.members.values()])
        _require(_size(result) <= 131072)
        return result

    @classmethod
    def restore(cls, row):
        reg = cls()
        data = row["data"]
        if data is None:
            return reg
        _require(type(data) is dict and type(data["version"]) is int)
        if data["version"] == 1:
            exact(data, {"version", "memory", "pending"} | ({"voice"} if "voice" in data else set()))
            reg.current.memory = personal.validate(data["memory"])
            reg.current.voice = voice_memory.validate(data.get("voice"))
        else:
            exact(data, {"version", "entities", "pending", "active"})
            _require(data["version"] == 2 and type(data["entities"]) is list
                     and 1 <= len(data["entities"]) <= LIMIT)
            reg.members.clear()
            names = set()
            for raw in data["entities"]:
                exact(raw, {"profile", "settings", "memory", "voice"})
                exact(raw["profile"], asdict(DEFAULT))
                profile = Profile(**raw["profile"])
                key, name = profile.entity_id, profile.name
                _require(name == _name(name) and name.casefold() not in names and key not in reg.members)
                _require(profile == DEFAULT if not reg.members else re.fullmatch("[a-f0-9]{32}", key))
                names.add(name.casefold())
                member = Member(profile, Settings.parse(raw["settings"]),
                                personal.validate(raw["memory"]), voice_memory.validate(raw["voice"]))
                _require(profile == DEFAULT or _size(member.memory) <= JOURNAL_BYTES)
                reg.members[key] = member
            _require(data["active"] in reg.members)
            reg.active = data["active"]
        pending = data["pending"]
        if pending is not None:
            exact(pending, {"at", "device", "topic", "question"})
            _require(type(pending["at"]) is int and 0 <= pending["at"] <= row["now"])
            _require(re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", pending["device"]))
            _require(pending["topic"] in personal.LABELS)
            text_field(pending["question"])
            reg.pending = pending
        return reg
