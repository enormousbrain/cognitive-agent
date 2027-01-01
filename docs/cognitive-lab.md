# Cognitive Lab v1

Run from the repository root with Python 3.11+:

    python -m cognitive_agent.lab --port 8765

Open http://127.0.0.1:8765. No installation, build, model, network service,
credentials or database required. The browser sends bounded, versioned
synthetic command journals to a loopback-only Python HTTP server. Every
evaluation starts from the same immutable synthetic profile and calls the
reference core's `initial_state`, `observe`, `advance`, `rank`,
`anticipation` and `belief_metrics`. JavaScript never calculates cognitive
state or goal scores. No action is dispatched.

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
replays the journal rather than storing derived scores. Export is synthetic
by construction: fixed IDs, topic, prediction and valid numeric/enumerated
controls; no free-text inputs, private source, or production data.

## Scope and verification

First increment: one fixed synthetic profile, one claim, three goals and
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
