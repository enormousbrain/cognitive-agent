# Talk to Lumen

Use this lab to validate how a Cognitive Agent change affects conversation.
Compare behavior under the same inputs and clock before comparing how different
models express the result. Extend the closest offline test for each new behavior.
Record which revision, model, voice, browser and input mode you exercised, the
expected and observed change, and anything you could not check. Use synthetic
examples only. Keep real transcripts, audio, credentials and preview access
links out of public bug reports.

[Private memory](private-lumen.md) adds an opt-in, authenticated conversation
on protected previews. It has its own controls, Supabase storage, real clock
and a fresh opportunity for initiative when you return. The sections below
describe Guest and the synthetic lab modes.

## Start a session

    python -m cognitive_agent.lab

Open http://127.0.0.1:8765/talk or choose **Talk to Lumen** in the Cognitive
Lab. The default Offline faculty uses short English rules. A local English
browser voice is optional. To attach a trusted, separately supplied Organism
checkout with its web assets and one or more [configured models](model-adapter.md),
run the following command. Each option also works on its own.

    python -m cognitive_agent.lab --organism-web /path/to/organism/web --model-config lab-models.local.json

Use a modern browser on localhost or HTTPS. Select a model, then type or start
the microphone. Change models between turns to keep Lumen's state while replacing
the language faculty. Switching to a configured model shares the current input
and public cue with its endpoint. **Settings** lets you exclude recent dialogue
before switching. The default includes up to six preceding exchanges, including
those spoken by other models. Configured endpoints need to accept chat completions
with streaming enabled. A single JSON text completion also works.

## What happens if you stop talking?

Open **Compare profiles** to run [the initiative experiment](initiative.md)
on the robot example or your last completed exchange. **Feedback** compares
four reactions to the same question. Both comparisons skip model calls.
Initiative is off by default. Turning it on lets
Lumen ask one question after a qualifying pause. With a connected model,
a separate opt-in allows one drafting request after the kernel decides
to ask. Leave both switches off for the baseline experiment below.

## Remember feedback between sessions

Guest is the default. Before talking, select a synthetic person in the
observer to apply their learned confidence and save new reactions automatically.
The [Social development experiment](social-development.md) can simulate
a month, inspect saved outcomes and clear all three relationships. Use Guest
for comparisons that should exclude prior relationship history.

Use [Continuity](continuity.md) to isolate what happens when the same
synthetic person returns on a second simulated device days later.
It can read that person's saved adjustment. The trial uses scripted
dialogue and keeps its own history separate from Talk.

## Paired experiment for behavior changes

Start each run with **New session**, Offline selected and voice off. The
observer shows the kernel state after hearing a message, then updates again
after delivery. Expand a goal for the signed terms of its score. Scores rank
goals and can exceed one. The delivery cue can change before the top goal does.

1. Say “I built a little robot that’s learning to walk.” Expect curiosity to
   rise and **Ask about the discovery** to outrank routine listening.
2. For the first run, skip to step 3. For the second, say “It took its first
   steps!” twice, then “Actually, it fell over.” The repetition should leave
   evidence mass unchanged. The contrary report should increase conflict and
   caution. Look for a private robotics goal.
3. Say “I’ll be back in 10 minutes.” Press **+10 min** after the reply. Expect
   excitement to rise in both runs. **Prepare for the update** should lead in
   the first. **Explore robotics** should remain ahead in the second.
4. Say “I’m back!” within the two-minute window. Check that the follow-up
   is fulfilled and preparation drops out of the ranking. Alternatively, wait
   past the window to check expiry. Silence supplies no contrary evidence.
5. Reset and check that earlier interests and expectations are gone. For an
   optional model comparison, repeat the prompts with a configured model.
   Compare the behavior and cue, allowing for different reply lengths,
   elapsed times and wording.

The fixed-clock HTTP regression is
`test_robot_follow_up_with_and_without_conflicting_reports` in
`tests/test_talk_http.py`. The real-time UI uses elapsed seconds plus deliberate
clock jumps. While visible it refreshes the observer every 15 seconds during
the first ten minutes after a turn or while a follow-up is pending. A turn,
clock jump or reopening the observer also updates it. Refresh never calls a model.

## Voice checks

Organism supplies microphone capture, overlap policy, phrase boundaries and
the speech worklet. Lumen selects an expression intent from its own state.
The preset and speed default to Velvet and 1.35× with conversational prosody.
The landing page may have saved overrides and can use additional pitch and
phrasing instructions. There is no import of its personal settings or notebook.

- Send “Hello” first. With built Organism assets, the active label should
  change to **Chimera voice** and Settings should say **Pronunciation dictionary
  loaded**. A physical build requires both `web/chimera/chimera.wasm` and
  `web/chimera/cmudict.txt` locally. If these are absent, a checkout can still
  play the reference voice. A failed physical load is indicated explicitly.
  A browser voice uses a local speech synthesizer when available.
- With headphones, activate the mic. The default requests on-device US English
  recognition. Organism may prompt to install the language pack. Only enable
  browser recognition in Settings if sending audio to that service is acceptable.
  The lab server receives text. It does not take audio recordings.
- Say a brief “yeah” over speech. The response should continue. Interrupt with
  “Actually, it fell over.” The first reply should stop and the correction
  should appear once. Check the interrupted prefix against what played. Test
  the Interrupt button or Escape while waiting for a reply. Browser speech
  engines that lack word boundaries may retain only completed phrases.
- Check the last words at normal and faster speeds, microphone release on
  reset and a second conversation after switching models. A device failure
  should leave a readable text path. Listen for intelligibility, timing and
  unwanted echo on real hardware. Automated audio tests cannot judge those.

## Boundaries

The Python kernel replays a bounded journal kept in tab memory. The host
receives the full journal on turns and observer refreshes, including in
Offline mode on a hosted preview. New session and page exit drop it. Sessions
are limited to 80 exchanges, seven simulated days and a bounded request size.
The lab saves only reaction categories when social memory is enabled.
The local lab uses SQLite, and the preview uses browser IndexedDB. Hosting and model
providers may retain request data under their own policies.

Only final utterances drive the bounded English topic and timing recognizer.
Repeated claims by the same speaker are correlated. The observer shows
computed metrics, goal components and reflection events. A speaking model gets
only name, relative time, intent, delivery and a possible follow-up window
in addition to authorized dialogue. Its text cannot edit beliefs or dispatch
actions. Delivered word count and interruptions feed back into the kernel.
A cancelled request stops local playback and discards late output. An upstream
provider may continue generating or billing until disconnect or timeout.

## Validation and protected previews

    python -B -m unittest discover -s tests -q
    node --test tests/*.test.mjs
    ORGANISM_WEB=/path/to/organism/web node --test tests/*.test.mjs

The optional integration test uses actual Organism modules with synthetic
recognition, a virtual clock and the reference worklet. Without a checkout it
skips. No provider credentials are required for the automated suite.

    python -B scripts/build_lumen_preview.py /path/to/empty-output

This builds an isolated preview directory. It does not deploy. Deploy the
output only as a protected Vercel preview with an approved project budget.
Check deployment protection separately. Origin validation alone is insufficient
access control. The preview rewrites allowlisted web assets to the existing
Organism host, including Chimera and its license files. It contains no private
checkout or study storage routes. The preview offers a fixed Gemini model
through Vercel AI Gateway only when runtime preview credentials are present.
Keep Offline selected for free model-independent checks.

For a candidate revision, verify the preview was built from that revision.
Record the protected URL and revision in the team's review notes. Check the
renderer and dictionary again because the upstream assets can change. Test
one synthetic live turn, confirm that observer updates precede completion and
repeat the relevant part of the paired experiment. Keep the previous working
preview available for comparison. A preview is separate from the public site.
