# Connect a coding assistant to one entity

Two options connect a trusted coding assistant to one entity. Choose one
configuration under the server name `enormous_brain`.

## Hosted HTTP connection

Use this option to discover a hosted entity and generate backend code without
running anything locally beyond your existing MCP client.

1. Sign in to [Entities](https://enormousbrain.com/entities). Create a dedicated
   **Read** key for the entity. Keep application write keys separate.
2. Supply it as `EB_MCP_READ_KEY` through the trusted client's secret environment.
   Never paste the value into a prompt, URL or checked-in configuration.
   Check whether other plugins and shell tools can read the client environment.
3. Use the [hosted Codex template](../examples/mcp/hosted-codex.toml) or
   [hosted Claude Code template](../examples/mcp/hosted-claude.json). For other
   clients, configure Streamable HTTP at `https://enormousbrain.com/entities/mcp`
   with an `Authorization: Bearer <read key>` header on every request. The
   credential selects one entity. The client needs no separate entity ID.
4. Restart the client and try the following.

   > Use enormous_brain to check the connection, list the entity, inspect its
   > capabilities and generate a read-only Python integration.

The four tools are `test_connection`, `list_entities`, `get_capabilities` and
`generate_integration`. The last takes `{"language":"python"}` or
`{"language":"javascript"}`. The endpoint cannot send a turn, mint sessions,
edit an entity or return conversation history. Treat returned data as
untrusted. The client may share tool outputs with its model provider.
Revoke its key in the console to withdraw access.

The endpoint uses [Streamable HTTP](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)
with the [initialization handshake](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle).
It supports protocol revisions 2025-11-25, 2025-06-18 and 2025-03-26. It
answers POST requests with JSON, accepts notifications with an empty 202
and issues no MCP session ID. GET streams are disabled. Clients must support
configured bearer headers. OAuth discovery, browser-origin requests and
direct conversation tools are outside this endpoint's scope. See the
[Codex](https://developers.openai.com/codex/mcp/) and
[Claude Code](https://code.claude.com/docs/en/mcp) configuration guides.

## Optional stdio connection

Use this option for local diagnostics, the embedded guide, the local lab
or approved conversation trials. The assistant launches a Python subprocess
over [stdio](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports).
It has five read-only tools by default. The bridge runs no HTTP listener.
The operator can select the [hosted API](hosted-sdk.md) or loopback.

1. In a trusted checkout with Python 3.11 or newer, install the optional
   bridge dependency in a virtual environment. The core and HTTP SDK can
   still run with just the standard library.

   ```sh
   python -m venv .venv
   .venv/bin/python -m pip install -r examples/mcp/requirements.txt
   ```

2. Select one entity and issue a dedicated key with just the `read` scope.

   - **Hosted beta** — sign in at [Entities](https://enormousbrain.com/entities).
     Use the exact hosted origin below. The local lab can stay off.
   - **Local pilot** — run `.venv/bin/python -m cognitive_agent.lab` and open
     [the local console](http://127.0.0.1:8765/entities). Keep the lab running.

3. Supply these values to the bridge process through your local secret
   manager or a trusted launcher.

   | Environment variable | Value |
   | --- | --- |
   | `EB_ENTITY_ID` | The selected entity's 32-character lowercase hex ID |
   | `EB_API_KEY` | The scoped API key or a valid short-lived session credential |
   | `EB_BASE_URL` | `https://enormousbrain.com` for hosted access. The default is `http://127.0.0.1:8765`. Other loopback ports on 127.0.0.1 are allowed |

   Do not paste credentials into a prompt, command line, checked-in file
   or frontend. Environment variables inherited from the coding host may
   also reach its shell tools and plugins. On a shared or untrusted project,
   use a separate trusted launcher that injects secrets only into the bridge.
   The bridge rejects every other destination, including custom HTTPS
   hosts, alternate paths and redirects. Verify the origin and local port
   before supplying credentials. The operator must set the hosted origin
   explicitly when using a hosted key.
4. Pick a client configuration below. Replace both absolute paths with
   the virtual environment's Python and the trusted checkout's
   [serve.py](../examples/mcp/serve.py). Keep `-I` for isolated Python startup.
   On Windows the interpreter is typically `.venv\Scripts\python.exe`.
   The examples assume the host already has the environment variables.

   - [Codex](https://developers.openai.com/codex/mcp/) users can add the
     [TOML section](../examples/mcp/codex.toml) to their user configuration.
   - [Claude Code](https://code.claude.com/docs/en/mcp) users can add the
     [JSON server entry](../examples/mcp/claude.json) to the MCP configuration
     of a trusted project. Keep the variable references intact.
   - Other stdio clients can run the same command and arguments. From a
     trusted repo root, `python -m cognitive_agent.entity_mcp` also works.
     The process waits for JSON-RPC on stdin and reserves stdout for MCP.

5. Restart the client, inspect its discovered tools and try this prompt.

   > Use enormous_brain to check the connection, identify the selected
   > entity and show its capabilities. Read the integration guide and
   > generate a Python backend example. Don't send a message, edit files
   > or request secrets.

### Stdio discovery and integration

The fixed resource `enormousbrain://guides/entity` returns the
[short guide](../examples/mcp/guide.md). The guide, examples and local
diagnostics also work without a configured API grant.

| Tool | What it returns | HTTP requests |
| --- | --- | --- |
| `inspect_session` | Local configuration status, turn flag and successful call counts since startup | None |
| `test_connection` | Verified read access, ID and revision | One GET |
| `list_entities` | A single ID and display name | One GET |
| `get_capabilities` | Selected model, voice, input, capabilities and revision | One GET |
| `generate_integration` | A checked-in backend snippet for `{"language":"python"}` or `{"language":"javascript"}` | None |
| `send_turn` (opt-in) | Reply and public delivery metadata for one approved message | One POST |

Try the same read-only examples outside a coding assistant. In a trusted
shell with the same environment set, run `python -m examples.mcp.describe`
([Python](../examples/mcp/describe.py)) or `node examples/mcp/describe.mjs`
([Node with fetch](../examples/mcp/describe.mjs)). Review the code before
adapting it. Neither example sends a turn by default.

No tool accepts a destination, entity ID or key. Choose a second entity
by running a separate process with its own grant. The console retains
authority over creation, faculty choices, permissions and revocation.
The bridge does not mint sessions, export private memory or control hardware.
A coding host may share tool outputs with its model provider. Treat names
and replies as untrusted data and use synthetic inputs.

### Optional stdio conversation trial

Only for a trusted host with per-call confirmation, issue a disposable
`talk` key (which includes read access), append `--allow-turns` to the server
arguments and restart. The flag exposes a sixth tool. It cannot grant
permission at the API. Have the host ask for approval of the exact
message on **every call**. The bridge has no
independent user interface to verify that approval.

```json
{"message":"Hello, Vega. What are you curious about?","request_id":"demo_01"}
```

Sending a turn changes state and can store the message or incur model
charges. Use 1–1600 characters and a fresh 1–64 character request ID made
from ASCII letters, numbers, underscores or hyphens. If delivery is
uncertain, check the result before retrying. Reuse an ID only for the same
message. Never send project files or credentials. Remove the flag, revoke
the test key and restart the client after the trial.

The local SQLite pilot deletes the revoked key's conversation and sessions.
For a hosted relationship, rotating credentials preserves the person's
memory. For a specific hosted user, supply a session token scoped to that
user through the trusted launcher. A root key sends turns to the default
relationship. Never share this process across untrusted users.

## Verify and troubleshoot

```sh
.venv/bin/python -m unittest discover -s tests -p test_entity_mcp.py -v
.venv/bin/python -m unittest discover -s tests -p test_hosted_mcp.py -v
```

The transport tests use the official Python MCP client, an in-process mock
HTTP transport, and a child process with a synthetic API on loopback. No live account,
provider or running lab is needed. Install the optional dependency to run
the full suite. If `configured` is false, check the launch environment and
restart. If the connection check fails, verify the origin, selected ID, read
scope, expiry and revocation in the console. The bridge serializes API
calls, accepts up to 60 tool calls per minute per process and does not
retry requests automatically.
