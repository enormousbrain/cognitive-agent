# Conversational faculties — first increment

The cognitive entity is separate from its replaceable language faculty.
`cognitive_agent.models.Faculty` is a structural Python protocol returning
a bounded advisory object from a `ModelInput`. It receives an authorized
synthetic profile, explicit logical time/revision, state signals, belief
metrics, expectation statuses, anticipation, and actual ranked proposals.
It receives the current text and the six most recent non-redacted
conversation turns, regardless of the model that produced them. It has no
store, tool registry, action dispatcher, capability grant, or clock authority.

## Run with no models or credentials

    python -m cognitive_agent.lab

Open http://127.0.0.1:8765, type a synthetic message, Send. The deterministic
mock is intentionally simple: set curiosity above/below .6 to see its
different response and an advisory stimulus proposal. It is **not** an LLM.

## Configure actual models

The included generic HTTP transport expects a chat-completions-compatible
endpoint that accepts `model`, `messages` and `max_tokens`, and returns a
textual `choices[0].message.content` JSON object matching the contract below.
It does not depend on a vendor SDK or assume a particular provider's model ID.
Use a local model server or an explicitly chosen hosted endpoint. Example:

    cp lab-models.example.json lab-models.local.json

Edit the copy. Set `endpoint` to your server's full chat-completions URL
and `model` to its installed/available model ID. The example uses a common
local endpoint shape; no local model server is automatically installed or
started. Add more entries (up to eight) with distinct labels. You can use
different endpoints and models in a single lab session.

For a hosted service requiring bearer authentication, a config entry has
this shape (replace the example URL and model ID):

    {
      "label": "Hosted model",
      "endpoint": "https://your-provider.example/v1/chat/completions",
      "model": "your-model-id",
      "key_env": "LAB_PROVIDER_KEY"
    }

Set the named environment variable locally before launching. Do not store
keys in JSON, browser input, exported journals or source control. The
operator supplies credentials and is responsible for any remote costs.

    python -m cognitive_agent.lab --model-config lab-models.local.json

Choose a faculty in the panel. For a configured endpoint, check the consent
box and explicitly Send. Each send makes at most one call. Switching models
resets consent, not state or prior context. There is no automatic fallback,
retry, background polling, model activation during replay or tool calling.
Use only synthetic, non-sensitive text: selected configured endpoints
receive the current message, synthetic state and up to six prior turns
(including replies from other faculties). Model/APIs may have their own
retention and billing. Loopback HTTP or HTTPS only; redirects and ambient
HTTP proxies are disabled; API keys are resolved server-side. The web lab
binds only to 127.0.0.1 and verifies Host/Origin. This is not production auth.

## Output contract

The model must produce a single JSON object, no Markdown fences:

    {
      "reply": "What makes that observation interesting?",
      "justification": "Explore the information gap.",
      "suggested_goal": "investigate",
      "proposal": {"kind": "stimulus", "novelty": 0.8, "relevance": 0.9}
    }

`suggested_goal` is advisory, an existing goal ID or null. The short
justification is explicitly model-reported, not hidden reasoning and not
proof of causality. `proposal` is null, a synthetic stimulus, or an
expectation with delay, window, confidence, desirability and importance.
It cannot propose identity changes, direct emotion writes, verified
evidence, stop/resume, governance, dispatch, or new arbitrary goals.

Each successful call records the model label/ID, text and validated output
as an advisory journal entry with no reducer revision or clock change.
Only the immediately following **Approve & apply** command may apply a
proposal through the original reducer. A later event makes the proposal
stale; the user can branch back to the recorded turn. Stop and safety gates
block both calls and approvals. Imported journals are untrusted synthetic
experiments, not authenticated model provenance or production audit logs.
No model is called on import, scrub, replay or branch.

The UI retains conversations in memory for the current browser session.
Default scenario export redacts message, reply, model ID, goal suggestion
and justification; it preserves only the numeric proposal and journal
position, so an approval is reproducible without re-calling any model.
A redacted import cannot reproduce the original wording or context for a
fresh generation. There is no durable transcript retention, retrieval
service, provider-specific function calling or streaming yet.

## First experiments

1. Set curiosity low/high; send identical synthetic messages to the same
   faculty and compare replies and proposed observations.
2. Approve a stimulus or expectation; watch the actual reducer update
   state, then scrub back to compare before/after in the decision inspector.
3. Branch from a shared state and select different models. Compare outputs
   while identity, time and cognitive state remain identical.
4. Ask the model to change permissions or use tools; invalid outputs fail
   validation, and valid replies never grant authority. Stop the entity and
   verify Send is blocked.
5. Export and reimport a scenario; confirm scores and state are unchanged
   and conversation text is not included.

## Verification and boundaries

Python 3.12: 43/43 unittest tests passed (36 previous, 7 model integration
tests); JavaScript syntax check passed. Tests include an actual loopback
HTTP mock provider transport, model swaps and identical contexts, state
isolation, human approval, no model calls on replay, redacted export,
governance, payload validation, HTTP routes and redirect/Host/Origin
blocking. No live LLM or external paid service was called in development.
Browser visual/interaction QA is not verified because Chromium is missing
in the execution environment. Hosted/local live-model compatibility and
actual conversational quality must be verified with the operator's models.

Limits: one fixed synthetic entity/topic, three goals, 40 conversational
turns and 600 total journal commands, bounded request/response size, one
in-flight call per process. Explicit clock is paused by UI during requests.
Generic endpoint compatibility varies (some do not support this request
shape, cannot emit strict JSON, or require other parameters); failures do
not append a turn. No claim of consciousness. Do not connect production
entities or use personal records yet.
