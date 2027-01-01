# Reference core v0.1

This increment implements the first offline slice of the architecture and roadmap.
It is newly written code inspired by the bounded reducer/governance separation in
Talking Box and the hardware-independent recommendations in Cyber Ferret. No
private source, production data, credentials, or deployment changes are included.

## Run

From the repository root, with Python 3.11+:

```sh
python -m cognitive_agent
python -m unittest discover -s tests -v
```

## Interfaces and invariants

- `Profile`: frozen canonical ID, display name, version, and trait baselines.
  Creation is explicit. A missing ID raises `UnknownEntity`; an existing ID
  cannot be silently overwritten or renamed. Model and device IDs are not
  stored as identity.
- `initial_state`, `observe`, `advance`: pure reducers returning independent
  JSON-compatible snapshots. All times are nonnegative integer seconds in
  an injected common epoch. Observe uses the supplied time, rejects backwards
  timestamps, and validates a small explicit semantic-event vocabulary.
- `Runtime(path, clock)`: an offline trusted-host API. `create(profile, goals)`,
  `snapshot(id)`, `ingest(id, event, expected_revision)`,
  `advance(id, expected_revision)`, `propose(id, governance)`.
  Profile and mutable state use different database columns; transactional
  writes serialize writers and atomically retain event receipts. An acknowledged
  state survives both a new runtime and a separate process opening the same file.
  An exact duplicate is a no-op even if the caller's revision is stale; conflicting
  event ID reuse is rejected. A nonduplicate mutation requires a matching revision.
- `rank(state, governance)` returns score components, eligibility reasons,
  revision and last cause. `propose` returns the highest eligible recommendation
  with positive utility or None. `revalidate(id, proposal, governance)` rechecks
  the exact revision-bound recommendation against current state and host grants;
  it does not hold a dispatch lease. The local host supplies capabilities and positive safety, privacy
  and wellbeing checks, defaulting to deny. Only the narrow synthetic capability
  vocabulary (routine, investigate, prepare) is allowed; no action is dispatched.
  Host authorization is deliberately distinct from cognition and cannot be
  modified by a semantic observation.

## Example

```python
from cognitive_agent import Profile, Goal, Governance, Runtime

clock = lambda: 100
runtime = Runtime("sample.sqlite", clock)
runtime.create(Profile("sample", "Sample"),
               [Goal("explore", "investigate", .2, "claim")])
event = {
    "id": "observation-1", "entity_id": "sample", "at": 100,
    "kind": "evidence",
    "data": {"topic": "claim", "source": "sensor-a",
             "group": "independent-a", "supports": True, "quality": .8},
}
runtime.ingest("sample", event, expected_revision=0)
grant = Governance(frozenset({"investigate"}), safety_clear=True,
                   privacy_clear=True, wellbeing_clear=True)
print(runtime.propose("sample", grant))
# A later process opens the same file and calls snapshot("sample").
# It must not call create() again.
```

Event kinds:

| Kind | Data fields |
|---|---|
| stimulus | topic, novelty, relevance (both numeric in [0,1]) |
| evidence | topic, source, group, supports, quality |
| expect | id, prediction, start, end, confidence, desirability, importance, optional goal_id |
| resolve | id, outcome, optional covered (boolean; must be true for contradicted) |
| progress | goal_id, progress |
| goal_started | goal_id (host-confirmed, not an authorization or dispatch) |
| stop / resume | empty object (trusted host-confirmed signals only) |

The envelope contains id, entity_id, at, kind, data. Only already-validated,
non-private semantic observations should reach this core. The host must
verify outcome coverage: a contradiction is specifically rejected without
explicit `covered: true`. It is not enough to let an expectation expire. Stop
is latched in persistent state and clears the active goal; even otherwise
valid grants cannot override it. Only a host-confirmed resume clears the
latch, and that does not grant permission. Older local schema-1 snapshots
without the additive topics, active-goal or stopped fields are read using
empty/false defaults. There is no production migration.

## Cognition

Evidence retains provenance, polarity and relative quality. Each independence
group contributes at most one unit of combined support/opposition. Repeated
same-quality observations from a group add no mass; one source cannot relabel
itself into a different group for the same topic. The Beta(1,1) estimator
returns probability, mass, posterior standard deviation and a heuristic gap
that combines spread and conflicting evidence. This is an illustrative
binary model, not a calibrated truth estimator. Source independence is a
trusted input, not inferred or authenticated.

The slow drive and affect variables decay exponentially toward baselines
(900-second and 120-second half-lives respectively). New evidence generates
bounded interest/surprise, information gained reduces curiosity and raises
satisfaction, conflict raises uncertainty; goal progress or regression feeds
affect back into scoring. Curiosity, topic gap and relevance contribute to
investigation score. A distinct stimulus event raises topic-specific salience,
which relaxes with the affect half-life. Repeat strength decreases geometrically
and the salience is not repeatedly accumulated, while independent contradictory
evidence can renew it. Goal ranking exposes this novelty contribution and a
small switching penalty (0.08) away from a still-eligible, positive active goal
reported by the trusted host. A completed or stopped goal clears the incumbent.
These are initial heuristics, not learned psychology or formal information gain.
No user attention or engagement metric exists.

Expectations are separate objects with an inclusive time window and one
terminal state: fulfilled, contradicted, cancelled or expired. A time advance
after the exclusive expiry boundary marks expiry once, with no invented
observations. Anticipation is derived from elapsed time, probability, desirability
and importance; excitement, caution and curiosity are independently visible and
linked preparation goals receive an explicit score term. Verified resolution
records prediction error and affect; belief evidence is a separate explicit
observation, not automatically inferred from an absence.

## Verification

Executed with Python 3.12.16:
- `python -m unittest discover -s tests -v`: **26 passed**, 0 failures (including six additional focused regression tests).
- `python -m cognitive_agent`: success. Synthetic demonstration: initial
  recommendation investigate; after 1 independent observation, probability
  .667 and gap .612; after 10, probability .917 and gap .199, recommendation
  routine; after 35, probability .973 and gap .068. Reopening the database
  returned the same name and revision 35. Without grants no proposal is returned.

Tests cover exact replay, decay step invariance, immutable profiles, conflicting
IDs, entity isolation, a separate process reopening the database, competing
writers, rollback after injected SQLite failure, hard gates, evidence correlation,
contradiction, differing profile baselines, anticipation, explicit outcomes and
expiry. The follow-up regression tests also verify explicit negative-outcome
coverage, topic-specific habituation and decay, goal-switch inertia, durable
stop/resume across restart, stale proposal and revoked-grant revalidation,
nonpositive utility and additive local snapshot defaults. All fixtures are synthetic.

## Limits / next increment

- This is a local host library, NOT an authenticated multi-tenant service.
  SQLite is a disposable reference adapter, not a second production identity
  database. No Supabase schema migration, live Jerry access, session leases,
  handoff, or network endpoints have been implemented.
- Persistent snapshots retain receipt hashes and evidence records, but not a
  complete append-only journal; replay requires the original supplied events
  and clock sequence. No retention policy, durable scoped memory, relationship
  graph, cross-device auth or schema migration is included.
- Goal definitions are fixed at creation; scores are heuristic, not empirically
  calibrated; richer hysteresis/dwell beyond the initial switching penalty, dependency graphs, richer information gain,
  explicit resolution-to-evidence links and an inspector UI remain open.
- No action dispatcher, physical control, autonomous scheduler, voice or LLM
  integration. The host must check authority again at actual dispatch.
- Only trusted local files are supported. The store is not encrypted or
  hardened against a malicious database editor. The host must manage privacy,
  provenance, clock discipline, and access separately. Raw snapshots and
  diagnostic score rows are trusted-host data, not disclosure-safe client
  projections. Only prefiltered non-private observations should enter this
  prototype; it does not implement scoped memory or authenticated session
  grants. A model must not emit accepted authority or stop/resume events directly.

Next: durable journal + richer goal arbitration, cognitive lab on the exact
same reducer, then evaluate adapter parity and a separately reviewed
Supabase migration against the existing Talking Box service.
