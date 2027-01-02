"""HTTP and deployment boundaries of the production-only package."""
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from deploy import hosted
from scripts import build_entities


class Hosted(unittest.TestCase):
    def setUp(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), hosted.handler)
        self.port = server.server_port
        worker = threading.Thread(target=server.serve_forever, args=(.01,), daemon=True)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)

    def request(self, path="/entities/console", body=None, status=200, **headers):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=4)
        try:
            raw = json.dumps(body).encode() if isinstance(body, dict) else body
            conn.request("GET" if raw is None else "POST", path, raw,
                         {"Content-Type": "application/json", **headers})
            response = conn.getresponse()
            data = response.read()
            self.assertEqual(response.status, status, data[:80])
            self.assertIn("no-store", response.getheader("Cache-Control"))
            return json.loads(data) if data else None, response.getheader("Set-Cookie")
        finally:
            conn.close()

    def test_production_build_only_serves_the_public_app(self):
        with TemporaryDirectory() as folder:
            dest = Path(folder)
            build_entities.build(dest)
            self.assertEqual([p.name for p in (dest/"api").iterdir()], ["hosted.py"])
            self.assertFalse(any(p.suffix in (".sql", ".sqlite3") or p.name in
                             ("lab.py", "private_api.py", "lumen-project.json", ".env", "developers.py")
                             for p in dest.rglob("*")))
            config = json.loads((dest/"vercel.json").read_text())
            self.assertTrue(all(row["source"].startswith("/entities") for row in config["rewrites"]))
            self.assertIn("stripe==17.2.0", (dest / "requirements.txt").read_text())
            self.assertIn("/entities/stripe/webhook", [row["source"] for row in config["rewrites"]])
            self.assertIn("frame-ancestors 'none'", str(config))
            subprocess.run([sys.executable, "-BE", "-c", "from api.hosted import handler"],
                           cwd=folder, check=True)

    def test_exact_browser_origin_and_no_private_routes(self):
        for path in ("/api/console", "/api/lumen", "/private", "/entities/status"):
            self.request(path, {"action":"list"}, 404)
        for headers in ({}, {"Origin":"null"}, {"Origin":"https://app.invalid"},
                        {"Origin":hosted.ORIGIN, "Authorization":"Bearer bad"},
                        {"Origin":hosted.ORIGIN,"Sec-Fetch-Site":"cross-site"}):
            self.request(body={"action":"session"}, status=403, **headers)
        self.request(body=b'{"action":"login_begin","action":"session"}', status=400, Origin=hosted.ORIGIN)
        self.assertEqual(self.request(body={"action":"session"}, Origin=hosted.ORIGIN), ({"user": None}, None))

    def test_cookie_is_http_only_and_does_not_reach_proxied_apps(self):
        with patch.object(hosted.hosted_auth, "handle", return_value=({"user":{}}, "cookie_marker")):
            data, cookie = self.request(body={"action":"login_finish"}, Origin=hosted.ORIGIN)
            self.assertNotIn("cookie_marker", str(data))
            for part in ("HttpOnly","Secure","Path=/entities/console;", "SameSite=Strict", "Max-Age=43200"):
                self.assertIn(part, cookie)
        _, cookie = self.request(body={"action":"signout"}, Origin=hosted.ORIGIN)
        self.assertIn("Max-Age=0", cookie)

    def test_no_database_or_error_details_returned(self):
        with patch.object(hosted,"rpc",side_effect=RuntimeError("internal")):
            data, _ = self.request("/entities/status", status=503)
            self.assertEqual(data, {"error":"unavailable"})

    def test_v1_requires_a_server_bearer_not_the_console_cookie(self):
        url = "/entities/v1/" + "b"*32
        token = "ebk_" + "t"*43
        auth = {"Authorization":"Bearer "+token}
        self.request(url, status=401, Cookie=hosted.COOKIE+"=not-a-token")
        self.request(url, status=403, Origin=hosted.ORIGIN, **auth)
        self.request(url+"/turns", {"message":"secret","request_id":"1","role":"admin"},400,**auth)
        self.request(url+"/sessions", {"scope":"talk"},400,**auth)
        profile = dict(id="b"*32,name="Demo",model="mock",voice="Text",input="text",revision=1,
                       capabilities=["read","session"],memory={"a":"synthetic"})
        with patch.object(hosted,"rpc",return_value=profile) as call:
            result,cookie = self.request(url, **auth)
            self.assertEqual(result["name"], "Demo")
            self.assertNotIn("memory", result)
            self.assertIsNone(cookie)
            self.assertNotIn(token,str(call.call_args))
        with patch.object(hosted,"rpc",return_value={"expires_at":300}) as call:
            result,_ = self.request(url+"/sessions", {"subject":"person_example"},**auth)
            self.assertTrue(result["token"].startswith("ebs_"))
            self.assertNotIn("person_example",str(call.call_args))
            self.assertNotIn(result["token"],str(call.call_args))

    def test_anonymous_console_cannot_create_or_rotate_a_key(self):
        for action in ("issue","rotate"):
            body = dict(action=action,account="unknown",id="b"*32,revision=1)
            body.update(dict(label="demo",scope="read") if action=="issue" else dict(key_id="a"*32))
            self.request(body=body,status=401,Origin=hosted.ORIGIN)

    def test_remote_mcp_requires_bearer_on_every_call_and_rejects_writes(self):
        path = "/entities/mcp"
        body = {"jsonrpc":"2.0","id":1,"method":"tools/list"}
        auth = {"Authorization":"Bearer ebk_"+"k"*43}
        profile = dict(id="a"*32,name="Demo",model="mock",voice="Text",input="text",
                       revision=1,capabilities=["read"])
        self.request(path,status=405)
        self.request(path,body,401)
        self.request(path,body,403,Origin=hosted.ORIGIN,**auth)
        self.request(path,body,400,**{"MCP-Protocol-Version":"bad"},**auth)
        with patch.object(hosted,"rpc",return_value=profile) as db:
            data,_ = self.request(path,body,**auth)
            self.assertEqual(len(data["result"]["tools"]),4)
            note = {"jsonrpc":"2.0","method":"notifications/initialized"}
            self.assertEqual(self.request(path,note,202,**auth), (None,None))
            data,_ = self.request(path,dict(body,method="tools/call",params={"name":"send_turn"}),**auth)
            self.assertIn("error",data)
            self.assertEqual(db.call_count,3)
            self.assertTrue(all(c.args[0]=="key_describe" for c in db.call_args_list))

    def test_billing_only_for_current_session_and_disabled_by_default(self):
        headers = {"Origin": hosted.ORIGIN, "Cookie": hosted.COOKIE + "=ebc_" + "s" * 43}
        status = {"action": "billing", "account": "one"}
        self.request(body=status, status=401, Origin=hosted.ORIGIN)
        self.request(body=status, status=403, Cookie=headers["Cookie"])
        with patch.object(hosted, "rpc", return_value={"user": {"id": "another"}}) as db:
            for action in ("billing", "checkout", "portal"):
                self.request(body=dict(status, action=action), status=401, **headers)
            self.assertEqual([call.args[0] for call in db.call_args_list], ["auth_session"] * 3)
        def fake(op, args):
            self.assertEqual(set(args), {"who"})
            self.assertNotIn("ebc_", args["who"])
            if op == "auth_session":
                return {"user": {"id": "one"}}
            self.assertEqual(op, "billing_status")
            return {"enabled": False, "plan": "beta", "review": False, "customer": "private"}
        with patch.object(hosted, "rpc", side_effect=fake), patch.dict(hosted.os.environ, {}, clear=True):
            result, cookie = self.request(body=status, **headers)
            self.assertEqual(result, dict(enabled=False, plan="beta", review=False, portal=False, checkout=False))
            self.assertIsNone(cookie)
            self.request(body=dict(status, action="checkout"), status=503, **headers)
            self.request(body=dict(status, action="portal", customer="other"), status=400, **headers)

    def test_webhook_requires_only_raw_signed_payload_and_is_inert_without_config(self):
        path = "/entities/stripe/webhook"
        raw = b'{ "a" : 1 }\n'
        self.request(path, status=405)
        with patch.dict(hosted.os.environ, {}, clear=True), patch.object(hosted, "rpc") as db:
            self.request(path, raw, 503)
            db.assert_not_called()
        with patch.object(hosted.hosted_billing, "webhook", return_value={"received": True}) as webhook:
            self.request(path, raw, **{"Stripe-Signature": "synthetic"})
            webhook.assert_called_once_with(raw, "synthetic", hosted.rpc)
            self.request(path, b" " * 262145, 400)
            self.request(path, raw, 400, **{"Content-Type": "text/plain"})
            self.request(path, raw, 400, **{"Stripe-Signature": "first", "stripe-signature": "second"})
            self.assertEqual(webhook.call_count, 1)
