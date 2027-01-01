# Cognitive Lab

Run from the repository root with Python 3.11+:

    python -m cognitive_agent.lab --port 8765

Open http://127.0.0.1:8765. No installation, build, model, network service,
credentials or database required. The browser sends bounded, versioned
synthetic command journals to a loopback-only Python HTTP server. Every
evaluation starts from the same immutable synthetic profile and calls the
reference core's `initial_state`, `observe`, `advance`, `rank`,
`anticipation` and `belief_metrics`. JavaScript never calculates cognitive
state or goal scores. No action is dispatched.

## Talk to Lumen

Use [Talk to Lumen](http://127.0.0.1:8765/talk) for ongoing conversation and
voice validation. Follow the [experiment and validation guide](talk-to-lumen.md)
to replay a scenario, inspect a change in priorities and compare speech
delivery. Its ephemeral session is separate from the main lab journal and
the longitudinal study checkpoints.

## Meet Rowan

[Meet Rowan](http://127.0.0.1:8765/study#meeting) opens an interactive
trust experiment. Set the circumstances and observe Lumen’s decision,
the alternatives and the effect on its next opportunity to learn. See
[the experiment guide](meet-rowan.md) for a reproducible comparison.

## Longitudinal study

Choose **Longitudinal study** in the header to open a separate lab tab at
[/study](http://127.0.0.1:8765/study). Explore private goals, evidence,
quiet periods and commitment recall across days. This study has its own
input format, two local SQLite checkpoints and offline conversation probes.
See [Private mental life and the longitudinal experiment](longitudinal-study.md).

## Experiments

- **Novel discovery**: load the preset, watch investigation overtake routine;
  repeat the stimulus and observe diminishing novelty, then accelerate the
  clock and observe decay.
- **Evidence and contradiction**: add support from independent groups; use
  "Same source group" repeatedly to see bounded evidence mass. Contradict
  the claim and inspect probability, conflict, gap, and changing scores.
- **Upcoming event**: load the preset, step until the window opens, then
  fulfill or supply a verified contradiction. Alternatively advance past
  the window: expiry alone is not contradictory evidence. Observe the
  separate derived anticipation signals and prediction error.
- **Affective perturbation**: drag any drive/affect slider. This is a
  deliberately artificial lab-only intervention, logged separately from
  real core observations. The real ranker and decay then consume the
  perturbed state; the production observation API does not accept overrides.
- **Governance and switching**: expand a goal and simulate its start to see
  the incumbent penalty on alternatives. Inject progress or regression,
  toggle safety or stop, and watch the eligibility gate override scores.

Play advances logical time by 1, 10 or 60 seconds per one-second successful
tick. Pause, step +10s, or scrub any recorded journal position. Historical
positions are read-only; "Branch here" truncates the future after explicit
selection. The chart horizontal axis is event index (not elapsed time), and
the clock shows the selected sample. Import/export version-1 JSON scenarios
replays the journal rather than storing derived scores. The original experiment format uses fixed IDs, topic, prediction and valid
numeric/enumerated controls. Conversation support (increment 3) redacts text
and model identifiers from scenario exports while preserving approved
synthetic transitions.

## Scope and verification

First increment (historical): one fixed synthetic profile, one claim, three goals and
up to 600 commands per experiment. No persistence except explicit export,
no model, no real action, no authorization service, no remote deployment.
The host safety toggle is simulated, not a production permission grant.
Clock advances are explicit, not tied to wall time; missed UI ticks while
evaluating are not silently caught up. Goal scores are heuristics, not
calibrated probabilities; affect values are control signals.

Executed locally using Python 3.12:
`python -m unittest discover -s tests -v` — 32 passed (26 core/store,
6 lab); reducer parity, replay, evidence, anticipation, perturbation, limits,
HTTP assets and invalid request handling.
`node --check cognitive_agent/lab_web/app.js` — passed.
Browser automation was attempted, but the installed Chromium launcher
points to a missing executable; interactive rendering and browser-level
behavior are not verified in this environment.

## Decision inspector (increment 2)

Select any event in the journal (or scrub the replay cursor) to inspect the
exact preceding and resulting arbitration frames. The lab returns a
structured decision record derived from the real reducer and ranker:
command and journal step, clock, revision and cause, signal changes, belief
metrics, expectation transitions, active goal, stop and safety flags, goal
scores and eligibility before/after, score-term deltas, runner-up and margin.
The initial step has no preceding frame. A host gate may change selection
without changing the reducer revision; the journal step disambiguates this.
The inspector describes a **proposal**, not an executed action or an LLM's
private reasoning. No language model is involved in the arbitration itself.

Records are regenerated from the selected journal prefix; no second
persistent ledger or duplicated decision model is introduced. Existing
version-1 exports remain compatible. Branching discards the old future as
before, so save a scenario first if comparing alternatives.

### Later ideas recorded in increment 2

- Explicit model adapter decision records: model/version, authorized context
  references (not indiscriminate raw prompts), candidate structured actions,
  stated brief justification and uncertainty, validation and host approval,
  action delivery and measured outcome. Keep model-reported explanations
  distinct from verified causal evidence; never depend on hidden chain of thought.
- Durable scoped decision ledger, retention/redaction, version-pinned replay,
  separate exact recorded-output replay versus fresh model resampling.
- Side-by-side counterfactual branches and model comparisons; separate
  exploration from production state and always preserve governance.
- Optional heartbeat, sleep/wake consolidation, specialized faculties, and
  richer memory only after measurements justify the complexity.

Historical design context includes persistent Markdown cognitive state,
timestamped decision records, heartbeat, and inspection hooks; existing
entity and robotic experience-recording patterns motivate causal inspection.
A previously working interactive predecessor is recalled but not identified
in the available project inventory. Do not claim source parity or import
unverified/private code; revisit if the original artifact is recovered.

Increment 2 verification: Python 3.12 unittest suite — 36 tests passed
(four additional decision-inspection tests); JavaScript syntax check passed.
Browser appearance and interactive behavior still require manual verification.

## Conversation (increment 3)

See [Conversational faculties](model-adapter.md) for local configuration,
model swap experiments, the advisory output contract and current limitations.
The deterministic decision inspector remains independent of the model; each
model turn is recorded at the same clock and revision, while explicit
approval consumes a separate journal step.
