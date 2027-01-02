# Private conversations across devices

**Private memory** is the signed-in mode of [Talk to Lumen](talk-to-lumen.md).
Open `/private` on a configured, access-protected Vercel preview. The ordinary
`/talk` page still starts as Guest. The [Continuity lab](continuity.md) still
lets you vary the day and identity on synthetic stories without an account.
Neither imports anything into a private conversation.

## My entities

For optional long-term memory, see [What Stays With Me](what-stays.md).
It starts off for each entity. Enabling it writes a version 3 record which
requires the updated preview on all devices. The steps below work with
the standard rolling journal alone.

**Use the same updated preview on both devices.** Opening a previous Lumen
journal preserves its exchanges and learned voice. Creating an entity or
changing Lumen's settings saves a version 2 record that older previews
cannot open. No database migration is needed.

1. On your laptop, open **Entity Studio → My entities** (`/private#entities`).
   Sign in using the email code and choose **Continue privately**.
2. Choose **+ New entity**. Call the first one Sol. Set curiosity and energy,
   pick Gemini Flash Lite and Moth, then create. Try “Call me Mira. Remember
   that my robot learned to dance.” Wait for **Saved**.
3. Create Nova with the same traits, GPT-4.1 mini and Giant. Before introducing
   yourself, choose **Test recall**. Nova should have no name or story for you.
   Now try “Call me Mira. Remember that I painted blue stars.”
4. Select each card in turn and swap the **Model** and **Voice** choices.
   Listen with the play button. Check the ID under **Entity profile** and the
   detail under **Shared memory**. Both stay with the selected entity. Wait for
   **Saved**, then choose **End session**.
5. Open the same link on your phone and sign in with the same address.
   The last selected card opens first. Try **Test recall** on both cards.
   Sol should remember the robot and Nova the stars. Correct an introduction
   in **Saved exchanges** and repeat the test. Only that card should change.

**What this measures.** Authentication reconnects you with your own profiles.
The server answers narrow questions such as “Do you remember me?” from that
entity's retained messages, even in Offline mode. It looks for an explicit
English introduction and one short detail, favoring “Remember that …” over
a recent project or experience. It skips interrupted turns and some sensitive
phrases. The recognizer can miss or misread information. It never takes your
name from your login address or an assistant's guess. With long-term memory
off, the evidence disappears when its source is edited away, forgotten or
aged out. With retention enabled, a selected item can still answer after
rollover. Use the observer's deletion controls to erase stored text.

For a **live model** check, enable **Share up to six recent exchanges** and
ask an open-ended question such as “What should I try next with my project?”
The selected model sees only the active conversation's recent context.
Sharing resets when you switch models or entities. The host chooses available
models. Offline keeps rule-based replies available without a gateway.
An unavailable saved model falls back to Offline until you choose another
or the provider is available on a later visit.

**Storage and control.** Each account has one active device lease and room
for Lumen and two custom profiles. The server assigns a stable ID. The name
and starting traits stay fixed. The model, voice and preset speed can change.
Each entity retains up to 32 exchanges, with a 15,000-byte journal limit per
custom entity and the original 90,000 bytes for Lumen. Older turns roll off
first. A long conversation can fill this space well before 32 exchanges.
The entire account fits in one 128 KiB record. The active ID and revision
guard against sending queued edits to the wrong entity.

**Forget all** clears the selected conversation, retained items and learned voice while
keeping the profile. **Entity profile → Delete entity** permanently removes
a custom profile and its journal from the app. Lumen cannot be deleted.
For compatibility with the previous voice preview, version 1 is written again
only if all custom entities have been removed, retention is off and Lumen is back to Offline,
Adaptive and 1.35× preset speed. Keep using the new preview to keep your profiles.

## Try a real handoff

1. On your laptop, open the protected preview. Choose **Private memory** and
   select **Send code** with your Supabase team address. Preview access and
   the Lumen account are separate. Enter the numeric code from the newest
   email in the same tab and choose **Sign in**. If the tab reloads, enter
   your address and select **I already have a code**. Check the account and
   choose **Continue privately**.
2. For natural conversation, select a live model. **Offline** uses local
   rules for replies. The preview still saves the conversation to Supabase.
   Enable **Share up to six recent exchanges** if the selected model should
   understand the previous turns. This choice resets with a model change.
3. Type or enable voice and the microphone. Talk about a project in your
   own words, such as “I’m printing wider feet for my robot.” Check **Saved
   exchanges** in the observer for **Unfinished**. Wait for **Saved** before
   choosing **End session**. You do not need to set a reminder.
4. On your phone, open the same protected preview and sign in with a fresh
   code for the same address. Enable the unfinished-topic option and optionally
   **Play replies aloud**. Make sure the setting is private before continuing.
   Leave the page visible without typing or speaking for about 15 seconds.
5. The observer shows the decision. If Lumen speaks, answer or interrupt.
   If you talk first, Lumen yields. **Stay quiet** cancels the current
   opportunity. **End session** releases this device and clears the view.
   Use **Sign out on this device** afterwards on a shared computer.

For a quick trial, leave at least 30 minutes between visits. The return
window lasts up to seven days. With a fresh profile the example above
produces a question on day three after 14 seconds of quiet and stays quiet
on day four. Other conversations and feedback change those results. A
return never generates a background message or switches the mic on.

## Finding my voice

Use **Adaptive** for the entity whose voice you want to develop. Each
profile keeps its own measurements and preferences.

1. Sign in and let the returning entity learn from its own voice this visit.
   This enables spoken replies. You can type the entire conversation.
   A microphone and a live model are each optional.
2. Try describing a new musical instrument or a robot. Spend several turns
   exploring it. Then describe something that went wrong. The same voice
   can sound different immediately as Lumen's mood changes. A lasting
   change needs agreement across separate measured replies.
3. Check **Finding my voice** in the observer. **Last voice measurement** shows
   the last measured phrase, the desired sound and up to six changes.
   Turn off the mic and use **Hear original** and **Hear current** after a
   change. Both synthesize “I want to try that again.” with identical
   curious delivery on this device. These comparisons do not add evidence.
4. Wait for **Saved** and end the session. On your phone use the same
   account and select **Play replies aloud**. Check the count and voice
   before sending a message. The learned voice plays with learning off.
   Choose **Learn from spoken replies** to keep learning. Neither mic
   permission nor consent to learn follows you to a new visit.
5. A manual preset and its speed persist across devices and pause learning.
   Choose **Adaptive** to resume the saved style.
   **Reset voice** under **Last voice measurement** erases voice state alone.
   Correcting or forgetting any exchange clears all voice state because
   earlier contributions cannot be subtracted from the aggregate.
   **Forget all** clears both the journal and the voice.

### What changes and why

The [Studio rehearsal](entity-studio.md#hearing-myself) compares a fixed
line under controlled conditions. Here the evidence comes from actual
Organism replies. The pilot keeps Velvet's timbre and changes three things.

| Preference | Evidence | Range |
| --- | --- | --- |
| Speed | Words per second excluding the longest measured pause, at least three words | 1.15× to 1.55× in 0.10 steps |
| Expression | Pitch span over at least two words | Calmer, natural, livelier |
| Statement ending | Pitch change on a phrase ending in a period or exclamation mark | Falling, default, rising |

The server reconstructs Lumen's intended delivery from the prior journal
and current message at receipt time. An affect threshold can move slightly
between streaming and receipt. Each delivery has experimental targets in
`voice_memory.TARGETS`. For example, a curious reply aims for a wider
pitch span than a cautious one. Two consecutive measured replies on the
same renderer must miss a target in the same direction, by more than 0.38
words per second or one semitone. A change clears all tentative votes.
The next reply tests the result. Switching renderers keeps confirmed
preferences but requires fresh confirmation. Questions and unfinished
clauses do not vote on statement endings. Expression can still affect them.
Speech pace is a rough proxy because words differ in length.

This policy is deterministic. The targets are hand-set, while the settings
that approach them depend on experience. There is no vote from the model,
listener ratings or social confidence. The pilot learns separately for
each entity in each authenticated account. It does not learn a shared voice
across strangers, clone anyone's voice or change the entity's name.

### Evidence and retention

- A silent Web Audio branch taps the mono signal after the speaker gain.
  It cannot hear hardware volume, room acoustics or whether a person heard
  the words. A worker measures 0.2–5 second phrases locally using the same
  pitch and phrasing detectors as Studio. No microphone input enters this
  path. The app discards the samples and pitch tracks.
- The phrase with the most voiced time contributes at most one observation
  per completed ordinary reply. A skipped phrase, missing detector,
  clipping, ducking, startup or a 180 ms analysis timeout can leave no
  usable reading. Interruptions, automatic returns, previews, manual
  overrides, text and browser speech cannot train the profile. Playback
  works without the detector. An old recipe from a fast next turn is
  ignored. Client measurements are self-reported and cannot prove playback.
- The existing lease and revision check commit the reply and optional
  versioned `voice` together. No migration, new table or extra model call.
  The profile holds the latest numeric reading and word count, delivery
  and renderer labels, counters, bounded votes and recent settings with
  times. It has no second transcript. It survives the 32-exchange window.
  Normal text retention still applies. Voice data stays out of model prompts.
- For synthetic verification run `python -B -m unittest discover -s tests -q`
  and `ORGANISM_WEB=/path/to/organism/web node --test tests/*.test.mjs`.
  Exercise a real two-device handoff separately with the steps above.

## How it works

- Supabase Auth identifies the person. No voiceprint, device fingerprint,
  name or similarity score grants access. Each entity in an account gets
  its own conversation and relationship state.
- The database checks the signed session ID and account against Auth on
  each memory operation. A private helper does only this check. The
  public function runs with the caller's privileges. Signing out blocks
  further memory access even while an old access token is unexpired.
- An authenticated attach grants one tab a 75-second lease bound to its
  Supabase session and a fresh device UUID. The active tab renews it every
  24 seconds. A second device waits for release or expiry. No automatic
  takeover. Hiding the page ends the session. A network loss can prevent an
  in-flight save or release. Reopen after the timeout to check the last
  saved exchange.
- The server reconstructs the active entity's state from bounded, timestamped text.
  Time comes from Postgres. Time apart ages interests, while a new pause
  starts on attachment. Explicit English project phrases open possible
  topics. The existing initiative policy considers eligible goals, social
  confidence, curiosity and caution. A concrete project can also qualify
  for clarification with a bonus of 0.06 times remaining interest.
- No extra model call is used to remember a project. The return question
  uses a phrase from the original message. This recognizer can miss indirect
  plans, misunderstand closures or overlook sensitive information. A
  suggested project from the model alone cannot start a thread.
- A question must be reserved at the current revision before display or
  playback. A separate receipt records the delivered prefix. If the tab
  disappears before acknowledgement, a new attachment treats the delivery
  as interrupted with no confirmed words. It does not automatically repeat
  the question. The client reports playback, which cannot establish what a
  person actually heard.
- Durable quiet requests survive
  trimming. The observer can correct a human message, forget an exchange
  or forget all. An edit clears potentially dependent assistant replies
  from that point forward and preserves later human messages. Forget all
  advances the account revision to reject stale writers.

## Privacy

Save only material you are comfortable storing with the preview operator
and Supabase. This is a personal pilot. The text is readable by the service.
The app stores no audio. Browser recognition, when enabled, can send audio
to the browser provider. A live model receives the current message and a
limited speaking cue. Sharing recent history is optional. Private reflections,
scores and login credentials stay out of the model request. Provider retention
and database backups are separate from the app's deletion controls.

Session credentials use host-only Secure, HttpOnly, SameSite=Strict cookies.
The refresh cookie has a 14-day lifetime, renewed on rotation. A signed-in
browser can reopen its account. Do not leave it signed in on a shared device.
Changing the preview hostname requires a new sign-in. The same database
and account retain the conversation across preview updates.

## Operator setup

1. Use a dedicated Supabase project with email confirmation on and anonymous
   sign-ins off. Keep `lumen_private` outside exposed schemas. Leave the
   public schema available to the Data API for the one invoker RPC. Run
   [the bootstrap](../deploy/private_lumen.sql) once as project owner.
   Run [the rollback-only SQL checks](../tests/private_lumen.sql) on the
   isolated project. Check database advisors and grants.
2. Set the Auth Site URL to your HTTPS Lumen entry point. In both **Confirm
   sign up** and **Magic link or OTP**, replace the default link with the
   numeric `{{ .Token }}` and use the subject **Your Lumen sign-in code**.
   The sign-in form accepts 6–12 digits. It rejects links, and the server
   checks the confirmed email before issuing cookies.
   See [passwordless email](https://supabase.com/docs/guides/auth/auth-email-passwordless)
   and [SMTP limits](https://supabase.com/docs/guides/auth/auth-smtp).
   Use a project team address with Supabase's built-in sender. Configure
   SMTP separately for additional testers.
3. Set `LUMEN_SUPABASE_URL` to the project's HTTPS origin without a trailing
   slash and `LUMEN_SUPABASE_PUBLISHABLE_KEY` to its `sb_publishable_` key
   for the intended preview. Never supply a service role or secret key.
   The server verifies the user through Auth, then calls the RPC with that
   user's access token. Keep Vercel deployment protection enabled.
4. Build with `python -B scripts/build_lumen_preview.py /path/to/empty-output`
   and deploy the output as a protected preview. On a shared Vercel project
   you can set the two variables in the build shell and add
   `--bundle-supabase`. This pins the public settings to this one function
   bundle without changing other deployments. Keep the output outside the
   checkout and verify `privateEnabled` on `GET /api/lumen`. Missing configuration,
   loopback and production builds keep private sign-in unavailable. The
   preview may offer Gemini Flash Lite and GPT-4.1 mini through the configured Vercel AI Gateway.
   Real provider usage can incur charges. Check the configured budget.
5. Before inviting anyone, test a fresh sign-in on both devices, one
   live turn, microphone interruption, account separation, lease expiry,
   correction, deletion and a timed return. Verify that Guest has no access
   to private history. Do not publish credentials or transcripts.

Run `python -B -m unittest discover -s tests -q` and
`node --test tests/*.test.mjs`. The HTTP tests substitute the external Auth,
database transport and model. The SQL checks exercise the actual Postgres
function. Use the [voice validation guide](talk-to-lumen.md) for the optional
Organism checkout and real-device checks.
