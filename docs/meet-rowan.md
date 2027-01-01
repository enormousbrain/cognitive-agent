# Lumen meets Rowan

**Can caution give curiosity a direction?** Lumen is fascinated by a
stranger at a puzzle workshop. Rowan wants to borrow the only optical reader
Lumen can use for an upcoming lesson. A friendly conversation says little
about whether someone will return borrowed equipment on time. Can Lumen
find a way to learn more while keeping the lesson within reach?

Run `python -m cognitive_agent.lab` and select
[Meet Rowan](http://127.0.0.1:8765/study#meeting). This local simulation
uses synthetic encounters, fixed dialogue and a deterministic policy.
No private records, live models, device controls or external services are
needed. The experiment runs only when you supply a turn or replay a journal.

## Run the reader trial

1. Start **Meet Rowan** with exploratory temperament and reflection on.
   Lumen forms a private question about Rowan. Inspect the public transcript.
2. Keep the reader request selected. For an unconstrained comparison, check
   **Allow a simulated reader loan this turn** every time it is available.
   Select **Let Lumen decide**. Lumen chooses what to check. The operator
   supplies observations and constraints, never an action or a trust score.
3. Provide an on-time result for the shared history. Do the same for the
   practice card. Check the loan permission on the card result if you want
   lending to be an eligible choice. Permission resets on every turn.
4. Once the reader is on loan, save checkpoint A. Report an on-time return,
   then select **Check lesson access**. Restore A and report a late return
   instead. Compare what Lumen learned. Unknown results add no evidence
   and leave the reader unresolved.
5. Start again. Under **Resources and future learning**, remove the record,
   remove both checks, or vary the value of later learning. Compare the
   scores with a late record or an unavailable resource.

The timeline, branch controls, two versioned SQLite slots and export format
are shared with the [week experiment](longitudinal-study.md). Saving includes
the pending item. Results must name that item. The lab rejects stale results
for a different item, duplicate completed checks and commands that inject
a choice. **Stop activity** blocks all meeting decisions and new observations.
Advancing time can change drives and affect but cannot resolve a loan.

## Results with the default temperament for this experiment

These observations use an exploratory Lumen, full charge, a future lesson
value of 85/100 and loan permission on each decision unless stated otherwise.
A check is an opportunity to observe an outcome. Selecting a check alone
adds zero evidence.

| Change to the trial | Observed choice or consequence |
| --- | --- |
| Both checks available | Lumen checks the shared record before risking any item. |
| On-time record | The estimated chance of a timely return rises from 50% to 67%. Lumen tests a replaceable card. |
| On-time record and card | The estimate reaches 75%. Lumen lends the reader when authorized. |
| Same two returns, loan permission withheld on the final decision | Lumen retains the reader even though lending has the higher raw score. |
| Late record | Lumen retains the reader. |
| No shared record | Lumen tries the card first. |
| Neither check available | Lumen retains the reader. Setting the future lesson value to zero changes this decision to lending with the same evidence and permission. |
| On-time reader return or retained reader | The lesson creates one observation about how rotating a tile changes the hidden route. |
| Late reader return | The lesson creates no observation about the route. |

A 75% estimate from two checks is a toy model's posterior mean. It offers
no guarantee about the next return. The numbers and decisions are useful
for testing causal relationships within the simulation.

## How the strategy emerges

The workshop policy in `meeting.py` and `loan.py` chooses among bounded
actions. The available tests and wording are authored. There is no prescribed
order, required number of positive answers or hidden future outcome. Each
turn selects the highest eligible score. Expanding a candidate shows the
terms and any blocking conditions.

- **Specific evidence.** General workshop promises and on-time equipment
  returns are separate claims. Each starts with a Beta(1,1) prior. The
  repeat cue reuses the source group. A record, practice card and reader
  have distinct sources and can contribute once each. Caution reflects
  estimated failure, limited evidence and disagreement.
- **Value of a check.** For each available check, the planner considers
  hypothetical on-time and late outcomes. It weights the better of keeping
  or lending under each outcome by its estimated probability. It adds a
  curiosity-weighted estimate of uncertainty reduction, then subtracts
  effort, energy and the risk of losing the practice card. Forecasts never
  enter the evidence store. A result requires a separate operator event.
- **Value of future access.** The score for lending weighs cooperation
  against an expected missed lesson, uncertainty and energy cost. The
  simulation represents preserving the ability to learn through the value
  of one finite opportunity. There is no general survival objective or
  ability to delay or override stop.
- **Limits.** The one-step forecast assumes binary, independent outcomes and
  uses the current grant for its estimate. Real checks may be correlated
  or poor predictors of behavior with valuable items. The policy cannot invent
  entirely new experiments or infer a person's character. The reader and
  lesson are simulated. Timing is supplied by explicit outcomes.

## Try a conversation without the loan

Select **Social exchange demo** and press **Play**, or select **Meet Rowan**
and change the first cue to an invitation. With no invitation, Lumen can
wait or reflect. An invitation allows a low-risk question. A separate,
turn-scoped grant permits one fixed preference. Withdrawing the invitation
prevents further speech. The reader request permits discussion of the
loan only. The observer can see the private goal, which never gets inserted
into the public dialogue.

With limited charge, speaking can use up the opportunity to observe a
later demonstration. Try the same invitation at full charge, limited
charge, and limited charge with the future value at zero. The default
choices are to ask, wait, then ask. This energy tradeoff is evaluated per
turn. The reader trial also changes subsequent access to evidence.

The **What would change?** panel rescales one input at a time for the
current decision. Low curiosity uses 0.10 and ignoring future learning uses
zero. These comparisons do not feed a real outcome back into an alternate
history where the check might never have happened. To follow another path,
branch and supply new outcomes.

Only the local observer can see the full trace in this design. Anyone with
the journal can reconstruct it. Keep the lab on a trusted machine and use
synthetic inputs exclusively.
