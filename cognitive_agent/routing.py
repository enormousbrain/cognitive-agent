"""Pure faculty arbitration. Recommendations only; no adapter calls or grants."""
from dataclasses import dataclass

from .core import Governance, anticipation, rank, unit, identifier

TASKS = frozenset({"conversation", "reasoning", "perception", "retrieval", "expression"})


@dataclass(frozen=True)
class Need:
    task: str = "conversation"
    complexity: float = .3
    urgency: float = .3
    private: bool = False
    budget: float = .5
    deadline_ms: int = 3000

    def __post_init__(self):
        if self.task not in TASKS:
            raise ValueError("unknown faculty task")
        for value in (self.complexity, self.urgency, self.budget):
            unit(value)
        if type(self.private) is not bool:
            raise ValueError("private must be boolean")
        if type(self.deadline_ms) is not int or not 1 <= self.deadline_ms <= 60_000:
            raise ValueError("deadline must be 1–60000ms")


@dataclass(frozen=True)
class FacultySpec:
    id: str
    kind: str
    tasks: frozenset[str]
    local: bool
    capacity: float
    reliability: float
    latency_ms: int
    cost: float
    energy: float

    def __post_init__(self):
        identifier(self.id)
        identifier(self.kind)
        if not isinstance(self.tasks, frozenset) or not self.tasks or not self.tasks <= TASKS:
            raise ValueError("invalid faculty tasks")
        if type(self.local) is not bool or type(self.latency_ms) is not int or self.latency_ms <= 0:
            raise ValueError("invalid faculty locality or latency")
        for value in (self.capacity, self.reliability, self.cost, self.energy):
            unit(value)


@dataclass(frozen=True)
class RoutingPolicy:
    allowed: frozenset[str] = frozenset()
    remote_allowed: bool = False
    max_cost: float = 0

    def __post_init__(self):
        if not isinstance(self.allowed, frozenset):
            raise ValueError("faculty grants must be immutable")
        for key in self.allowed:
            identifier(key)
        if type(self.remote_allowed) is not bool:
            raise ValueError("remote grant must be boolean")
        unit(self.max_cost)


def recommend(state, governance: Governance, need: Need, faculties, policy: RoutingPolicy):
    """Rank host-described faculties against an explicit need and current kernel state.

    Costs, capacity and reliability are normalized estimates, not prices or guarantees.
    Eligibility gates are independent of scores. No automatic dispatch or retries.
    """
    specs = tuple(faculties)
    if len({f.id for f in specs}) != len(specs):
        raise ValueError("duplicate faculty")
    selected_goal = next((r["goal_id"] for r in rank(state, governance)
                          if r["eligible"] and r["score"] > 0), None)
    curiosity = state["drives"]["curiosity"]
    energy = state["drives"]["energy"]
    affect = state["affect"]
    linked = [signals for key, signals in anticipation(state).items()
              if state["expectations"][key].get("goal_id") == selected_goal and selected_goal is not None]
    anticipation_pressure = max((v["excitement"] + v["caution"] for v in linked), default=0)
    urgency = max(need.urgency, anticipation_pressure)
    # Goal and affect modulate priorities but never widen access or cost limits.
    info_weight = .20 * curiosity if selected_goal and state["goals"][selected_goal]["capability"] == "investigate" else 0
    rows = []
    for f in specs:
        reasons = []
        if governance.stop or state["stopped"]:
            reasons.append("stop")
        if not governance.safety_clear:
            reasons.append("safety")
        if not governance.privacy_clear:
            reasons.append("privacy")
        if not governance.wellbeing_clear:
            reasons.append("wellbeing")
        if selected_goal is None:
            reasons.append("no_eligible_goal")
        if f.id not in policy.allowed:
            reasons.append("faculty_not_granted")
        if need.task not in f.tasks:
            reasons.append("unsupported_task")
        if not f.local and (need.private or not policy.remote_allowed):
            reasons.append("remote_not_allowed")
        if f.cost > min(need.budget, policy.max_cost):
            reasons.append("budget")
        if f.latency_ms > need.deadline_ms:
            reasons.append("deadline")
        terms = {
            "task_fit": 1.0 if need.task in f.tasks else 0.0,
            "capacity": (.15 + .85 * need.complexity + info_weight + .1 * affect["uncertainty"]) * f.capacity,
            "under_capacity": -max(0, need.complexity - f.capacity),
            "reliability": (.25 + .35 * affect["caution"]) * f.reliability,
            "latency": -(.10 + .65 * urgency) * min(1, f.latency_ms / need.deadline_ms),
            "cost": -(.35 + .20 * (1 - energy)) * f.cost,
            "energy": -(.10 + .55 * (1 - energy)) * f.energy,
        }
        rows.append({"id": f.id, "kind": f.kind, "local": f.local, "eligible": not reasons,
                     "reasons": reasons, "score": sum(terms.values()), "terms": terms})
    rows.sort(key=lambda r: (not r["eligible"], -r["score"], r["id"]))
    return {"goal": selected_goal, "effective_urgency": urgency,
            "selected": next((r["id"] for r in rows if r["eligible"] and r["score"] > 0), None),
            "candidates": rows}


# Illustrative lab inventory, NOT measurements, installed models, or grants.
SYNTHETIC_FACULTIES = (
    FacultySpec("fast-local", "language model", frozenset({"conversation", "reasoning"}), True, .55, .80, 220, .02, .15),
    FacultySpec("deep-local", "language model", frozenset({"conversation", "reasoning"}), True, .88, .87, 1600, .04, .75),
    FacultySpec("deep-remote", "language model", frozenset({"conversation", "reasoning"}), False, .98, .9, 1100, .38, .12),
    FacultySpec("vision-local", "perception", frozenset({"perception"}), True, .80, .82, 420, .02, .35),
    FacultySpec("memory-local", "retrieval", frozenset({"retrieval"}), True, .85, .9, 80, .01, .06),
    FacultySpec("voice-local", "expression", frozenset({"expression"}), True, .82, .88, 120, .01, .18),
)
