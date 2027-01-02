"""No provider, machine credentials or live HTTP. The router separately verifies the bearer."""
from datetime import timedelta
from importlib.util import find_spec
import json
from pathlib import Path
import tomllib
import unittest

from cognitive_agent.hosted_mcp import VERSIONS, handle

HAS_MCP = find_spec("mcp") is not None
if HAS_MCP:
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client
    from mcp.shared.exceptions import McpError

ENTITY = "a" * 32
FAKE = "ebk_" + "a" * 43
PROFILE = dict(id=ENTITY, name="Nova", model="mock", input="text", voice="Text",
               revision=7, capabilities=["read", "talk"], journal="private detail", digest=FAKE)
TOOLS = {"get_capabilities", "list_entities", "test_connection", "generate_integration"}


def rpc(method, **params):
    return {"jsonrpc": "2.0", "id": "event-7", "method": method, "params": params}


class HostedMCP(unittest.TestCase):
    def result(self, body, status=200, profile=PROFILE):
        http, response = handle(body, profile)
        self.assertEqual(http, status)
        self.assertNotIn("private detail", json.dumps(response))
        self.assertFalse(FAKE in json.dumps(response))
        if response is not None and http == 200:
            self.assertEqual(response["id"], body["id"])
            self.assertEqual(response["jsonrpc"], "2.0")
        return response

    def test_templates_point_to_the_read_only_endpoint(self):
        folder = Path(__file__).resolve().parents[1] / "examples" / "mcp"
        codex = tomllib.loads((folder / "hosted-codex.toml").read_text())["mcp_servers"]["enormous_brain"]
        claude = json.loads((folder / "hosted-claude.json").read_text())["mcpServers"]["enormous_brain"]
        for client in (codex, claude):
            self.assertEqual(client["url"], "https://enormousbrain.com/entities/mcp")
            self.assertNotIn("command", client)
        self.assertEqual(codex["bearer_token_env_var"], "EB_MCP_READ_KEY")
        self.assertEqual(claude["headers"]["Authorization"], "Bearer ${EB_MCP_READ_KEY}")

    def test_versions_notifications_and_ping(self):
        for version in (*VERSIONS, "unknown"):
            body = rpc("initialize", protocolVersion=version, capabilities={},
                       clientInfo={"name": "demo", "version": "1"})
            init = self.result(body)["result"]
            self.assertEqual(init["protocolVersion"], version if version in VERSIONS else VERSIONS[0])
            self.assertEqual(init["capabilities"], {"tools": {"listChanged": False}})
        self.assertEqual(self.result(rpc("ping"))["result"], {})
        self.assertIsNone(self.result({"jsonrpc": "2.0", "method": "notifications/initialized"}, 202))
        self.assertEqual(self.result(rpc("initialize"))["error"]["code"], -32602)

    def test_reject_batches_bad_ids_wrong_methods_and_overrides(self):
        for malformed in ([], [rpc("ping")], {}, None, dict(rpc("ping"), jsonrpc="1.0"),
                          *(dict(rpc("ping"), id=bad) for bad in (False, {}, None, FAKE))):
            self.assertEqual(self.result(malformed, 400)["error"]["code"], -32600)
        self.assertEqual(self.result(rpc("unrecognized"))["error"]["code"], -32601)
        for body in (rpc("tools/list", cursor=FAKE), rpc("tools/call", name="send_turn"),
                     rpc("tools/call", name="mint_session"), rpc("tools/call", name={}),
                     rpc("tools/call", name="test_connection", arguments={"url": "https://example.invalid"}),
                     rpc("tools/call", name="get_capabilities", arguments={"subject": "another"}),
                     rpc("tools/call", name="list_entities", arguments={"id": ENTITY}),
                     rpc("tools/call", name="generate_integration", arguments={"language": FAKE}),
                     rpc("tools/call", name="generate_integration", arguments={"language": []})):
            self.assertEqual(self.result(body)["error"]["code"], -32602)

    def test_describe_projection_and_fixed_examples(self):
        listing = self.result(rpc("tools/list"))["result"]["tools"]
        self.assertEqual({tool["name"] for tool in listing}, TOOLS)
        self.assertTrue(all(tool["annotations"]["readOnlyHint"] for tool in listing))
        body = rpc("tools/call", name="get_capabilities", arguments={})
        self.assertEqual(set(self.result(body)["result"]["structuredContent"]),
                         {"id", "name", "model", "voice", "input", "capabilities", "revision"})
        for bad in ({"model": FAKE}, {"capabilities": [{"hidden": FAKE}]}, {"voice": None}):
            result = self.result(body, profile={**PROFILE, **bad})["result"]
            self.assertTrue(result["isError"])
            self.assertNotIn("structuredContent", result)
        for language in ("python", "javascript"):
            response = self.result(rpc("tools/call", name="generate_integration",
                                       arguments={"language": language}))
            code = response["result"]["structuredContent"]["code"]
            self.assertIn("EB_API_KEY", code)
            self.assertNotIn(ENTITY, code)
            if language == "python":
                compile(code, "example.py", "exec")


@unittest.skipUnless(HAS_MCP, "Install examples/mcp/requirements.txt for HTTP client compatibility")
class StreamableHTTP(unittest.IsolatedAsyncioTestCase):
    async def test_official_client_stateless_http(self):
        methods = []

        def transport(request):
            self.assertTrue(request.headers["authorization"] == "Bearer " + FAKE)
            self.assertEqual(request.url.path, "/entities/mcp")
            if request.method == "GET":
                return httpx.Response(405)
            self.assertEqual(request.method, "POST")
            self.assertIn("application/json", request.headers["accept"])
            self.assertIn("text/event-stream", request.headers["accept"])
            body = json.loads(request.content)
            methods.append(body["method"])
            if body["method"] != "initialize":
                self.assertIn(request.headers.get("mcp-protocol-version"), VERSIONS)
            status, data = handle(body, PROFILE)
            return httpx.Response(status, json=data) if data else httpx.Response(status)

        http = httpx.AsyncClient(transport=httpx.MockTransport(transport),
                                 headers={"Authorization": "Bearer " + FAKE})
        async with http, streamable_http_client("https://example.invalid/entities/mcp",
                                                http_client=http) as (read, write, session):
            async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=5)) as client:
                init = await client.initialize()
                self.assertEqual(init.protocolVersion, VERSIONS[0])
                self.assertIsNone(session())
                await client.send_ping()
                listing = await client.list_tools()
                self.assertEqual({t.name for t in listing.tools}, TOOLS)
                for tool in listing.tools:
                    args = {"language": "python"} if tool.name == "generate_integration" else {}
                    answer = await client.call_tool(tool.name, args)
                    self.assertFalse(answer.isError)
                    self.assertEqual(answer.structuredContent, json.loads(answer.content[0].text))
                    self.assertFalse(FAKE in answer.model_dump_json())
                with self.assertRaises(McpError) as error:
                    await client.call_tool("send_turn", {})
                self.assertEqual(error.exception.error.code, -32602)
        self.assertEqual(methods[:2], ["initialize", "notifications/initialized"])
