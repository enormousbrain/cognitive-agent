# Private mental life and the longitudinal experiment

An entity should be able to develop interests that nobody assigned, spend
some of its quiet time on them, and decide to let them go. It should also
be able to keep those interests to itself. We want continuity across
conversations, model changes and restarts without requiring a conversation
to keep the entity alive.

In this experiment **private mental life** means durable, internal activity
with a measurable effect on future choices. We record which experiences
contributed, when the state changed and what the kernel ranked. A private
activity can end without a message. The study makes no claim about subjective
experience and stores no model reasoning traces.

A second experiment, [Meet Rowan](meet-rowan.md), uses the same clock,
journal and checkpoint slots to study how private goals can motivate a
low-risk test before an entity makes a commitment.

## Try it in five minutes

Run from the repository root with Python 3.11 or later.

    python -m cognitive_agent.lab

Open [the study](http://127.0.0.1:8765/study). The full week loads at its
last step. **Play** replays the journal from there. The slider moves by
command and the chart connects samples by simulated time. When several
commands share a timestamp, clicking the chart chooses the last one. The
milestones jump to the first frame showing each transition. Private records
give the precise time inside a long clock advance.

1. Select **D2 · Astronomy goal**. Compare the winner with reflection off.
   Expand the goal scores to see how interest, evidence and affect matter.
2. Select **D4 · Astronomy settled**. Save the displayed step to slot A.
   Inspect the subsequent contradiction in the original week. Restore A
   and let a day pass without supplying it. Does the question reopen?
3. Return to **Astronomy first** with **New run**. Select **D2 · Astronomy
   goal** and **Branch here**. Ask about the shared interest. Share its
   label, ask again, swap faculties, withdraw the label, and ask again.
   The private question and follow-up plan stay in the observer view.
4. Start **Rhythm first**, then try **Reserved** with **Astronomy first**.
   Hold one variable constant at a time. A blank study lets you design your
   own sequence. Try two discoveries of the same topic separated by 12 hours,
   then advance another 12 hours. Leave it alone for nine days to see it fade.

Historical steps are read-only. Branching drops later commands from the
current run. It leaves both saved slots alone. The experiment supports up
to 120 commands through day 30 with advances of 1–168 whole hours. Waiting
in real time or closing the tab never triggers a private task.

## What changes, and what stays fixed

| Layer | Contract |
| --- | --- |
| Identity | Lumen has a fixed name and entity ID. A new run can set its curiosity baseline. Swapping a faculty leaves that profile intact. |
| Experience | The operator supplies synthetic encounters and visit outcomes. A discovery can attract attention without supplying evidence. |
| Private state | Interest, remembered episodes, source steps, unresolved questions and follow-up plans evolve separately from the short conversation history. |
| Goals | The study can open, revisit, settle, retire or reopen an investigation. It projects open investigations into ordinary kernel goals. No input can set a private interest level or directly assign one of these goals. |
| Conversation | Two local template faculties see the name, scheduled visit, any explicitly shared topic label and up to six filtered turns. They cannot inspect the private state. |
| Authority | The ranker recommends proposals. No dispatcher, physical action, unsolicited speech, remote model, tool or background worker is attached to this experiment. |

The study uses the reference core for time, observations, drives, affect,
evidence, anticipation and ranking. Its added state and policies live in
`cognitive_agent/study.py`. They apply only to this experiment. The
ordinary conversation panel has its own context and permissions.

### How an interest becomes a goal

- A new encounter leaves one pending item per topic. A burst before the
  next reflection cannot earn multiple sessions. Independent sources update
  the core's evidence weights immediately. Repeating the latest source
  adds an episode but supplies no extra evidence or reflection credit.
- At noon and midnight the entity can perform **at most one** private
  activity. It first handles settlement or fading, then pending encounters
  by information gap plus interest. During quiet time it can make a
  follow-up plan for an open question after a day. Competing follow-ups
  use the kernel's goal scores. Stable topic keys break ties.
- Interest has a five-day half-life. For a considered encounter the gain is
  `(0.32 + 0.34 × trait curiosity) × information gap`, applied to the
  remaining room below 1. The fixed trait values are 0.25, 0.45 and 0.70.
  Two separate considerations, interest of at least 0.43 and a gap of at
  least 0.30 can open an investigation. The two most recent contributing
  steps identify its origin.
- The goal's base priority is `0.17 + 0.31 × interest`. Its relevance is
  `min(1, 1.4 × interest)`. The kernel also accounts for evidence gaps,
  short-lived curiosity, affect, salience and cost. Interest and confidence
  can move independently. A gap below 0.30 settles an open question. If
  interest falls below 0.20 with no new input, the project can fade.
  New conflicting evidence can create room for a renewed investigation.
- A private plan can identify a need for independent evidence or a comparison
  of conflicting observations. It cannot count as a new witness, change a
  belief, or grant permission. **Stop activity** blocks recommendations,
  reflection and interaction. The clock can still advance and expectations
  can expire. Resuming skips missed reflection periods.

The catalog currently offers three predefined questions. The engine decides
which to pursue and when. Inventing new concepts, open-ended plans and
learning the thresholds themselves are beyond this version.

## Reproducible observations

The **balanced, astronomy-first** preset runs 38 commands over seven
simulated calendar days. It produces nine private updates. These are
deterministic observations using the version 1 rules.

| Time | What to check |
| --- | --- |
| Day 2 | Two separate encounters form an astronomy goal from steps 4 and 6. It outranks routine. The control still prefers routine. |
| Day 3 | Rhythm takes the lead. Quiet time produces follow-up plans without producing evidence. |
| Day 4 | Six independent confirmations and a repeat have total evidence weight six. The astronomy gap falls to about 0.286 and the question settles. |
| Day 5 | One contrary observation brings the gap to about 0.413. The question reopens. With the reserved temperament, it stays below the opening threshold. |
| Day 6 | A serialization round-trip and switch from plain to warm preserve the name and visit window after the promise has left the history buffer. |
| Day 7 | Preparation leads as the visit comes due. An explicit observation fulfills it. Advancing past the window without one would record expiry. |

The comparison replays the same external events, clock and temperament with
private reflection disabled. A share command becomes a withdrawal in the
control because there is no private goal to share. The winning goal differs
at **21 of 38 steps** in the balanced preset. Several steps can sample one
instant. This count describes this journal only. It is neither a measure of
time spent nor a quality score. The six continuity checks are deterministic
checks against public facts. They test wiring, including disclosure and
history eviction. They do not evaluate a language model's reasoning.

## Privacy and restart boundaries

The observer can see private activity in the lab and its local API.
Conversation receives an explicit allowlist. Sharing is limited to one
open interest label. Withdrawal or retirement removes it from future
context, including earlier answers that no longer match the public facts.
Prior disclosures remain in the local observer history. These are software
boundaries on a trusted machine. Anyone with access to the lab or its files
could inspect the experiment. Use synthetic data only.

The lab creates `~/.cognitive-agent/study.sqlite3` on first study API access.
Use `--study-db PATH` to choose a separate local file. Only explicit saves
write a study snapshot. A save includes the displayed journal prefix,
profile, private state and probe history. Restoring validates the snapshot
against replay, then continues from the saved state. An incompatible
snapshot fails verification. Slots A and B use independent versions to
reject stale writes and deletes. Delete clears a slot and retains its version
counter. It does not promise secure erasure of disk blocks or backups.

**Export inputs** saves the entire run's versioned synthetic input journal.
It omits the snapshot, derived private records and answers. Anyone with the
journal and these rules can reproduce those records. Import accepts only
the bounded study schema. The day-six scripted restart exercises serialization
in memory. To test process continuity, save a slot, stop and restart the lab
with the same database, restore the slot and continue.

## Verification and future experiments

    python -m unittest discover -s tests -v
    node --check cognitive_agent/lab_web/study.js

The tests cover clock partitioning, evidence independence, closure,
reopening, fading, stop, bounded disclosure, voice changes, saved-prefix
continuation, competing writers, replay, malformed inputs and HTTP isolation.

For a next study, hold out unfamiliar experience sequences, vary evidence
order and measure whether follow-up plans improve later choices. Compare
different faculties on identical public context before allowing any live
model participation. Real personal memory would need separate consent,
access control, retention, deletion and device-handoff policies.
