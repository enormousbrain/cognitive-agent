# Entity Studio

For a conversation you can resume on another device, choose **My entities**
on a configured protected preview. [Try the two-entity handoff](private-lumen.md#my-entities)
with your own profiles, models and voices. The signed-in workspace starts
separately from the synthetic experiments below.

## Local experiments

In [What Stays With Me](what-stays.md), Sol and Nova decide which detail
of the same story deserves a longer life. Compare their decisions after
the working journal rolls over, swap histories and explore a return where
both remember the story and only one asks about it.

Run `python -m cognitive_agent.lab` and open [Entity Studio](http://127.0.0.1:8765/studio).
No keys or external services are needed. Lumen and Sol are independent lab
identities. They start with identical drives, initiative traits, a confidence
baseline of 0.55, the same permissions and no memories. Each has its own clock
kept in sync by the experiment.

## Hearing myself

What happens when the way I like to sound differs from what you like to hear?
Run `python -m cognitive_agent.lab --organism-web /path/to/organism/web`
with a compatible Organism checkout, then open
[Hearing myself](http://127.0.0.1:8765/studio#hearing). You can also select
**Hear them rehearse** in Studio. The view opens on day 30.

1. Press **Hear rehearsals**. Both start on Velvet. The tour plays a
   selection of actual trials, ending with each entity's private choice.
   The waveform and pitch trace follow the sound being played.
2. Choose a day in **Private choices over time**. **Compare takes** plays
   the previous preference followed by the challenger from the most recent
   trial. A dot marks adoption. A trial can fail. **Intention & measurements**
   compares the current personal preference with the acoustic target.
3. Switch **Mira's request** between Velvet, Giant, Moth and **No feedback**.
   From day 16 the second row shows what each would use with Mira. A second
   Listen button appears when that performance differs. Use **Hear both
   choices** to compare the two entities' personal preferences at any point.
4. Use **Same experiences** to give both Lumen's history. **Swap histories**
   keeps the IDs in place and exchanges the experiences. Replaying a take
   or changing the request cannot award a vote.

### Observed example

The bundled reference readings came from nine synthetic renditions of
“I want to try that again.” Results can vary with the instrument.

| Day | Lumen | Sol |
| --- | --- | --- |
| 0 | Velvet | Velvet |
| 3 | Moth | Moth |
| 5 | Moth with a lifted ending | Moth with a lifted ending |
| 7 | Returns to Velvet | Keeps the lifted ending |
| 14 | Giant | Keeps the lifted ending |
| 20 | Giant with a settled ending | Keeps the lifted ending |
| 30 with Mira requesting Velvet | Keeps Giant | Uses Velvet with Mira and still prefers Moth |

The lowered ending on Giant measured −4 semitones. Moth's lifted ending
measured +1. Those changes are estimates from the sound. They can differ
from the instructions to the synthesizer.

### The feedback loop

The rehearsal policy runs alongside Becoming on its own synthetic replay.
It takes the private expression signal from the host and excludes the
original preset decision. It replaces the original social events with
identical questions about interests. Each entity has separate memory of
what it has tried. No personal data or account state enters this experiment.

- A browser worker renders the same line at 48 kHz through three presets.
  Each has a base take, a livelier take with a rising ending and a calmer
  take with a falling ending. Rates are fixed at 1.30× for Velvet, 1.07×
  for Giant and 1.43× for Moth. This couples pace and timbre. The experiment
  cannot establish a preference for timbre alone.
- The worker uses Bot's `measurePitch` and `phrasingListener` on the actual
  mono samples. It also measures quiet gaps using energy. Pitch gaps alone
  can be unvoiced consonants. Clipped, silent, incomplete or unreliable
  takes invalidate the set. A failed Chimera comparison can restart using
  the reference processor. The status shows the renderer. If neither works,
  the labelled example disables audio. The experiment requires no microphone.
- The initial calibration provides the three base measurements. To make
  comparisons repeatable, all nine clips are rendered once and shared.
  Each policy can access a variation's measured fit only after choosing to
  try it. A new variation initially predicts a 2.5-semitone change in the
  requested direction. Hearing it replaces that forecast, even on rejection.
- On each eligible reflection the entity sets target duration, median pitch
  and ending relative to its first Velvet take. Fit starts at one and loses
  1.25 per doubling of duration error, 0.55 per octave of pitch error and
  0.062 per semitone of ending error, with a floor of zero. The meter shows
  this fit as a percentage. Brightness, pitch range, voicing and pause length
  are diagnostic. They have no reward attached.
- Each can try one alternative per reflection. A new contour is explored
  on the current preset. A challenger must gain more than 3.5 percentage
  points on two successive eligible reflections. This measures stability
  across experiences. A cached recording is still just one acoustic sample.
- After the private decision, a separate rule chooses the best familiar take
  in Mira's requested preset if the cost is at most 35 fit points. This
  temporary response has no path back to personal learning. The separation
  and thresholds are deliberate experimental assumptions.

### Scope and reproduction

The `rehearsal` operation on `/api/lumen` accepts only a history, listener
setting and a bounded numeric measurement set, or an empty set for the
example. Audio and contours stay in browser memory. The operation rebuilds
the 30 days from scratch. The underlying host still restarts after day 29.
The lab's trial history spans that restart within a replay and is never
written to an entity checkpoint, private account or Talk session. These
measurements are untrusted lab inputs. Live identity changes would need
separate authorization and verification.

Run `python -B -m unittest discover -s tests -q` and
`ORGANISM_WEB=/path/to/organism/web node --test tests/*.test.mjs`. The
Organism directory needs the speech modules plus `melody.mjs` and
`performance-score.mjs`. The integration test records all nine takes,
passes only the readings to Python and checks the resulting preferences.
The controls also substitute a failed correction and identical measurements
to test whether the experiment actually responds to what it hears.

## Becoming

Select **Becoming · 30 days**. Press **Hear evolution** with **Same sentence**
selected. The tour samples the shared starting voice, trials, a reversal,
adoptions and the final pair in up to eight clips. The lines trace speaking
rate. Dots mark adoption. Use **Run** for every step or scrub to a day and
press **Hear both**. Switch to **Self-portraits** to hear what each keeps
coming back to. These short descriptions use templates filled from the
current relationship's synthetic state. Listening never adds evidence.

| Day | What to look for in the default run |
| --- | --- |
| 0–3 | Both start at Velvet 1.30× and encounter the same garden, sky and music. |
| 6–10 | Sol tries Moth and adopts it on day 9. Lumen tries Giant that day and returns to Velvet the next day. |
| 16–19 | Mira favors Velvet. Lumen adopts Giant on day 17, briefly tries Velvet again, then returns to Giant. |
| 29–30 | A JSON restart precedes the same question. Lumen returns to robotics with Giant at 1.07×. Sol returns to music with Moth at 1.43×. |

**Becoming · Same experiences** repeats Lumen's inputs on both sides.
**Becoming · Swap histories** exchanges the inputs while keeping both IDs.
To isolate evidence within one topic, start at day zero. Use **Live a day**
for each of the following steps.

1. Give both **Meet a walking robot**, then **See it walk** the next day.
2. Give Lumen **See it fall** and Sol **Meet a walking robot**.
3. Repeat **Meet a walking robot** for both for nine more days. Inspect
   **Memory & identity**. Both retain robotics. Conflicting evidence pushes
   Lumen toward Giant while Sol moves toward Moth.

For the distinct timbres, run the lab with a separately supplied compatible
Organism web directory on localhost or HTTPS.

    python -m cognitive_agent.lab --organism-web /path/to/organism/web

The playback status identifies Chimera or the Organism reference renderer.
With no compatible assets, local English browser speech can approximate
pitch and pace. With no local speech, use the visual comparison. Studio
never needs the microphone. Playback stays within the current stretch of
the same person and body. The limited speaker uses the shared test sentence.

### How a preference forms

**Memory & identity** separates current signals, the last reflection and
the chosen voice. A completed topic encounter can trigger reflection at
most once per 24 simulated hours. An interrupted reply, a question about
existing interests or an audio preview cannot add a vote.

- **Remembering.** Interest, surprise, caution and conflicting evidence
  contribute to salience. At 0.29 or above the entity keeps a topic, time
  and strength. Weight halves every seven days and traces expire at 14 days.
  A theme needs three retained days and at least 0.55 accumulated weight to
  appear in a self-portrait. These traces are separate from factual evidence.
- **Self-perception.** Curiosity relative to baseline, interest in unresolved
  questions and excitement raise the expression target. Caution and conflict
  lower it. Each reflection moves 35% of the way toward that target.
- **Expression.** Each preset has an assumed position on this scale. Giant
  is measured (0.16), Velvet balanced (0.50) and Moth animated (0.84).
  Fit equals one minus the distance from the current expression value,
  plus 0.045 for the listener's favored preset. Pace can drift by up to
  0.08× around each preset's base rate.
- **Commitment.** A challenger needs a fit advantage of at least 0.065.
  Three consecutive wins on eligible reflections allow adoption. An
  unfinished trial expires after seven days without reflection.

These weights are experimental assumptions. The entities predict fit from
state and preset descriptions. They have no acoustic feedback from their
own speech. Neither an entity name nor a topic selects a preset. Studio
uses synthetic events and leaves the live Talk voice settings alone.

## What changes a decision?

| Experiment | What to inspect |
| --- | --- |
| Different paths | Run to step 10. After a day and a JSON restart, the same question elicits robotics from Lumen and music from Sol. |
| Swap histories | At that same step the subjects reverse. Their labels stay put. |
| Identical experiences | Match both input streams. Scores, decisions and responses agree throughout. |
| Social confidence | At step 6 the goals and beliefs match. Three encouraging reactions bring the wait to 13 seconds. Three discouraging reactions produce a 15-second wait. Only one would speak at 14 seconds. Switch people and compare again. |
| Anticipation | Both expect a return. Cancel one. At steps 4–5 the limited speaker blocks preparation even across restart. At step 6 the original body restores permission. The cancelled expectation stays closed. |
| A name of my own | Compare the answers to Mira at step 4 and Rowan at step 6. Return to Mira and remove the names. |
| Your experiment | Rewind, change either input, and try the same question again. Choose **No experience** for a control. A new step replaces the custom run with the prefix and the new event. Presets remain unchanged. |

**Inspect decision** shows goal terms, disqualifications, recent reflection,
evidence weight and the initiative timing rule. The chart compares the same
signal on both sides. The automatic selection uses the largest absolute
difference in the current frame among the listed signals and topic interests,
with unseen topics at zero. The history and first difference refer to that
one signal. There is no aggregate personality score. The colored portraits
are illustrations. Equal inputs produce the same geometry.

Playback speed has no cognitive effect. **Add step** takes zero logical
seconds. **Live a day** advances both clocks by 24 hours before applying the
selected inputs. Clock steps and pauses also advance both sides. A pause
evaluates a proposal without speaking or inventing human feedback. A body or
person switch or restart ends the visit, including the transcript used to
check silence. On return, that person's clock advances by the time away.
The host retains the existing social update rule and treats each explicit
feedback event as one assessment. The sample is synthetic, and the feedback
sequence does not establish that people actually respond this way.

## Embedding the shared host

```python
import json
from cognitive_agent import Governance, Profile
from cognitive_agent.entities import EntityRuntime

profile = Profile("unit-1", "Nova")
caps = frozenset({"routine", "investigate", "prepare", "develop",
                  "try-voice", "adopt-voice"})
grants = dict(people={"mira", "rowan"}, naming_people={"mira"},
              bodies={"desk": caps, "speaker": {"routine"}},
              governance=Governance(caps, False, True, True, True))

host = EntityRuntime()
host.register(profile, **grants)
desk = host.attach("unit-1", "mira", "desk")
desk.hear("in-1", "I built a walking robot.")
spoken = desk.reply()
desk.delivered("out-1", spoken)
private = desk.sense_self()  # trusted inspector only
voice = desk.voice()         # preset, rate and delivery for the renderer
desk.listener_preference("feedback-1", "Velvet")
desk.propose_name("suggest-1", "Pip")
desk.confirm_name("accept-1")  # private to this relationship

checkpoint = json.loads(json.dumps(host.snapshot(), allow_nan=False))
resumed = EntityRuntime.restore(checkpoint)
resumed.register(profile, **grants)  # reauthorize from trusted host policy
speaker = resumed.attach("unit-1", "mira", "speaker")
speaker.advance("elapsed-1", 86400)
speaker.hear("in-2", "What do you want to be called?")
assert "Pip" in speaker.reply()
speaker.delivered("out-2", speaker.reply())
other = resumed.attach("unit-1", "rowan", "speaker")
assert other.view()["name"] == "Nova"
```

The shared `Conversation` in `lumen.py` drives both Talk and Studio. The
`Lumen` wrapper keeps the existing Talk defaults. Recognized identity and
interest questions use local replies even with a remote model selected.
The small recognizer and reply set cover specific phrases. Ordinary model
output can still be wrong. Studio uses only the offline faculty.

`EntityRuntime` coordinates one writer per entity within a single Python host.
An attachment represents the active person and body. A successful handoff,
revocation or reauthorization invalidates the previous handle. A body can
only narrow the host grant. The host must authenticate participants, keep
input and delivery IDs unique per relationship, scope any supplied history
to the current visit, stop stale audio, and report the actually heard prefix
with `cut=True` on interruption. Exact retries are inert. Conflicting event
IDs fail. Pause proposals have no permission to dispatch.

Reflection requires both `develop` and `investigate`. A listener opinion
requires `develop`. Pass `None` to withdraw it. `try-voice` enables audition
and pace changes. `adopt-voice` additionally permits a lasting preset change.
Without `try-voice`, the device uses standard Velvet. Pre-development
checkpoints load with Velvet and empty development state.

## Deciding what to keep

| Information | Audience and lifetime |
| --- | --- |
| Entity ID and starting profile | Immutable host record. Labels remain stable across every handoff. |
| Suggested name | A typed proposal held in the active attachment's lifetime. No checkpoint entry until confirmed. A handoff or restart discards it. |
| Nickname | Explicit confirmation defaults to the active relationship. It takes precedence with that person. |
| Shared preferred name | A separate proposal and explicit `confirm_name(id, "entity")` require the host to grant that person naming authority. Only the approved name is shared. |
| Interests, confidence, affect, goals and expectations | Separate for each entity and person. Other people start from the profile baseline. |
| Reflections, theme traces, listener opinion, pace adjustments and trials | Private to one relationship. The trusted Studio inspector can display them. |
| Adopted voice | Only the preset becomes an entity preference across relationships. It survives a restart and can be superseded by later trials. |
| Transcript, raw speech and model credentials | Outside the host snapshot. The host application controls these data separately. |

A language model or an utterance alone cannot write a name. The trusted
host supplies the typed name and consent. It should verify that sharing the
name itself is appropriate. The effective name enters the speech cue for
that relationship. Never send private cues to an external faculty without
permission. The only learned fields shared across relationships in this
experiment are an explicitly shared name and an adopted voice preset.
Keep `sense_self()` and its portraits out of ordinary speech prompts.
Studio explicitly auditions synthetic portraits for the experiment.

`forget_name(id)` removes a private preference. Clearing the shared one
requires `forget_name(id, "entity")` under the same elevated grant.
Removal affects future lookups. It does not rewrite existing checkpoints,
event digests or earlier frames. Snapshots include private values, cognitive
state and retry receipts. Treat them as sensitive. Pass a minimal speech
projection through `context()` and reserve `view()` for a trusted inspector.

## Boundaries and verification

- The versioned `studio` operation on `/api/lumen` accepts only a closed
  vocabulary of synthetic events, up to 80 steps and 30 simulated days.
  Each request starts a fresh host and returns a deterministic replay.
  There is no model, device, transcript or snapshot upload.
- Browser storage holds the preset, cursor and custom event codes. **Start
  fresh** clears that custom journal. Replay can reconstruct synthetic
  preferences from earlier events. This is unsuitable for real personal data.
- The in-process host exposes trusted checkpoints without grants or live
  attachments. Storage, concurrency across processes, retention and receipt
  pruning belong to the application. The existing SQLite core store and
  private account service are separate. This experiment migrates neither.
- Run `python -m unittest discover -s tests -q` and
  `node --test tests/studio.test.mjs tests/becoming*.test.mjs`. The broader Node suite also exercises
  audio when a compatible Organism checkout is configured. See
  [Talk to Lumen](talk-to-lumen.md) for the voice validation procedure.
