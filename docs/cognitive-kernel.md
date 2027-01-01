# Cognitive kernel architecture

**Status:** architectural direction with an offline reference reducer, local
store, Cognitive Lab, conversational faculty adapter and an experimental
faculty ranker. Not a production robot OS, consciousness claim, or migration
of any existing entity.

## Entity continuity is the product invariant

The kernel is an operating-system-like layer for cognition, not a general
purpose hardware OS. An entity is its canonical identity and durable state
evolving under a versioned transition contract. Its LLM, device, voice,
sensors and actuators are replaceable resources. Swapping a model, even
mid-conversation, must not silently rewrite identity, knowledge, promises,
personality or permissions. A replaced body does not create a new entity.

| Invariant across ordinary faculty swaps | Individual state that evolves | Replaceable faculties |
| --- | --- | --- |
| Entity ID and profile version | Learned memories and scoped relationships | Language models, large or small |
| Transition rules and time semantics | Drives, bounded affect and expectations | Reasoning/planning and perception |
| Evidence/provenance and revision contracts | Beliefs, information gaps, goals, progress | Retrieval, recognition and expressive voice |
| Governance and explicit migration semantics | Learned task/faculty performance estimates | Browser, voice and robot embodiments |

"Invariant" means preserved across swaps, not that the kernel version must
never change. Deliberate trait or rule changes require explicit versioning,
authorization, replay/migration checks and an audit trail. Identity and
store semantics must not depend on prompt wording or provider model IDs.

## Logical layers

```mermaid
flowchart TD
  I[Authorized events and explicit clock] --> K
  subgraph K[Cognitive kernel]
    S[Canonical identity and durable state]
    D[Evidence, beliefs, drives, affect and anticipation]
    G[Goal arbitration]
    S --> D --> G
    G --> N[Typed faculty need]
  end
  N --> R[Faculty arbitration]
  H[Host grants, privacy, deadlines and budgets] --> R
  F[Faculty registry and measured capabilities] --> R
  R --> A[Dispatch revalidation and lease]
  H --> A
  A --> M[Replaceable model or non-model faculty]
  M --> V[Validate structured result and provenance]
  V --> I
  V --> E[Embodiment adapter and independent safety]
  E --> I
```

The kernel determines *what matters*. A faculty selector determines *which
resource could help*. An authorized host determines *whether a request can
actually be sent or an action performed*. These are separate decisions.
Model-reported explanations are not proof of what caused a decision. Keep
actual score terms, event provenance and observed outcomes.

The reference kernel already supports deterministic observations, explicit
time, decaying affect, habituation, evidence groups, expectation resolution,
goal ranking and a stop latch. The local SQLite reference store handles
continuity. The lab is synthetic and intentionally uses one fixed profile.

The conversational faculty contract presently exposes advisory responses,
one optional observation/expectation proposal and a model-reported summary.
It is selected manually and uses explicit operator approval. No faculty
can grant itself access, change its identity, manufacture verified evidence,
or dispatch tools.

## Faculty registry and typed need

Future host-owned capability manifests should include stable faculty ID,
implementation/model/version, supported task modalities, invocation contract,
privacy/data locality and permitted scope, availability, latency percentiles,
cost units and maximum charge, energy estimates, context limits, calibration
and recent measured performance. Credentials remain in host configuration,
never in entity state, prompts or portable exports. A registry entry is not
a permission grant.

A typed need describes the goal/revision it serves, operation, complexity,
information value, urgency, task-specific minimum reliability, sensitivity,
deadline, expected resource ceiling, inputs and allowable output schema.
A user message, scheduled expectation or eligible goal may produce a need.
The need generator must be bounded and inspectable; a model may suggest a
need but cannot authorize it. The current experiment accepts an explicit
operator request rather than inferring needs autonomously from chat.

## Faculty arbitration: first experiment

`cognitive_agent.routing.recommend` is pure and model-independent. It accepts
a state snapshot, host governance, typed `Need`, faculty specs and routing
policy. The lab includes six **illustrative** faculties: fast local language
model, deep local model, deep remote model, local vision, memory retrieval
and expression. These are hypothetical inventories and not associated with
the actual selectable conversational endpoints. Their estimates and normalized
costs are not benchmarks, dollars or real permissions.

1. Use the actual core ranker to determine the top eligible positive goal.
2. Filter faculty eligibility by stop, safety, privacy, wellbeing, whether
   any goal is eligible, host-granted IDs, supported task, data locality,
   simulated remote permission, deadline and cost ceiling. A denied faculty
   cannot win, regardless of estimated utility.
3. Score task fit, capacity relative to complexity, reliability, latency,
   monetary-resource proxy and compute-energy proxy. Goal-linked
   anticipation can raise effective urgency. Investigation-linked curiosity
   increases the weight on capacity; uncertainty likewise increases capacity
   weight, caution increases reliability weight, and low energy increases
   resource penalties. These are bounded heuristics, not a learned router.
4. Stable ID breaks ties; return all candidates, reasons and score terms.
   If no positive eligible faculty exists, recommend none; never attempt an
   implicit fallback or silently relax a constraint.

Specifically, the prototype uses effective urgency = max(request urgency,
maximum linked expectation excitement + caution). Investigation capacity
weight receives a 0.20 × curiosity bonus. Capacity is scored with complexity
and uncertainty; under-capacity is penalized. Other terms are visible in the
lab. The explicit cost ceiling is min(request budget, host policy ceiling).
The default synthetic host ceiling is .5 and simulated remote access is off.

Cost/energy/latency are illustrative independent proxies. They are not
measured likelihoods or actual charge guarantees. Capacity shortfall is a
soft penalty here so a quick low-capacity option may win under a short
deadline; actual high-consequence tasks must impose hard adequacy/reliability
requirements or ask for clarification rather than pretend to be solved.
Stop and safety remain hard gates. This first prototype does not dispatch.

### Experiment in the lab

Run `python -m cognitive_agent.lab`. Under **Faculty arbitration experiment**,
select a task, complexity, urgency, local-only mode, abstract cost ceiling,
deadline and simulated remote permission; click Evaluate request. Change
drives, goals or expectations using the other panels. Rankings update with
the actual reducer state and are reproducible by scrubbing the journal.
Faculty request entries change lab routing parameters, not entity state or
actual model consent. Scores are decomposable, not probabilities.

Observed synthetic examples with the default profile:

| Request | Recommended faculty |
| --- | --- |
| Routine reasoning, complexity .3, 3000ms | fast-local |
| Complex reasoning, complexity 1, 10000ms, simulated remote grant | deep-remote |
| Same complex request, local-only | deep-local |
| Same complex request with 300ms deadline | fast-local (under-capacity penalty visible) |
| Retrieval request | memory-local |
| 10ms deadline for reasoning | none |

A synthetic remote grant does not select a real endpoint, transmit any
information, enable auto-calls or consent to costs. The existing model
selector remains manually controlled. A routing record is regenerated from
the selected journal prefix without invoking any faculties.

## Next gates before automatic invocation

- **Route a real registry, not invented performance numbers.** Measure
  per-task adequacy, calibrated errors, latency percentiles, interruption
  responsiveness, actual usage and local compute limits. Low-quality
  unverified model output cannot update evidence or its own reliability.
  Record validated outcomes and separate estimates by provider/model/version.
- **Decision vs dispatch.** Bind an invocation proposal to entity ID,
  revision, need ID, faculty version, allowed scope, payload hash, deadline,
  budget reservation and idempotency key. Atomically revalidate grants,
  opt-in, stop, current revision and quotas at dispatch; invalidate stale
  proposals; cancel in-flight work on stop and suppress late output. Actual
  price/usage requires a spending ledger and operator-configured ceiling.
- **Plan and escalation.** A cheap local faculty can handle routine needs,
  request deeper reasoning on uncertainty or failure, combine image/voice/
  memory facets through independently validated outputs, or ask a human.
  Limit hops, retries, tool calls and elapsed time; forbid routing cycles,
  hidden background calls and self-amplifying curiosity. Compare the value
  of additional work against deadline and cost. No next-model fallback
  without explicit scope and remaining budget.
- **Evaluation.** Replay identical snapshots with different candidate
  manifests; compare selection, task quality, latency, costs, continuity and
  refusal/clarification when no resource qualifies. Use a held-out suite of
  synthetic tasks and blinded evaluation. Distinguish exact recorded output
  replay from model resampling.
- **Embodiment.** Keep duplex speech scheduling, interrupt/cancel, watchdogs
  and physical fail-safes on deterministic local paths. Route expensive
  cognitive work asynchronously; a language model never drives a motor
  control loop or overrides a safety interlock.
- **Persistence and portability.** Host-specific inventories, permissions
  and credentials never migrate with identity. Migrate versioned entity
  state and authorized memory through explicit import/export and scope
  review, preserving receipts, commitments and isolation.

This is a staged path toward an entity choosing faculties in service of its
own goals without turning the kernel into a self-authorizing agent.

## Verification

Python 3.12 locally: 49/49 tests passed (43 previous, 6 faculty-routing
tests). Covered task selection, complexity/urgency, locality, budget and
deadline gates, governance, no state mutation, non-LLM tasks, signal
coupling, anticipation, stable ties, replay and invalid inputs.
JavaScript syntax check passed. Browser rendering/interaction unverified
in this environment; no actual model, production records, robot commands,
provider budgets or services accessed by routing experiments.
