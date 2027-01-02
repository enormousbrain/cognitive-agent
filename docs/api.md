# Give one application access to an entity

Create a test profile in the [local console](console.md). Leave both models offline for this trial. Under **Integrations**, issue a **Read + talk** key. Supply it as `EB_API_KEY` through a trusted secret manager. Copy the entity ID into `EB_ENTITY_ID`. The local client defaults to the lab at `http://127.0.0.1:8765`. A different origin can be supplied in `EB_BASE_URL`.

Use Python 3.11+ from the repository root.

```python
from cognitive_agent.sdk import EntityClient, EntityError

owner = EntityClient.from_env()
print(owner.describe()["name"])
grant = owner.session()
device = EntityClient("http://127.0.0.1:8765", owner.entity_id, grant["token"])
try:
    event = device.turn("I'm building a robot.", request_id="trial_one")
    print(event["reply"], event["delivery"])
except EntityError as problem:
    print(problem.status, problem.code)
```

The root and session share one journal. Use a fresh request ID for a new turn. To test a retry, repeat that exact message and ID. The turn revision and usage count should stay the same. Revoke the key in the console, then try `device.describe()` and expect 401.

## Authority

| Credential | Describe | Send | Mint a session | Access operator settings or private Studio |
| --- | --- | --- | --- | --- |
| Read key | Yes | No | Read | No |
| Read + talk key | Yes | Yes | Read + talk | No |
| Five-minute session | Yes | Inherited | No | No |

One operator can issue up to 16 active keys per entity. Random keys and session credentials are shown once. SQLite stores their digests. A key authorizes **one relationship**. Give different people different keys. An integration can receive information from its own prior exchanges in future replies. Neither the operator playground nor another key contributes history. A profile change applies to every relationship, including the choice to share recent context with a model.

The server rechecks authorization before returning a new reply and committing memory. Revoking the parent deletes that relationship's journal, sessions and replay records. A call already sent to a model may complete at the provider. Revocation cannot undo that disclosure. Each playground and integration journal is bounded to 32 recent exchanges. For retry safety the host additionally stores fingerprints and completed public replies for 24 hours, cleaned up on subsequent new turn reservations. Revocation removes them immediately.

## Failure and retry

The SDK generates an ID by default. Specify an ID before the first call if you need safe retries after loss of connectivity. Only retry with the same ID and same text within the 24-hour window. A failed, pending or mismatched attempt returns 409 on reuse. It consumes one unit once reserved even if generation fails. A quota rejection before reservation consumes nothing. A profile revision describes configuration. An API turn revision orders committed turns for that entity across grants. Gaps are normal.

The SDK makes no automatic retries, follows no redirects and ignores environment proxy settings. Use the [HTTP contract and API-only host](public-host.md) for infrastructure details. This pilot has no managed accounts, billing or internet-facing service. The browser console uses loopback administration and the protected hosted playground has no key-management endpoint.
