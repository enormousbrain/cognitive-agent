# Run the entity API on its own

For a local integration pilot, the lab already serves `/v1/` at
`http://127.0.0.1:8765`. An operator who needs a separate upstream can
run just the scoped API on port 8766. The second listener has no console,
assets, model catalog, account routes or device controls.

## Start both processes

Run these in separate terminals on the same trusted machine, as the same
user. Both default to `~/.cognitive-agent/developers.sqlite3`. To change
the file, pass the same absolute `--developer-db` path to both commands.
The default model runs offline. Use the same trusted `--model-config` file
on both processes for configured faculties.

```sh
python -m cognitive_agent.lab
python -m cognitive_agent.public_api --port 8766
```

Open [Entities](http://127.0.0.1:8765/entities), select a test entity and
issue a dedicated read key under **Integrations**. Set `EB_ENTITY_ID` and
`EB_API_KEY` in the backend's secret environment. From the checkout run

```sh
EB_BASE_URL=http://127.0.0.1:8766 python -c 'from cognitive_agent.sdk import EntityClient; print(EntityClient.from_env().describe()["name"])'
```

The name should match your selection. For this disposable test grant,
revoke it and repeat the lookup to verify denial. Revocation also removes
that grant's sessions, journal and replay records.

## Request contract

Send exactly one `Authorization: Bearer …` header. Replace `{id}` with the
selected entity's 32-character lowercase hex ID. Use the [Python
SDK](../cognitive_agent/sdk.py) from a trusted backend.

| Method and path | Input | Result |
| --- | --- | --- |
| `GET /v1/entities/{id}` | No body | Public description, capabilities and revision |
| `POST /v1/entities/{id}/sessions` | `{}` | Short-lived credential and expiry |
| `POST /v1/entities/{id}/turns` | `{"message":"Hello","request_id":"first_01"}` | Reply, delivery, voice, IDs and revision |

Each POST needs UTF-8 `application/json`, a single `Content-Length` and at
most 24 KiB. The server rejects duplicate keys, extra fields, query strings,
chunked or encoded bodies, `Origin` and `Sec-Fetch-Site`. A turn accepts
up to 1,600 characters and a 1–64 character request ID using ASCII letters,
digits, underscores or hyphens. Sending a turn can change persistent state
and incur model charges. Give each distinct message a new ID.

Both key types can read. Only a `talk` grant can send turns. A key can
mint up to eight active five-minute sessions sharing its scope and
conversation. Keep one grant per relationship. Each grant allows 12 new
turn attempts per minute, subject to the entity's shared daily budget.
A completed turn can be replayed for 24 hours with the same ID and exact
message. A conflicting or unfinished request returns HTTP 409.

## Routing boundary

The API binds only to `127.0.0.1`. If using a trusted local reverse proxy,
route only these three paths to the API port. Set the upstream Host to
`127.0.0.1:8766` (or your chosen port), preserve browser-origin headers and
forward one bearer header and a bounded, uncompressed body with its length.
Keep the lab port private. Disable retries on POST, caching, and logs of
headers, bodies or raw URLs. A session response contains a credential.

This is a single-operator SQLite pilot. The listener provides no TLS,
account enrollment, proxy authentication or per-client traffic controls.
Before any remote exposure, enforce HTTPS, access restrictions, concurrency
and rate limits at the trusted edge. Keep long-lived keys out of browsers
and coding prompts.
