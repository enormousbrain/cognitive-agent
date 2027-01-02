# What Stays With Me

Two entities hear the same story. After forty more exchanges, both have lost
the original conversation from their working journals. What will each still
remember? Which question, if any, will each decide to ask?

## Try it in Entity Studio

Run `python -m cognitive_agent.lab` and open
[What Stays With Me](http://127.0.0.1:8765/studio#stays), or choose it from
**Experiment** in the protected Studio preview. The comparison uses synthetic
conversations and a simulated clock. It needs no account and calls no model.

The view opens on the phone return. Visit **Early days** to see the three
conversations that shaped each listener. **Shared story** explains why one
clause won. **40 turns later** shows what survived outside the journal.
**On return** shows each decision after 20 seconds of silence. Open
**Inspect memory** for the source, scoring terms, remaining strength,
confidence, recurring interests, direct recall and initiative threshold.

> I’m testing wider feet on my robot. I’m recording a new rhythm on guitar.

| Try this with Robot & guitar | What to look for |
| --- | --- |
| Different histories, three days | Sol asks about wider feet. Nova asks about the new rhythm. |
| Swap histories | The questions swap while names and model assignments stay put. |
| Same history | Both choose robotics and reach identical scores. |
| Nova has unrelated interests, five days | Both remember the robot. Sol asks about it. Nova keeps the question private. Compare with day three. |
| Ask for quiet | Both keep the experience and refrain from asking. |
| Eight days away | Direct recall still works after the return window closes. |

Try **Garden & telescope** to change the subject. The stories, earlier
conversations and brief acknowledgments are fixed inputs. The selections,
goal scores and questions are computed. Each lane writes and restores a
versioned registry through JSON, changing the model setting before the phone
attachment. Model labels simulate binding changes. They do not measure the
quality of either provider. The controls never read or modify signed-in
conversations.

## Try it with your own entities

1. On a configured [private preview](private-lumen.md#my-entities), open
   **My entities**, select a card and choose **Observer → What stays with me
   → Enable**. Do this separately for each entity. Only future exchanges
   are candidates. The existing short journal is still saved as before.
2. Give one entity several distinct robotics experiences on different days,
   and another several music experiences. Try the story above with both.
   Check the retained excerpts. You can switch models and voices or use
   Offline. Each card owns its memories.
3. Let the recent messages roll off, or use **Test recall** to check what
   each remembers right now. Wait for the saved revision and **End session**.
4. On another device, use the same preview and account. The last selected
   entity returns first. To give it a chance to initiate, allow a question
   about an unfinished topic before attaching. Stay in the foreground and
   wait quietly. Typing, speaking or choosing **Stay quiet** cancels the
   opportunity. A decision to stay quiet is valid. Only one entity can have
   a speaking session at once. For an independent trial of the other one,
   select it, end the session and return after its own time away.

The experiment compresses time. Private conversations always use the
database clock. There is no background listener, scheduled message or
inference job. In the private preview a real sign-in, recording permission
and a live model are separate choices.

## What the entity chooses

| Layer | Stored evidence and lifetime |
| --- | --- |
| Working | Up to 32 editable exchanges, also limited by bytes. |
| Episodic | A short excerpt, source exchange ID, time, topic and the original score contributions. Strength halves every 21 days. Below 0.12, the episode drops out. |
| Semantic | A preferred name for the speaker, preferences and explicit notes can persist without time decay. Themes derive from the surviving sources. |

The extra store holds **up to six items per entity** within its existing
byte budget. An introduction is protected from ordinary capacity eviction.
A newer introduction can replace it. This never renames the entity, changes
its immutable ID, grants access or shares information with another person.
A name and a detail can come from the same source.

At commit, the host evaluates a bounded set of English cues from the
person's completed message. It skips interrupted turns, questions and some
sensitive phrases. It considers first-person projects, experiences,
preferences, introductions and explicit notes. It ranks eligible details
by curiosity, affect, surprise, interest, goal relevance, recurring themes,
relationship information and the opportunity for a later question.
At most one detail above the experimental floor of 0.43 survives alongside
a possible introduction. A stronger candidate can displace a weaker
memory. A rejected excerpt is never copied into long-term memory.

**Importance** describes the original decision. **Strength** describes
how much remains. **Confidence** is a heuristic about the source of the
report. One speaker supplies one correlated source. With the kernel's
Beta(1,1) prior, a report weighted 0.35 yields about 57% support. A
first-person name or preference weighted 1 yields about 67%. Neither
number is a calibrated probability of truth. Repeating a story, changing
models, asking for recall or replaying a checkpoint provides no independent
corroboration. This pilot has no independent verification source.

**Between visits**, consolidation uses elapsed time on access and persists
the result on the next write. Two or more UTC days of retained episodes
or preferences can form a theme. Each day contributes only its strongest
sample. Themes and open projects can restore private investigation goals.
Project interest halves every five days. A goal must still pass the
ordinary governance and initiative checks. Only an eligible open project
can supply wording for a retained follow-up. It expires seven days from
the story, including the ten minutes taken by the intervening exchanges.
Reserving a question closes the project before playback. There is no
second vote for the same source from the recent journal.

## Control and scope

- **Inspect or forget** shows retained sources, including those whose
  originals have rolled off. **Forget exchange** removes all items from
  that source, the original if present and later potentially dependent
  answers. Other human messages remain. The learned voice resets.
- Correcting a recent exchange retracts its retained items. For an older
  memory, forget its source and share the correction as a new observation.
  Themes are calculated again from the remaining evidence.
- A recognized request such as “Don't bring up that story” suppresses
  prior retained details and themes. This is a conservative boundary.
  Use the explicit controls for deletion. Free-form privacy language can
  be misunderstood. Avoid sensitive information in this pilot.
- **Turn off and erase** removes the entity's long-term items and local
  recall answers and follow-ups. Recent user messages remain in working
  memory. **Forget all** clears both stores and voice learning history
  while keeping the entity, settings and opt-in choice.
- The long-term store and its scores stay out of external model prompts.
  Direct recall and interest probes run locally on the host. A live
  provider still sees the message you send. When you opt into recent
  history, its original recent exchanges can include the same information.
  Local recall, interest answers and automatic questions are excluded.
- The application uses one existing account lease, revision and 128 KiB
  database row. Retention shares space with the selected journal, so older
  turns can roll off sooner. Enabling it writes a version 3 record.
  Use the **updated preview on every device**. Older builds cannot open
  that record. Turning retention off for all entities returns to the older
  format and erases their long-term stores. No schema migration is required.

## Verification

Run `python -B -m unittest discover -s tests -q` and
`ORGANISM_WEB=/path/to/organism/web node --test tests/*.test.mjs`.
The reference voice test uses a separate Organism checkout. The tests
exercise the counterfactuals, age and capacity limits, permissions, stale
updates, correction, deletion, model-history isolation and two simulated
clients against the preview handler. A physical laptop-to-phone trial
requires the signed-in preview.
