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
