# Talk to Lumen across devices

**Private memory** is the signed-in mode of [Talk to Lumen](talk-to-lumen.md).
Open `/private` on a configured, access-protected Vercel preview. The ordinary
`/talk` page still starts as Guest. The [Continuity lab](continuity.md) still
lets you vary the day and identity on synthetic stories without an account.
Neither imports anything into a private conversation.

## Try a real handoff

1. On your laptop, open the protected preview. Choose **Private memory** and
   request a sign-in email with your Supabase team address. Preview access
   and the Lumen account are separate. Right-click or long-press the
   confirmation link and choose **Copy Link**. Opening it consumes it.
   Paste it only in the protected Lumen sign-in form and choose **Sign in**.
   If the tab reloads, enter your address and select **I already have the
   email**. Check the account and choose **Continue privately**.
2. For natural conversation, select a live model. **Offline** uses local
   rules for replies. The preview still saves the conversation to Supabase.
   Enable **Share up to six recent exchanges** if the selected model should
   understand the previous turns. This choice resets with a model change.
3. Type or enable voice and the microphone. Talk about a project in your
   own words, such as “I’m printing wider feet for my robot.” Check **Saved
   exchanges** in the observer for **Unfinished**. Wait for **Saved** before
   choosing **End session**. You do not need to set a reminder.
4. On your phone, open the same protected preview and sign in with a fresh
   email for the same address. Choose **Let Lumen ask about an unfinished topic** and optionally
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

## How it works

- Supabase Auth identifies the person. No voiceprint, device fingerprint,
  name or similarity score grants access. Lumen has a fixed identity. Each
  account gets its own conversation and relationship state.
- An authenticated attach grants one tab a 75-second lease bound to its
  Supabase session and a fresh device UUID. The active tab renews it every
  24 seconds. A second device waits for release or expiry. No automatic
  takeover. Hiding the page ends the session. A network loss can prevent an
  in-flight save or release. Reopen after the timeout to check the last
  saved exchange.
- The server reconstructs Lumen's state from bounded, timestamped text.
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
- A session stores up to 32 recent exchanges and at most 90,000 bytes of
  journal JSON. Older entries roll off. Durable quiet requests survive
  trimming. The observer can correct a human message, forget an exchange
  or forget all. An edit clears potentially dependent assistant replies
  from that point forward and preserves later human messages. Forget all
  leaves an empty revision to reject stale writers.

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
2. Default Supabase email templates work with the copy-link flow. The client
   validates the project origin, path and email action, then sends just
   the single-use proof and typed address for verification. It ignores
   redirect destinations. The server checks the confirmed account against
   the address before issuing either cookie. For easier mobile entry or
   mail clients that rewrite or open links automatically, use the numeric
   `{{ .Token }}` in both **Confirm signup** and **Magic Link** templates.
   The same form accepts 6–12 digits.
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
   preview may offer Gemini through the configured Vercel AI Gateway.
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
