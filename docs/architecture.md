# Runtime architecture (draft)

See [Cognitive kernel architecture](cognitive-kernel.md) for the layered
architecture, invariants across model swaps, and the faculty arbitration experiment.

## Separation of concerns

An entity is a persistent identity plus state. A session is a temporary, authorized attachment to that entity. Models, sensory adapters, expressive rendering and physical control are interchangeable. The runtime neither claims subjective experience nor requires a model to simulate feelings. Affect names describe inspectable control variables.

| Component | Responsibility |
|---|---|
| Identity and profile | Stable ID, traits, baseline drives, versioned principles |
| Governance | Non-bypassable permission, privacy, safety and user control checks |
| Cognition | Perceptions, evidence, beliefs, goals, drives, affect, anticipation |
| Runtime/store | Ordered idempotent events, snapshots, elapsed time, session ownership |
| Faculties | Optional model inference, retrieval, perception, expressive delivery |
| Embodiment | Input/output adapter; local real-time control and hard safety |

## State contracts

Initial types (language-neutral; exact serialization to be decided):
- EntityProfile: id, profileVersion, drive baselines, affect response rates, principle references.
- EntityState: revision, lastAdvancedAt, drives, affect, goals, beliefs, anticipations, working context, memory references.
- Observation: id, occurredAt, receivedAt, source, scope, kind, payload or reference, quality.
- Evidence: id, claimId, polarity, strength, sourceId, independenceGroup, observedAt, scope, provenance.
- Belief: claim, prior, supporting and contradictory evidence references, confidence, effective evidence mass, last revision.
- Anticipation: id, prediction, outcome distribution or confidence, time window or trigger, importance, goal linkage, status, resolution.
- Goal: id, kind, base priority, progress, status, dependencies, costs, eligibility, reason codes.
- ActionProposal: goalId, expected information gain or utility, permitted capability, bounded parameters, rationale, state revision.
- ExpressionIntent: content reference, intent, arousal, valence, urgency, emphasis, pace; explicit safe range. An adapter may ignore unsupported fields.

Keep authenticated authority and permissions separate from inferred identity, relationships and memories. Scope input and disclosure before creating model context. No affect or belief may grant authority.

## Deterministic cycle

Advance to a supplied logical time, apply ordered observations, update beliefs and prediction outcomes, compute drive and affect changes, rescore goals, apply governance, and emit an auditable recommendation. Action execution is an external authorized step; receipt and outcome become subsequent observations. External model proposals are recorded as inputs, not silently inserted into the reducer. Replay uses recorded inputs and configuration versions.

Time passes without model calls. Decay toward trait baselines with an elapsed-time-based exponential update; bound values, time and event influence. Persist wall-clock timestamps for restart; use monotonic time within running processes. On resume, advance analytically and process due expectations once. No invented offline experiences. Autonomous work is opt-in and subject to budgets, quiet periods, stop controls and capability limits.

## Curiosity and evidence

Maintain a distinction between epistemic confidence and global affective confidence. One observation may be strong but repeated copies of a claim do not constitute independent corroboration. A simple initial binary belief estimator can use a Beta prior, effective supporting mass and opposing mass. Group correlated sources, deduplicate event IDs, cap group contribution, weight quality/relevance, retain contradictory evidence. Confidence is the estimated probability of the claim; total effective mass and uncertainty interval separately reflect evidential strength. Use domain-specific models later; never treat the estimate as guaranteed ground truth.

Curiosity is topic-specific (information gaps), alongside a baseline curiosity drive. Estimate prospective information value from expected uncertainty reduction, relevance to active goals, novelty and practical cost. Novelty alone does not mean truth or importance. A useful first heuristic is expected information gain times relevance and an exploration weight, plus bounded novelty and surprise bonuses, minus costs and repeated unsuccessful effort. Report the components separately. Stable, well-supported knowledge usually reduces demand for redundant investigation; surprising contradictions and newly discovered subquestions can renew it. Repeated stimuli habituate. Do not reward time spent interacting, attention captured or dependence.

## Anticipation and affect

Track pending expectations and their trigger/window, confidence, desirability and importance. Approaching desirable outcomes can raise excitement; undesirable outcomes can raise caution; uncertain outcomes can raise curiosity. Resolution creates a prediction error and an evidence event only when appropriate. Missing an expected event is not always contradictory evidence: check observation coverage. Mark expired, cancelled, fulfilled and contradicted separately. One expectation resolves once.

Define affect as bounded, decaying signals (interest, excitement, uncertainty, satisfaction, frustration, surprise, caution). Drives are slower motivations; trait baselines tune distinct entities. Affect changes goal scores and goal progress/failure changes affect. Use bounded impulses, separate time constants, dwell times and margin-based switching to avoid oscillation. Keep affective causes and goal-score breakdowns for inspection.

Proposed arbitration: hard eligibility first; rank eligible goals by base priority + bounded drive, affect, anticipation and information-value contributions - cost and switching penalty. Apply governance again to proposals before dispatch. User stop, wellbeing, authenticated authority, privacy and physical safety are constraints, not weights. No abandonment, guilt, exclusivity or engagement/retention optimization. Curiosity does not authorize invasive sensing, private access or unsolicited contact.

## Handoff and duplex embodiment

Sessions attach to the same durable entity only after authorization. Revisions, idempotency keys and optimistic concurrency prevent stale writers from overwriting state. A scoped session handoff transfers the appropriate conversational context and output ownership, not credentials or unrelated memory. One active speaking lease by default; other clients may observe only if permitted. Record output actually delivered, not all generated text.

Real-time speech uses a fast path: microphone/recognition, local overlap classification, turn-taking, cancellation, phrase buffering and Organism playback remain outside the slow cognitive loop. The runtime provides a small state/goal/expression snapshot; do not make every audio frame or acknowledgement wait on inference or remote persistence. Committed turn and playback events enter the durable slow path. An acknowledgement may permit continuation, a correction interrupts it immediately; late responses must not leak after cancellation. Stop always yields. Optional perception adapters may deliver confidence-scored observations; a future visual/world-model adapter is not required for the first release.

## Laboratory

Run a virtual clock with pause, step, speed and explicit event injection. Show current drives/affect, goal ranks and score contributions, evidence and confidence over time, pending/resolved expectations, selected and rejected actions, and chronological causal trace. Profiles can share code but never implicitly share records. Test same recorded scenario with different profiles and models. Keep inspection access scoped and support redaction/deletion.
