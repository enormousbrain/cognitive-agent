# Cognitive Agent

A model-independent runtime for persistent AI entities.

The entity is not its language model, conversation, device, voice, or UI. It is a durable identity and evolving cognitive state that can be instantiated, attached to different embodiments, and resumed across sessions. Language models are replaceable faculties used when useful, not the clock or source of authority for the entity.

## Hosted developer beta

Start at [enormousbrain.com/entities](https://enormousbrain.com/entities). Redeem an invitation with a passkey, create an entity and try the playground. Open **Integrations** to issue a scoped API key and copy a connection example. The hosted console and remote MCP server require no local lab.

- [Enrollment and invitations](docs/hosted-auth.md)
- [Hosted API and key rotation](docs/hosted-api.md)
- [Python and Node integration](docs/hosted-sdk.md)
- [Remote and local MCP](docs/mcp.md)
- [Operations, data handling and limits](docs/cloud.md)
- [Free beta and optional subscriptions](docs/hosted-billing.md)

## Build an entity locally

Run `python -m cognitive_agent.lab` and open [the developer console](http://127.0.0.1:8765/entities). [Configure an entity](docs/console.md), compare model and voice routes, or [try voice attunement](docs/attunement.md) in My entities.

Use [the v1 API and Python SDK](docs/api.md) with a scoped key. The [API-only host](docs/public-host.md) keeps operator controls out of its routes.

[Connect a local coding assistant](docs/mcp.md) using the optional read-first MCP server. Client setup and runnable integrations are in [examples/mcp](examples/mcp).

Try [Lil-Bot](docs/lil-bot.md) in the playground, open the [display simulator](http://127.0.0.1:8765/lilbot), or connect the Python bridge to a dedicated display.

## Core mechanisms

- Identity, principles, capabilities and permissions.
- Persistent goals and drives; curiosity is a first-class intrinsic drive.
- Bounded emotional variables, inertia, decay and two-way coupling with goal priorities.
- Evidence-weighted beliefs, provenance, uncertainty, contradictions and knowledge value.
- Anticipation of future outcomes, temporal expectations and prediction error.
- Episodic memory, perceptions, attention, relationships and action selection.
- A deterministic, observable state update loop and explicit embodiment adapters.

An event changes beliefs, drives and emotions; these change goal priorities; selected actions produce observations; observations revise expectations. This feedback loop should remain testable without an LLM.

```mermaid
flowchart LR
  P[Perception / event] --> B[Evidence and beliefs]
  B --> C[Curiosity and information value]
  B --> A[Anticipation]
  A --> E[Emotional state]
  C --> E
  C --> G[Goal arbitration]
  E --> G
  G --> X[Authorized action]
  X --> P
  G --> E
  I[Principles and permissions] --> G
  T[Clock] --> A
  T --> E
```

## Intended developer interface

Conceptual future service API (the Python reference is below):

```ts
const entity = await runtime.loadOrCreate({ id, profile });
await entity.ingest(observation);
await entity.advanceTo(clock.now());
const state = await entity.snapshot();
const proposal = await entity.proposeAction();
await runtime.authorizeAndDispatch(proposal, authorizedAdapter);
```

A browser, voice client, or robot can attach as a session to the same authorized entity ID. Each entity has independent state. A device change is an attachment/handoff, not a new identity or an automatic permission transfer.

## Design and development

- [Runtime architecture](docs/architecture.md): state contracts, causal loop, epistemic model, emotional dynamics, continuity and safety.
- [Implementation roadmap](docs/roadmap.md): extraction strategy, initial milestones, cognitive laboratory and acceptance experiments.

**Status:** runnable offline Python reference core; service integration is still a proposal. No production changes.

## Run the reference core

Python 3.11+; no third-party packages, credentials, model or network required.

```sh
python -m cognitive_agent
python -m unittest discover -s tests -v
```

The demo creates a disposable local entity, supplies synthetic corroboration,
shows how curiosity changes its goal recommendation, and reopens its SQLite
snapshot. [Reference implementation notes](docs/reference-core.md) describe the
actual API, storage contract, test results and limitations.

## Run the Cognitive Lab

```sh
python -m cognitive_agent.lab
```

Open http://127.0.0.1:8765. The local browser lab runs the actual Python
reducer, with synthetic experiments, a controllable clock, live ranked
proposals, affect and curiosity controls, evidence and expectation inspection,
and a replayable event journal. See [Cognitive Lab](docs/cognitive-lab.md).

The conversation panel includes an offline deterministic mock and supports
operator-configured HTTP model faculties. To select real models without
changing the cognitive engine, see [Conversational faculties](docs/model-adapter.md).

### Entity Studio

Open [What Stays With Me](http://127.0.0.1:8765/studio#stays). Sol and
Nova hear the same story. After 40 more exchanges, a model swap and three
days away, see what each chooses to bring up. Try swapping their histories
or asking for quiet. [Experiment guide and private opt-in](docs/what-stays.md).

Open [Hearing myself](http://127.0.0.1:8765/studio#hearing) for a month of
voice rehearsals. Choose **Hear rehearsals**, then change Mira's request on
day 16. Compare each entity's personal preference with the voice it uses
for Mira. Supply `--organism-web /path/to/organism/web` for audio. Without
the renderer you can explore a labelled example with saved measurements.
See [the listening guide](docs/entity-studio.md#hearing-myself).

Open [Entity Studio](http://127.0.0.1:8765/studio) and choose **Becoming · 30 days**.
Lumen and Sol start with the same traits and voice. Click **Hear evolution**
to compare the same sentence at turning points. At day 30 select **Self-portraits**
and **Hear both**. Open **Memory & identity** to see which experiences each
kept and how they influenced voice trials. Try **Becoming · Swap histories**
or **Becoming · Same experiences** to check the cause.

Voice choices use a deterministic estimate of expressive fit. A compatible
Organism checkout supplies distinct timbres. Local English browser speech
can approximate pitch and pace. The experiment also works silently.

Try **A name of my own** to compare an adopted name with a private nickname.
See [the shared host and experiment guide](docs/entity-studio.md) for the
Python API, memory boundaries and controls. All Studio inputs are synthetic.

### Talk to Lumen

Open [Talk to Lumen](http://127.0.0.1:8765/talk) for a conversation with a
live cognitive observer. Start in Offline mode or choose a configured model.
Use the [conversation validation guide](docs/talk-to-lumen.md) when changing
Cognitive Agent behavior. It covers the paired robot experiment, duplex
Organism speech, the Chimera renderer and protected preview checks.

Choose **Compare profiles** for the [initiative experiment](docs/initiative.md).
Give three versions of Lumen an identical pause. Adjust curiosity, caution
or social confidence to see who asks, waits or keeps a question private.
Use **Feedback** to compare encouragement, a neutral reply, an interruption
and a request for quiet. Enable **Initiative** to try one profile live.

### Private conversations across devices

On a configured protected preview, open **My entities** in Entity Studio
or **Private memory** in Talk to Lumen. Create two entities alongside Lumen.
Give each a different experience, change its model and voice, then sign in
on your phone and choose **Test recall**. Each has its own editable journal,
social confidence and learned voice. Use the updated preview on both devices.
[Setup, privacy and the two-device trial](docs/private-lumen.md#my-entities).

Choose **Adaptive** and **Learn from spoken replies** to hear how its speaking
style changes in conversation. In **Finding my voice**, compare the same
sentence before and after a change. [Try the voice handoff](docs/private-lumen.md#finding-my-voice).

### Will Lumen pick up an unfinished conversation?

Open [Continuity](http://127.0.0.1:8765/continuity). Mira is trying wider
feet on a wobbly robot. Run the handoff from a simulated laptop to a phone
three days later and wait for Lumen to decide whether to ask about it.
Compare all seven return days, try a different account or move to a shared
room. The [experiment guide](docs/continuity.md) covers identity checks,
saved trials and how social confidence changes the decision.

### How does Lumen change with different people?

Open [Social development](http://127.0.0.1:8765/social) to compare 30 days
with Mira, Rowan and Theo. Change their response patterns, inspect a day,
then save the experience and try a live conversation with the same person.
The [experiment guide](docs/social-development.md) explains the learning
rule, storage choices and a reproducible change of heart.

### Follow an entity over a week

Open [Longitudinal study](http://127.0.0.1:8765/study) in the running lab.
See when Lumen forms a private goal, changes its mind, and recalls a promise
after a restart and a voice change. Branch from a milestone to change the
experience. Each week includes a comparison with reflection disabled.

The [experiment guide](docs/longitudinal-study.md) covers the design, a
reproducible week, local checkpoints and privacy limits. This experiment
uses synthetic inputs and offline faculties exclusively.

### Can curiosity make an entity more cautious?

[Meet Rowan](http://127.0.0.1:8765/study#meeting) at a simulated puzzle
workshop. Rowan wants to borrow Lumen’s only optical reader. Change the
available evidence, future lesson value and permissions. Watch Lumen decide
whether to check a return record, risk a practice card, keep the reader or
lend it. Then test what Lumen can actually learn at the next lesson.

See [the experiment and results](docs/meet-rowan.md).
