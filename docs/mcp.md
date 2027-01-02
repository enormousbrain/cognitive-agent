# Connect a coding assistant to one entity

Use the [Model Context Protocol](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)
to let a local coding assistant discover the selected entity, check a grant
and generate a backend example. The assistant launches a Python subprocess
over stdio. It has five read-only tools by default. The bridge runs no HTTP
listener and only contacts the operator's loopback API.

## Set up a local pilot

1. In a trusted checkout with Python 3.11 or newer, install the optional
   bridge dependency in a virtual environment. The core and HTTP SDK can
   still run with just the standard library.

   ```sh
   python -m venv .venv
   .venv/bin/python -m pip install -r examples/mcp/requirements.txt
   .venv/bin/python -m cognitive_agent.lab
   ```

2. Open [Entities](http://127.0.0.1:8765/entities), select a disposable
   entity using the mock model and open **Integrations**. Issue a dedicated
   key with just the `read` scope. Keep the lab running.
3. Supply these values to the bridge process through your local secret
   manager or a trusted launcher.

   | Environment variable | Value |
   | --- | --- |
   | `EB_ENTITY_ID` | The selected entity's 32-character lowercase hex ID |
   | `EB_API_KEY` | The scoped API key or a valid short-lived session credential |
   | `EB_BASE_URL` | Optional, defaults to `http://127.0.0.1:8765`. Only `http://127.0.0.1` with an optional port is accepted |

   Do not paste credentials into a prompt, command line, checked-in file
   or frontend. Environment variables inherited from the coding host may
   also reach its shell tools and plugins. On a shared or untrusted project,
   use a separate trusted launcher that injects secrets only into the bridge.
   Verify what owns the local port before supplying credentials.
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

## Discovery and integration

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

## Optional conversation trial

Only for a trusted host with per-call confirmation, issue a disposable
`talk` key (which includes read access), append `--allow-turns` to the server
arguments and restart. The flag exposes a sixth tool. It cannot grant
permission at the API. Have the host
ask for approval of the exact message on **every call**. The bridge has no
independent user interface to verify that approval.

```json
{"message":"Hello, Vega. What are you curious about?","request_id":"demo_01"}
```

Sending a turn changes state and can store the message or incur model
charges. Use 1–1600 characters and a fresh 1–64 character request ID made
from ASCII letters, numbers, underscores or hyphens. If delivery is
uncertain, check the result before retrying. Reuse an ID only for the same
message. Never send project files or credentials. Remove the flag, revoke
the test key and restart the client after the trial. Revocation deletes
that key's conversation and sessions.

## Verify and troubleshoot

```sh
.venv/bin/python -m unittest discover -s tests -p test_entity_mcp.py -v
```

The transport tests use the official Python MCP client, a child process
and a synthetic HTTP server on a random loopback port. No live account,
provider or running lab is needed. Install the optional dependency to run
the full suite. If `configured` is false, check the launch environment and
restart. If the connection check fails, verify the port, selected ID, read
scope, expiry and revocation in the console. The bridge serializes API
calls, accepts up to 60 tool calls per minute per process and does not
retry requests automatically.
