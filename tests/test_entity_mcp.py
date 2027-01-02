"""One MCP client + a real stdio subprocess + an isolated synthetic HTTP API."""
from contextlib import asynccontextmanager
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.util import find_spec
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import tomllib
import unittest
from unittest.mock import patch

from cognitive_agent.entity_mcp import EXAMPLES, GUIDE_URI, SNIPPETS, TOKEN, _client, _invoke
from cognitive_agent.sdk import HOSTED


HAS_MCP = find_spec("mcp") is not None
if HAS_MCP:
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client
    from mcp.shared.exceptions import McpError

ENTITY = "a" * 32
KEY = "ebk_" + "A" * 43
SESSION = "ebs_" + "B" * 43
PATH = "/v1/entities/" + ENTITY
PROFILE = {"id": ENTITY, "name": "Vega", "model": "mock", "voice": "own",
           "input": "text", "capabilities": ["read", "talk"], "revision": 2}


class ExampleTests(unittest.TestCase):
    def test_only_the_operator_can_enable_the_hosted_origin(self):
        with patch.dict(os.environ, {"EB_API_KEY": KEY, "EB_ENTITY_ID": ENTITY}, clear=True), \
                patch("http.client.HTTPSConnection") as https, patch("http.client.HTTPConnection") as http:
            self.assertIsNotNone(_client())  # Default is still the local lab.
            for bad in ("https://example.invalid", "http://enormousbrain.com",
                        HOSTED + "/", HOSTED + ":443", HOSTED + ".invalid", HOSTED + "@example.invalid",
                        HOSTED + "?redirect", HOSTED + "/entities", HOSTED + "\n", "http://127.0.0.1:0"):
                os.environ["EB_BASE_URL"] = bad
                self.assertIsNone(_client())
            https.assert_not_called()
            http.assert_not_called()
            os.environ["EB_BASE_URL"] = HOSTED
            response = https.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = json.dumps(PROFILE).encode()
            client = _client()
            self.assertEqual(_invoke(client, "get_capabilities", {}), PROFILE)
            self.assertEqual(https.call_args.args[0], "enormousbrain.com")
            self.assertEqual(https.return_value.request.call_args.args, ("GET", "/entities/v1/" + ENTITY))
            http.assert_not_called()

    def test_clients_use_the_isolated_read_only_launcher(self):
        codex = tomllib.loads((EXAMPLES / "codex.toml").read_text())["mcp_servers"]["enormous_brain"]
        claude = json.loads((EXAMPLES / "claude.json").read_text())["mcpServers"]["enormous_brain"]
        for client in (codex, claude):
            self.assertEqual(client["args"], ["-I", "/absolute/path/to/cognitive-agent/examples/mcp/serve.py"])
            self.assertIsNone(TOKEN.search(str(client)))
        self.assertEqual(set(codex["env_vars"]), {"EB_API_KEY", "EB_BASE_URL", "EB_ENTITY_ID"})
        self.assertEqual(claude["env"]["EB_API_KEY"], "${EB_API_KEY}")

    def test_console_templates_match_the_isolated_launchers(self):
        source = (EXAMPLES.parents[1] / "cognitive_agent/lab_web/entities.mjs").read_text()
        for filename in ("codex.toml", "claude.json"):
            self.assertIn(json.dumps((EXAMPLES / filename).read_text().strip()), source)

    def test_generated_examples_are_the_checked_in_sources(self):
        for language, filename in SNIPPETS.items():
            code = _invoke(None, "generate_integration", {"language": language})["code"]
            self.assertEqual(code, (EXAMPLES / filename).read_text())
            self.assertIsNone(TOKEN.search(code))
            if language == "python":
                compile(code, filename, "exec")


class API(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.respond(None)

    def do_POST(self):
        self.respond(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))

    def respond(self, body):
        self.server.calls.append((self.path, body, self.headers.get("Authorization") == "Bearer " + KEY))
        if self.server.status != 200:
            data = {"error": "denied", "detail": KEY}
        elif body is None:
            data = self.server.profile
        else:
            data = {"entity_id": ENTITY, "request_id": body.get("request_id"), "reply": self.server.reply,
                    "delivery": "ordinary", "voice": "own", "revision": 3}
        raw = json.dumps(data).encode()
        self.send_response(self.server.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


@unittest.skipUnless(HAS_MCP, "Install examples/mcp/requirements.txt to run MCP transport tests")
class StdioTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.api = ThreadingHTTPServer(("127.0.0.1", 0), API)
        self.api.status, self.api.profile, self.api.calls, self.api.reply = 200, dict(PROFILE), [], "Hello"
        thread = threading.Thread(target=self.api.serve_forever, args=(.01,), daemon=True)
        thread.start()
        self.addCleanup(self.api.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(self.api.shutdown)

    @asynccontextmanager
    async def bridge(self, *flags, origin=None):
        env = {"EB_ENTITY_ID": ENTITY, "EB_API_KEY": KEY,
               "EB_BASE_URL": origin or f"http://127.0.0.1:{self.api.server_port}"}
        target = StdioServerParameters(command=sys.executable,
                                       args=["-IB", str(EXAMPLES / "serve.py"), *flags], env=env)
        with tempfile.TemporaryFile(mode="w+t") as errors:
            async with stdio_client(target, errlog=errors) as streams:
                async with ClientSession(*streams, read_timeout_seconds=timedelta(seconds=10)) as client:
                    init = await client.initialize()
                    self.assertEqual(init.serverInfo.name, "enormous-brain")
                    self.assertIsNotNone(init.capabilities.tools)
                    self.assertIsNotNone(init.capabilities.resources)
                    yield client
            errors.seek(0)
            self.assertIsNone(TOKEN.search(errors.read()))

    async def call(self, client, name, args=None, *, fails=False):
        result = await client.call_tool(name, args)
        self.assertEqual(result.isError, fails, result.content)
        self.assertIsNone(TOKEN.search(result.model_dump_json()))
        if fails:
            self.assertIsNone(result.structuredContent)
        else:
            self.assertEqual(result.structuredContent, json.loads(result.content[0].text))
        return result.structuredContent

    async def test_discover_integrate_and_inspect_just_one_entity(self):
        async with self.bridge() as client:
            await client.send_ping()
            tools = (await client.list_tools()).tools
            self.assertEqual({tool.name for tool in tools}, {
                "test_connection", "get_capabilities", "list_entities", "inspect_session", "generate_integration"})
            self.assertTrue(all(tool.annotations.readOnlyHint for tool in tools))
            resources = (await client.list_resources()).resources
            self.assertEqual([str(r.uri) for r in resources], [GUIDE_URI])
            self.assertEqual((await client.list_resource_templates()).resourceTemplates, [])
            guide = (await client.read_resource(resources[0].uri)).contents[0]
            self.assertEqual(guide.text, (EXAMPLES / "guide.md").read_text())
            with self.assertRaises(McpError) as error:
                await client.read_resource("file:///other.md")
            self.assertEqual(error.exception.error.code, -32002)
            with self.assertRaises(McpError) as error:
                await client.call_tool("send_turn", {"message": "Hello", "request_id": "first"})
            self.assertEqual(error.exception.error.code, -32602)
            for language, filename in SNIPPETS.items():
                data = await self.call(client, "generate_integration", {"language": language})
                self.assertEqual(data["code"], (EXAMPLES / filename).read_text())
            await self.call(client, "generate_integration", {"language": "../other"}, fails=True)
            await self.call(client, "list_entities", {"entity_id": "b" * 32}, fails=True)
            await self.call(client, "test_connection", {"url": "https://example.invalid"}, fails=True)
            self.assertEqual(self.api.calls, [])
            self.api.profile.update({"memory": "private", "token": KEY})
            self.assertTrue((await self.call(client, "test_connection"))["connected"])
            self.assertEqual(await self.call(client, "list_entities"), {"entities": [{"id": ENTITY, "name": "Vega"}]})
            self.assertEqual(await self.call(client, "get_capabilities"), PROFILE)
            self.assertEqual(await self.call(client, "inspect_session"), {
                "configured": True, "turns_enabled": False, "successful_reads": 3, "successful_turn_calls": 0})
            self.assertEqual(self.api.calls, [(PATH, None, True)] * 3)

    async def test_turn_is_explicit_and_bounded(self):
        async with self.bridge("--allow-turns") as client:
            turn, = [tool for tool in (await client.list_tools()).tools if tool.name == "send_turn"]
            self.assertFalse(turn.annotations.readOnlyHint)
            self.assertTrue(turn.annotations.destructiveHint)
            body = {"message": "Hello Vega", "request_id": "event_1"}
            for args in ({"message": "Hi"}, {**body, "request_id": "bad/id"}, {**body, "extra": "field"},
                         {**body, "message": " "}, {**body, "message": 10}, {**body, "message": "x" * 1601},
                         {**body, "message": KEY}, {**body, "message": "leak " + SESSION}):
                await self.call(client, "send_turn", args, fails=True)
            self.assertEqual(self.api.calls, [])
            data = await self.call(client, "send_turn", body)
            self.assertEqual(data["reply"], "Hello")
            self.assertEqual(data["request_id"], "event_1")
            self.assertEqual(self.api.calls, [(PATH + "/turns", body, True)])
            self.assertEqual((await self.call(client, "inspect_session"))["successful_turn_calls"], 1)
            self.api.reply = SESSION
            await self.call(client, "send_turn", {**body, "request_id": "event_2"}, fails=True)
            self.api.status = 403
            await self.call(client, "send_turn", {**body, "request_id": "event_3"}, fails=True)
            self.assertEqual(len(self.api.calls), 3)

    async def test_untrusted_and_revoked_responses_and_rate_limit(self):
        async with self.bridge() as client:
            self.api.profile["id"] = "b" * 32
            await self.call(client, "get_capabilities", fails=True)
            self.api.profile = {**PROFILE, "name": KEY}
            await self.call(client, "list_entities", fails=True)
            self.api.profile = {**PROFILE, "capabilities": [{"memory": "private"}]}
            await self.call(client, "get_capabilities", fails=True)
            self.api.status = 401
            await self.call(client, "test_connection", fails=True)
            for _ in range(56):
                await self.call(client, "inspect_session")
            await self.call(client, "inspect_session", fails=True)
            self.assertEqual(len(self.api.calls), 4)

    async def test_unlisted_origin_disables_api_tools(self):
        async with self.bridge(origin="https://example.invalid") as client:
            self.assertFalse((await self.call(client, "inspect_session"))["configured"])
            await self.call(client, "test_connection", fails=True)
            await self.call(client, "generate_integration", {"language": "python"})
            self.assertEqual(self.api.calls, [])
