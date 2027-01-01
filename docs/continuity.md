# Continuity

Mira says her robot wobbles only on left turns. She is printing wider feet.
She leaves without asking for a reminder. Three days later her phone
connects. Does Lumen recognize her, have permission to remember the project
here, and still care enough to ask what happened?

Start the lab with `python -m cognitive_agent.lab`, then open
[Continuity](http://127.0.0.1:8765/continuity). The laptop and phone are two
simulated views in the same lab. The people, identity signals, elapsed days
and dialogue are synthetic. Lumen uses its existing curiosity, goal and
[initiative policy](initiative.md) to decide whether and when to follow up.

## See it happen

1. Leave **The wobbly robot**, **3 days**, **Verified match** and **Private**
   selected. Under **Experiment settings**, use Mira, Balanced and no saved
   social confidence. Choose **Save laptop session** if you want to close
   and reopen the lab before the handoff. Running the handoff also saves it.
2. Choose **Run handoff**. Keep the page focused. Do nothing else.
   The phone connects without sending a greeting. Its clock runs at 4×.
   Lumen checks after six seconds of new silence and waits eight more.
   After about 3.5 real seconds plus request time it asks whether the
   wider feet helped the robot turn left.
3. Check **Decision observer** before replying. The highlighted day is
   the selected return. The other six are independent first returns,
   scored at the same minimum pause. They create no deliveries or learning.
   Expand **How Lumen decided** to inspect the active goal and signed
   contributions to the actual decision.
4. Report success, defer the test or drop the topic. Success and dismissal
   end the episode. Deferral allows a new visit on a later day. Reopening
   a delivered question restores the text and any answer without another
   dispatch. A pending timer requires **Resume** after reload.
5. Choose **New trial** and confirm to forget this episode. Try another
   day, another profile, the seedlings or the missing beat. Select **Concise**
   to change the wording without changing the score.

## Change one condition

| Change from the default | Expected result |
| --- | --- |
| Return on day 4 | Lumen stays quiet even though the project is still unresolved. |
| Reserved, day 1 | The question stays private. |
| Bold, day 7 | Lumen asks after six seconds. |
| Familiar only or conflicting cues | No account is verified. The lab offers a simulated profile check. |
| Other account | The phone has a verified identity but cannot access Mira's episode. |
| Shared room | The correct person must move somewhere private before any pause begins. |
| Stay quiet during a pause | The trial ends without another check. |
| Revoke recall | Both panels hide the episode. Reloading cannot reauthorize the trial. |

For the default robot episode, remaining interest falls from about 39% on
day 3 to 34% on day 4. The information gap stays at 75%. At 14 seconds of
quiet the score falls from 0.56068 to 0.55573, crossing the 0.56 threshold.
The day 4 decision can happen at six seconds because even the full silence
contribution would be insufficient. The live score and the comparison
therefore sometimes use different pauses.

For a relationship comparison, first save a month in
[Social development](social-development.md) on the same lab origin.
Enable **Use saved social confidence** before saving the laptop session.
Only the selected person's numeric confidence adjustment is frozen into
the trial. Changing people before saving recomputes it. Nothing in this
experiment writes to the relationship history. New trials start with this
option off.

## What persists

The experiment saves one versioned journal with a person, story, temperament,
confidence adjustment and up to 24 short events. The opening is reconstructed
from its story ID through Lumen's ordinary observation and reply paths.
Advancing logical time adds no observations. Only the authorized, still-open
goal can outlast normal conversational focus. Ordinary Talk sessions keep
their existing focus window. Returning after a deferral reevaluates that
same original goal at its new age. The choices control the episode's status
without training a model or supplying evidence to the general knowledge store.

The server replays the journal on each decision. Only a matching verified
profile in private can get an active phone turn. Each such turn has a
revision number. Stale checks and repeated answers are rejected. Losing
focus, hiding the page or pressing Escape pauses the clock. Resume starts
from the last recorded check. During an in-flight commit a check can become
history, but the inactive page cannot start another check. Nothing runs in
the background after the page closes.

- Local runs use a separate SQLite table in the lab's `--study-db` file.
  Restart the server with the same path to reopen the trial.
- Protected previews keep the journal in IndexedDB in that browser on
  that exact origin. The preview receives the synthetic journal for
  stateless computation. It has no continuity storage endpoint.
- Each update must append one event to the current revision. A stale tab
  must reload. New trial deletes the record and leaves a revision counter
  to prevent stale writes from bringing it back. Revoking recall blocks
  use of the journal but leaves it stored until deletion. Another already
  open tab may still display its last view until it reloads.

This is an operator-controlled experiment. The operator can inspect the
journal and choose credentials. There is no real authentication, voice
recognition, microphone access, cross-device sync, model call, scheduled
notification or connection to live conversations. For a signed-in
conversation across browsers use [Private memory](private-lumen.md).
A general hardware handoff still requires the [shared entity service](roadmap.md#5--shared-entity-service-and-handoff),
including authenticated access and a way to cancel pending output on
every connected client.
