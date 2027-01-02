# Connect an app to a hosted entity

Open [Enormous Brain Entities](https://enormousbrain.com/entities) with an invitation. Sign in, create an entity and try a message in its playground. These steps run entirely in the browser. To connect your own app, copy the entity ID and issue a dedicated **Read** key. Save the key in your backend's secret manager when it appears.

See [the hosted API contract](hosted-api.md) for key rotation, quotas and deletion behavior.

## Check the connection

Set these variables in the trusted process that will call Enormous Brain.

| Name | Value |
| --- | --- |
| `EB_BASE_URL` | `https://enormousbrain.com` with no path, port or trailing slash |
| `EB_ENTITY_ID` | Your entity's 32-character lowercase hex ID |
| `EB_API_KEY` | A scoped API key or an unexpired session token |

Keep keys and tokens out of browser bundles, device firmware, logs and AI prompts. Do not accept an API destination from a client. With the variables set on your backend, read the public profile.

```python
from cognitive_agent.sdk import EntityClient

entity = EntityClient.from_env()
profile = entity.describe()
print(profile["name"], profile["capabilities"])
```

The Python example uses the standard library and this repository's `cognitive_agent` package. A [standalone Node example](../examples/mcp/describe.mjs) uses built-in `fetch`. Neither needs a local lab. If you omit `EB_BASE_URL`, the SDK still defaults to a local lab for existing integrations. Set the hosted origin explicitly before supplying a hosted credential.

## Pick the right conversation

The entity has one identity. Each person who interacts with it needs their own conversation.

- **One operator or dedicated device** can use a **Read + talk** key directly. A turn sent with a root key uses the default relationship. Any caller sharing that relationship can influence later replies.
- **Several users of your app** should receive separate relationships. Authenticate each person in your app. On your backend, look up a stable, opaque alias for that user, scoped to your app. Store it across logins and devices. Use a random identifier with 1–64 ASCII letters, digits, underscores or hyphens. Avoid email addresses, names, account numbers and other personal data.
- **Credential rotation** is separate from the person's identity. Keep their alias stable when replacing your key. Revocation is an access control action. Treat requests to forget a person as a separate data operation.

Never let an untrusted browser, device or model choose another person's alias. A missing lookup must stop the request. Falling back to a default conversation could mix several people's memories.

### Issue a user session

Use a dedicated **Read + talk** key in the backend. This example opens a session when a verified user joins.

```python
from cognitive_agent.sdk import HOSTED, EntityClient

def open_relationship(subject):
    owner = EntityClient.from_env()
    lease = owner.session(subject=subject)
    person = EntityClient(HOSTED, owner.entity_id, lease["token"])
    return person, lease["expires_at"]
```

Pass a stable alias from your own account store. Cache the resulting client on the server per entity and subject until shortly before `expires_at` (Unix seconds). Sessions last about five minutes. The beta supports eight active sessions per key. Reuse a valid session for multiple turns and serialize concurrent refreshes for the same person. Keep the session token private.

For a single test with a synthetic account, try this with the same Python setup.

```python
from uuid import uuid4

person, expires = open_relationship("demo_user_7")
event_id = uuid4().hex
reply = person.turn("I'm learning how a walking robot balances.", request_id=event_id)
print(reply["reply"], reply["delivery"])
```

For Node, [openRelationship](../examples/mcp/hosted-turn.mjs) exposes a server-side handle with `expiresAt` and `turn(message, requestId)`.

### Direct HTTPS contract

Use `Authorization: Bearer <credential>` with the exact host `https://enormousbrain.com`. Send JSON POST bodies with `Content-Type: application/json`. Disable redirects. Use your backend for this traffic.

| Method and route | Body | Purpose |
| --- | --- | --- |
| `GET /entities/v1/{id}` | None | Read the public profile and capabilities |
| `POST /entities/v1/{id}/sessions` | `{"subject":"demo_user_7"}` | Open a short-lived relationship with a root credential |
| `POST /entities/v1/{id}/sessions` | `{}` | Use the default relationship for a single operator |
| `POST /entities/v1/{id}/turns` | `{"message":"Hello","request_id":"event_1"}` | Send one turn under the selected credential |

Use 1–1,600 characters per message. Generate a fresh request ID of 1–64 ASCII letters, digits, underscores or hyphens for each intended turn. Preserve it before sending. If you must retry a delivery, reuse it only for the exact same message and relationship within the server's replay window. Report conflicts, expiry and exhausted quotas to your app. Avoid automatic replay after an uncertain network result. A turn can affect future replies and use the account's model allowance.

### Verify separation

With two synthetic accounts, introduce a different name to each. Reconnect using new sessions for the same two aliases. Ask each conversation what it recalls. Verify a third, new alias has neither name. Revoke the test key and verify its old sessions can no longer read or send. Rotate the original grant to reactivate it. The same aliases should reconnect without mixing their histories.

Use [the MCP guide](mcp.md) to connect a coding assistant to one hosted entity over read-only HTTP, without a local bridge. Use [the local API guide](api.md) for the separate SQLite pilot, which has different relationship and deletion behavior.
