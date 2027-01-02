# Implementation roadmap

## 0 — Inventory and preserve behavior

Before extraction, inventory existing entity services and robot control code across both development accounts. The reviewed source already provides these patterns; access to live deployment data is not established.
- Talking Box V6: Supabase memory and current-state migration, bounded state deltas and offline settling; anticipation exists as a scalar. Preserve legacy memory records and state during migration.
- Talking Box motivation: deterministic drive/affect transitions, goals, capability filtering, and separate governance. Current motivation store is process-local: durable snapshots and replay are a priority.
- Talking Box epistemics: tentative recognition is not verified identity; scoped disclosure and verified-recipient social messaging. Preserve this boundary; do not mistake it for a general evidence-weighted world belief model.
- Cyber Ferret: hardware-free semantic event consumption, bounded curiosity/caution/energy/boredom and scored recommendations; deterministic physical safety remains outside the cognitive runtime.
- Rover Duplex: retain low-latency local turn control, interruption, phrase scheduling and delivered-word history.
- Organism: existing expressive speech intents, prosody controls and self-monitoring can render bounded cognitive expression intent. Speech rendering is separate from emotion state; a model may propose but cannot silently rewrite the entity.
- Future perception/world-model integration is optional, not a launch dependency.

Audit exact existing APIs, schemas, tests, licenses, live migration status and data ownership before changing a deployed service. Do not copy private code or data into this public repository without permission. Preserve source services until parity and rollback are demonstrated.

## 1 — Durable identity and deterministic core

Local implementation: the offline Python reducers and transactional SQLite
reference store are runnable. See [Reference core](reference-core.md) for
verified tests, actual interfaces, and the remaining production boundaries.
Proposed implementation: Python standard-library reference core first, based on existing Python state reducers; JSON contracts for JS and other clients. Confirm language and packaging before implementation. Define versioned profile/state/event, pure reducer, explicit clock, baseline settings, isolated in-memory store and conformance fixtures. Add transactional persistent storage adapter after reviewing existing Supabase schema/RLS; avoid a second competing source of truth.

Identity is canonical configuration, not a search result or generated memory. A name, traits and stable entity ID must survive model swaps, process restart, device handoff and context truncation; a missing profile should return an explicit unavailable state, never invent a replacement identity. A deliberate rename is an authenticated configuration change with an audit trail. Store profile separately from mutable beliefs and affect. Persist acknowledged updates atomically with revision and event IDs. Legacy migration must be idempotent and reversible, keep original IDs and preserve privacy scopes.

Acceptance: snapshot/load yields identical core state; restart recovers canonical name and commitments; a different entity sees no inherited data; duplicate events are no-ops; simulated elapsed time is deterministic; output explanations identify cause and revision. Test failed writes and concurrent/stale clients. No production change before migration tests pass.

## 2 — Evidence, curiosity and anticipation

Local implementation: evidence grouping, posterior confidence and uncertainty,
topic salience/habituation, timed expectation outcomes, initial goal-switch
penalty and persistent stop are implemented and tested. Calibration and a richer
event ledger remain next increments; the initial lab is implemented below.

Add evidence provenance, correlated-source groups, confidence and uncertainty, topic-specific information gaps, habituation and information-value scoring. Add explicit event/window expectations and outcomes; preserve any legacy anticipation scalar as aggregate feature, not evidence of an outstanding expectation. Connect surprise, satisfaction, frustration and curiosity to goal scores; update affect from goal progress. Add decay, switching hysteresis, eligibility and governance enforcement.

Acceptance scenarios:
1. One independent observation nudges a belief; repeated copies have diminishing/no additional impact; independent quality evidence increases evidence mass; contradiction reopens uncertainty.
2. Novel phenomenon outranks a routine goal when relevant and permitted; repeated known stimuli lose novelty; resolution restores the earlier priority.
3. Upcoming event produces anticipation, reaches its window, resolves once and updates predictions; a missed unobserved event does not fabricate contradiction.
4. Escalating curiosity cannot override stop, protected information, safety or disabled capabilities.
5. Separate profile baselines produce coherent different choices from identical inputs.

## 3 — Cognitive laboratory

Local implementation: [Cognitive Lab v1](cognitive-lab.md) is runnable with
synthetic scenarios, replay and live scoring. Browser-level QA remains unverified
in the available environment.

Continue developing the local visual experiment runner using the actual reducer with injected virtual time; use a timeline, goal score breakdown, evidence and uncertainty inspection, affect curves, expectations, event editor, pause/step/accelerate and replay. Start with synthetic data and no model credentials. Export redacted scenarios; verify reproducibility, stable tie-breaking and resistance to rapid goal oscillation.

## 4 — Expressive conversational embodiment

First adapter: browser and existing full-duplex conversational pipeline with Organism. Keep fast and slow paths separate. Fast path handles capture, overlap, interruption, model streaming and speech scheduling locally where possible. Slow path integrates semantic events and durable state. Use bounded expression values to drive supported intents, word emphasis, pace, pitch and pause; user preferences and stop controls win. Feed only completed/actually delivered speech and optional privacy-scoped self-monitoring measurement back into state. No background recording or hidden model calls.

Measure acknowledgement/correction accuracy, time from interruption to silence, first-token/first-audio latency, persistence overhead and continuity after reload; compare to existing duplex baseline. Require no added database round trip in the urgent interruption path. Verify that a model switch does not create a different identity.

## 5 — Shared entity service and handoff

The [Continuity experiment](continuity.md) exercises one synthetic episode
across two simulated devices. It tests permission, silence and stale updates.
The [private Studio pilot](private-lumen.md#my-entities) adds authenticated
handoff for Lumen and two custom entities per account. Each has independent
model and voice settings. [What Stays With Me](what-stays.md) adds selective,
opt-in memory beyond the recent journal and a controlled comparison of two
listeners. Real-device validation, separate storage and leases
per entity, developer credentials and robot clients remain open.

Expose authenticated load/create/attach, observation ingestion, advance, action proposal and snapshot endpoints. Integrate with existing entity service and storage, not a disconnected parallel production identity. Define session leases, scope, revision conflict handling, transactional outbox and authorized adapters. Migrate one test entity first, then add opt-in handoff across browser and physical voice clients. Deployments and databases require separate review.

Acceptance: start a conversation on one device, resume on another with the same name, goals, anticipation and authorized history; interruption cancels stale output across devices; connection loss/reattach does not erase state; expired leases cannot speak; unauthorized cross-entity reads fail.

## 6 — Robot and perception adapters

Integrate high-level action proposals for robotics while retaining independent safety interlocks, physical watchdogs and operator control. Later evaluate richer visual representations only if useful. No autonomous hardware commands in the initial cognitive laboratory.

## Non-goals and status

The first offline reference core exists; the shared production service is still a proposed design, not a live migration. No claim of consciousness; emotion variables are control signals. No optimization for retention, dependency, or replacing human relationships. No public exposure of personal memory, deployment credentials or raw transcripts.
