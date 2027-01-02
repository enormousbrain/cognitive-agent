# Hosted entity API

The invite-only [developer console](https://enormousbrain.com/entities) runs in your browser. Sign in with your passkey, create an entity, choose your models and test a message in the playground. To integrate your own backend, select **Integrations**, give the application a short label and issue a **Read** key. Store the credential in a secret manager immediately. You can see the full value only at issue or rotation.

## First request

Set `EB_ENTITY_ID` to the selected entity's 32-character lowercase hex ID. Supply `EB_API_KEY` as a secret to your backend. This read-only Python example needs the standard library and no running lab.

```python
from http.client import HTTPSConnection
import json
import os
import re

entity_id = os.environ["EB_ENTITY_ID"]
if not re.fullmatch("[a-f0-9]{32}", entity_id):
    raise ValueError("Check the entity ID")

conn = HTTPSConnection("enormousbrain.com", timeout=25)
try:
    conn.request("GET", f"/entities/v1/{entity_id}", headers={
        "Authorization": "Bearer " + os.environ["EB_API_KEY"]
    })
    response = conn.getresponse()
    if response.status != 200:
        raise RuntimeError(f"Entity request failed with HTTP {response.status}")
    print(json.load(response)["name"])
finally:
    conn.close()
```

## Routes and scopes

Use HTTPS on `enormousbrain.com`, a single `Authorization: Bearer <credential>` header and UTF-8 JSON with `Content-Type: application/json` for POST. Keep credentials out of query strings, browser bundles, model prompts, device firmware and logs. Disable redirects. Use these routes from a trusted backend.

| Method and path | Required credential | Input | Output |
| --- | --- | --- | --- |
| `GET /entities/v1/{id}` | Read | No body | Entity ID, name, model, voice, input, capabilities and configuration revision |
| `POST /entities/v1/{id}/sessions` | Root key | `{"subject":"demo_app_user_7"}` or `{}` | Short-lived token and `expires_at` in Unix seconds |
| `POST /entities/v1/{id}/turns` | Read + talk | `{"message":"Hello","request_id":"first_turn"}` | Entity ID, request ID, reply, delivery, voice and turn revision |

A **Read + talk** key includes read access. Sessions inherit exactly the parent's scope and cannot mint their own sessions. An entity's public description excludes private memories, session data and other integrations.

## How conversations stay separate

An entity can have up to 16 integration grants, including revoked ones. Each grant is a durable connection between the entity and one application. The playground is independent. Direct root-key turns and sessions created with `{}` all share the grant's default conversation. Reserve this for a single operator or personal device.

For an app serving several people, authenticate the person in your own backend first. Look up a random, stable alias in your account store. Use that alias as the session's `subject`. Choose 1–64 ASCII letters, numbers, underscores or hyphens. Avoid email addresses and real names. Never let the browser or a model supply an unchecked alias. If the lookup fails, stop the request. Omitting the field would silently open the shared default conversation.

A grant supports up to 100 distinct named subjects, plus the default. The same alias on another grant addresses a separate conversation. Cache a session per grant and person on your backend. A session lasts about five minutes. Each grant allows eight simultaneous sessions, including any unused sessions still within their expiry window.

## Key lifecycle

| Action | Effect on access | Effect on conversations |
| --- | --- | --- |
| Issue | Creates a fresh grant and credential | Starts empty |
| Rotate | Invalidates the old key and every child session. A revoked grant becomes active again | Preserves every channel on the same grant |
| Revoke | Immediately disables the grant and all sessions | Preserves conversations for later reactivation |
| Forget | Permanently removes the grant and its credentials | Removes all its subject mappings, journals and replay records together |

Rotate an existing grant to keep relationships. Issuing a separate key with the same label creates a new grant. Forget applies to **all people on that grant**. There is no per-person removal control in this beta. Use synthetic data for trials. A deletion cannot recall previously delivered replies or remove provider copies and backups.

## Delivery and limits

Use 1–1,600 characters per message and a unique 1–64 character ASCII request ID containing letters, digits, underscores or hyphens. Reuse the same request ID only for the same text and relationship within 24 hours. A completed retry returns the previous reply. A pending, failed or mismatched retry can return 409. Never replay a turn blindly after a connection failure.

Turn attempts reserve usage before the provider starts. The console's per-key count covers attempts within the previous 24 hours. The daily allowance resets at UTC midnight. Revocation, key rotation and deleting a grant do not refund usage. Each relationship permits one active turn and up to 12 new attempts per minute. The account, entity and provider can each impose additional limits.

| HTTP status | First check |
| --- | --- |
| 400 | Field names, message, request ID and subject format |
| 401 | Expiry, revocation, account access and entity ID |
| 403 | Read versus talk scope and whether a session was used to mint another |
| 409 | A conflicting request ID or another active turn |
| 429 | Session count, subject capacity, rate or daily allowance |
| 502 or 503 | Provider or service availability |

## Verify a disposable grant

1. Use two synthetic aliases and give each conversation a different name to remember.
2. Rotate the key. Verify both old sessions are denied. Open fresh sessions on the same grant and verify each remembers only its own name.
3. Revoke the grant. Verify the last credential can no longer read or send.
4. Forget the grant only when ready to remove both test conversations.

These semantics apply to the hosted service. The [local SQLite pilot](api.md) has different storage and revocation behavior.
