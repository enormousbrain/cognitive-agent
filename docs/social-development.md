# Social development

How much of Lumen's willingness to speak comes from temperament, and how
much comes from its history with this person? Open **Social development**
from the Cognitive Lab, or start the local lab and go to
[the experiment](http://127.0.0.1:8765/social).

    python -m cognitive_agent.lab

All three people are synthetic. The experiment uses the same Python
[initiative policy](initiative.md) as Talk to Lumen. There are no model
calls, microphone activity or background jobs on this page.

## A reproducible month

Use fresh memory and **Balanced** for the following comparison. For a
clean trial without disturbing existing history, start the lab with
`--study-db` pointing to a new local SQLite file.

1. Press **Play** or move the day slider. Inspect any person to see that
   day's opportunity, the actual response and the resulting change. The
   chart also shows transient curiosity, felt caution or cumulative
   questions. Select a person to bring an overlapping line to the front.
2. On day 30 compare the three answers to **Would Lumen ask?** This
   separate test always uses the same robot story and 12 seconds of silence.
   It contributes no experience.
3. Change Theo to **Warms up on day 16**. Scrub between days 15 and 30.
   With the default temperament, confidence recovers from 42.3% to 68.3%.
   Swap patterns between people to test that names carry no built-in bias.
4. Pick a day and choose **Remember through day …** to keep those encounters
   for all three people. Playing, changing settings and moving the slider
   are read-only. **Preview another month** starts at the newly saved state.
   Reloading the page with saved history opens at day 0 of a fresh forecast.

| Person | Default responses | Starting confidence | Day 30 | Questions in 30 days | Next 12-second pause |
| --- | --- | ---: | ---: | ---: | --- |
| Mira | Encouraging | 55% | 72.8% | 28 | Ask |
| Rowan | Mixed | 55% | 55.5% | 23 | Wait 2s |
| Theo | Often interrupts | 55% | 40.7% | 18 | Keep private |

Each encounter begins with “I built a little robot that’s learning to walk.”
The pause cycles through 16, 12, 13, 17, 16 and 15 seconds, matched across
people. The ordinary reply and initial kernel state are the same. Only
the relationship adjustment carries forward. Response scripts advance
when Lumen actually asks. A simulated interruption cuts the audio tail.
If Lumen declines or needs more time than the pause allows, there is no
reaction. A sufficiently reserved Lumen may never get feedback in this
scenario. Select a different temperament to investigate this effect.

## A conversation that changes the next one

After saving the default month, choose **Talk as Mira**. This opens
[Talk to Lumen](talk-to-lumen.md) with that person's learned confidence.
The selector is also in the observer under **Social memory**. Choose
before the first turn. Guest is the default and uses no relationship data.

1. Leave the model Offline, enable **Initiative**, send the robot starter
   and leave the page focused. Mira's learned adjustment brings Balanced
   to 72.8%, permitting a follow-up at about 12 seconds.
2. Reply “That was too soon.” Wait for a saved receipt. The current
   conversation uses its original starting confidence and immediate social
   feedback. The next Balanced conversation with Mira starts at 68.3%.
3. Choose **New session** and select Mira again. Try Theo in a separate
   session. Theo's initial confidence is still 40.7%. Reload memory on
   the experiment page to see the additional session under Mira.
4. **Forget all** clears the three saved histories after confirmation.
   Start a new talk session to discard any already loaded starting state.
   Longitudinal study checkpoints are independent.

Choosing a person opts into saving reactions. The selection is consumed
once when following a link into Talk. New sessions start as Guest with
Initiative and model drafting off. A quiet request overrides initiative in
the conversation. Permissions never carry over. Switching tabs or turning
off Initiative can stop playback without penalizing the person.

## The learning rule

Each delivered initiative can contribute one observation. A recognized
interruption after delivered words counts once. Otherwise the first reply
is classified using limited English cues. Silence and cancelled delivery
provide no durable observation. Sessions containing multiple outcomes get
at most one unit of evidence, even after journal replay.

| Reaction | Weight |
| --- | ---: |
| Encouragement | +1 |
| Engagement | +0.35 |
| Neutral or quiet request | 0 |
| Interruption | −0.5 |
| Explicit discouragement | −1 |

For each person separately, multiply previous signed and absolute evidence
by 0.9 per encounter. Add the mean nonzero weight to the signed total and
the mean absolute nonzero weight to the evidence total. Empty encounters
only age earlier evidence. Add `0.25 × signed / (3 + evidence)` to the
chosen temperament’s confidence, clamped to 0–1. The adjustment is bounded
by 25 percentage points. A single encouraging visit starting from Balanced
raises confidence by 6.25 points.

The rule operates on encounters, independent of wall-clock time. A simulated
day with no question is an empty encounter. A live visit with no reaction
creates no record. Updates within a live visit replace the contribution of
that visit against a fixed starting history. These experimental weights
measure reception of follow-ups. They have no effect on belief in claims,
trustworthiness, access permissions or the accuracy of a model.

## Storage and limits

- The local server uses a separate table in the lab's SQLite database,
  normally `~/.cognitive-agent/study.sqlite3`. One database represents one
  shared synthetic Lumen. Use separate databases for independent labs.
- The protected preview uses IndexedDB in this browser profile at this
  exact origin. Another deployment URL, browser or device has separate
  storage. Clearing site data clears this memory. No account sync is used.
- The versioned record contains fixed person IDs and up to 90 recent
  sessions per person, each with up to 40 reaction labels. The saved list
  reconstructs Balanced confidence from the retained window. Conversation
  text, audio and model output are excluded. Stale writes are rejected,
  including after deletion. Reload if another tab changed the record.
- The server receives the synthetic outcomes needed for the comparison.
  Talk also sends the current journal for validation, as it does for replay.
  A selected model receives no relationship record. The existing settings
  for sharing recent conversation still apply. Use synthetic inputs only.

Run the [lab tests](talk-to-lumen.md#validation-and-protected-previews) to
check deterministic comparisons, restart, boundaries, session weighting,
replay, malformed requests, concurrent saves and stale deletion.
