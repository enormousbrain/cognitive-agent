# When does Lumen ask another question?

Open [Talk to Lumen](talk-to-lumen.md) and choose **Compare profiles**.
Use synthetic examples. Both comparisons run on the lab server with no speech,
provider calls or changes to conversation history. The selected profile and
slider edits also apply to future live decisions in this tab.

## Hold the conversation fixed

In **Profiles**, leave **Robot example** selected. Lumen has just heard
“I built a little robot that’s learning to walk.” Change **Quiet pause**
to see how much silence each profile needs after the ordinary reply.

| Profile | Curiosity | Caution | Social confidence | 6 seconds | 12 seconds | 14 seconds |
| --- | ---: | ---: | ---: | --- | --- | --- |
| Bold | 95% | 15% | 90% | Ask | Ask | Ask |
| Balanced | 60% | 45% | 55% | Wait 8s | Wait 2s | Ask |
| Reserved | 45% | 85% | 20% | Reflect | Reflect | Reflect |

Set the pause to 12 seconds. Raise **only** Balanced's social confidence to
100%. It now asks. Expand the score to inspect the contributions and the
minimum pause. Social confidence affects willingness to speak. It leaves
the evidence for the robot's capabilities unchanged.

**Last exchange** uses the session through the latest human turn and its
reply, excluding any subsequent initiative. The slider measures time from
that reply. **Reset profiles** restores all three presets and the 12-second
pause.

## Hold the profile fixed

Choose **Feedback**, reset the sliders and select **Balanced**. Each row
begins with the same question from Bold, “Does the robot change its next step
after a wobble?” After each reaction Lumen acknowledges it with “Understood.”
A minute later the person asks “How are you feeling about the robot?”
Each trial uses the same ordinary reply and the same second pause.

| Reaction to the first question | Adjustment | Next decision at 12 seconds |
| --- | ---: | --- |
| “Great question!” | +0.06 | Ask |
| “Okay.” | 0 | Wait 2s |
| Interrupted at the end of the last word | −0.07 | Reflect |
| “Please do not interrupt me.” | −0.08 | Hold before scoring |

Expand a row to see what Lumen would ask and why. Move the pause from
12 seconds to 14. The neutral case now asks. Switch to Bold to see which
holds survive a change in temperament.

The interrupted trial marks playback cut at the tail and includes “I was
still talking.” This preserves the words heard, while changing both felt
caution and social feedback. A request for quiet blocks initiative at any
score. These trials use a fixed script and never read your conversation.

## Try one live profile

1. Choose a profile, press **Done**, and enable **Initiative** before
   sending the robot example. The mode starts off. Voice is optional.
2. Let Lumen finish replying. Keep the page visible and focused, with a
   blank composer. Watch **Initiative** in the observer. The earliest check
   is after six seconds of real silence.
3. Respond to a follow-up with “Great question!” or “Please do not interrupt
   me.” A recognized quiet request is acknowledged locally. A later explicit
   invitation such as “You can ask questions again” lifts that boundary.
4. Try a fresh turn after a minute. **New session** clears the history,
   feedback, slider edits and both initiative permissions.

Typing, a new turn, loss of focus, opening the experiment or settings, a
clock jump, and disabling the switch cancel pending checks. Detected mic
activity restarts the silence timer or cancels work already in flight.
Confirmed voice stop commands such as “be quiet” stop playback and turn
Initiative off locally. Turn the switch back on to opt in again.
Playback can be interrupted. Recognition depends on the input device and
browser. Use the switch if speech is missed.

A completed exchange offers at most one unsolicited question within the
next minute. A question never triggers another. The policy requires a
60-second cooldown after delivery. A promised update can reserve a future
window, but the page does not schedule a background wake-up.

## How the decision works

The kernel looks for an eligible goal linked to an open topic or a due
follow-up. It checks boundaries, ranks candidates and avoids repeated wording.
The score combines the goal, information gap or anticipation, current drives,
traits, silence and recent feedback. The experimental threshold is 0.56.
A high score still has to meet the pause and timing conditions.

- **Ask** authorizes a question on the chosen topic.
- **Wait** gives a time to check again. The policy runs again before speech.
- **Reflect** keeps a candidate private because extra silence alone would
  contribute too little. There is no background model call.
- **Hold** means a boundary, timing limit or lack of a fresh opportunity
  prevents a question. A boundary can skip scoring entirely.

Feedback comes from a cut or the first response after an initiative.
Each update halves the previous adjustment, adds the new signal and clips
the total to ±0.10. Replaying the journal reproduces it. Lumen's own
questions never count as evidence. This immediate adjustment is session-local.
Choosing a person in [Social development](social-development.md) or the
observer adds a separate, slower adjustment from past conversations.
**New session** clears the immediate adjustment and returns to Guest.
Use **Forget all** in Social development to erase saved relationships.

## Optional model wording

The kernel can ask offline even when the selected model handles regular
replies. A separate checkbox permits a single drafting request after an
**Ask** decision. The model receives a public topic and, if enabled, up to
six recent journal entries. Private candidates, scores and traits stay out
of that request. On a hosted preview, the lab server still receives the
session for live replay and **Last exchange**.

The draft is buffered and checked for length, question format, repeated
wording and some out-of-scope requests. These checks cannot guarantee
relevance or safety. A rejected or unavailable draft uses offline wording.
The observer shows the source and a short fallback reason. A cancelled
request may still incur provider charges. Replay never sends a new draft
request. See the [validation guide](talk-to-lumen.md) for the test commands.
