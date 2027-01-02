"""Dedicated Entities function. No Lab, Studio, guest or filesystem controls."""
from http.server import BaseHTTPRequestHandler
import json
import os
import re
from urllib.parse import urlsplit

from cognitive_agent import hosted_auth, hosted_billing, hosted_console, hosted_keys, hosted_mcp
from cognitive_agent.models import ChatCompletionsFaculty
from cognitive_agent.hosted_store import rpc
from cognitive_agent.playground import Problem

ORIGIN = "https://enormousbrain.com"
COOKIE = "__Secure-eb-console"


def unique(pairs):
    obj = dict(pairs)
    if len(pairs) != len(obj):
        raise ValueError
    return obj


class handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def single(self, key):
        values = self.headers.get_all(key, [])
        if len(values) > 1:
            raise ValueError
        return values[0] if values else ""

    def raw(self, limit):
        length = self.single("Content-Length")
        if ("Transfer-Encoding" in self.headers or "Content-Encoding" in self.headers
                or not re.fullmatch("[0-9]{1,6}", length) or not 0 < int(length) <= limit
                or self.single("Content-Type").split(";")[0].strip().lower() != "application/json"):
            raise ValueError
        data = self.rfile.read(int(length))
        if len(data) != int(length):
            raise ValueError
        return data

    def payload(self, limit):
        data = json.loads(self.raw(limit).decode("utf-8"), object_pairs_hook=unique)
        if not isinstance(data, dict):
            raise ValueError
        return data

    def gateway(self):
        # Vercel injects the project-scoped OIDC credential at the edge.
        if os.getenv("VERCEL") != "1" or os.getenv("VERCEL_ENV") != "production":
            return {}, None
        token = self.single("x-vercel-oidc-token") or os.getenv("VERCEL_OIDC_TOKEN")
        if not token:
            return {}, None
        endpoint = "https://ai-gateway.vercel.sh/v1/chat/completions"
        return {label: ChatCompletionsFaculty(label, endpoint, name) for label, name in (
            ("gemini", "google/gemini-3.5-flash-lite"), ("openai", "openai/gpt-4.1-mini"))}, token

    def console(self):
        if (self.single("Origin") != ORIGIN or self.single("Sec-Fetch-Site") not in ("", "same-origin")
                or "Authorization" in self.headers):
            raise Problem(403, "same_origin_required")
        body = self.payload(32_768)
        cookies = [item.strip().split("=", 1)[1] for item in self.single("Cookie").split(";")
                   if item.strip().startswith(COOKIE + "=")]
        if len(cookies) > 1:
            raise ValueError
        session = cookies[0] if cookies else ""
        if body.get("action") in ("billing", "checkout", "portal"):
            account = body.pop("account")
            who = hosted_auth.session_digest(session)
            user = rpc("auth_session", {"who": who})["user"] if who else None
            if not user or user["id"] != account:
                raise Problem(401, "session_changed")
            return 200, hosted_billing.handle(body, rpc, session)
        if body.get("action") in hosted_keys.ACTIONS:
            account = body.pop("account")
            return 200, hosted_keys.manage(body, rpc, hosted_auth.session_digest(session), account)
        if body.get("action") in hosted_console.ACTIONS:
            account = body.pop("account")
            return 200, hosted_console.manage(body, rpc, hosted_auth.session_digest(session),
                                               account, *self.gateway())
        data, self.cookie = hosted_auth.handle(body, rpc, session)
        return 200, data

    def bearer(self):
        if "Origin" in self.headers or "Sec-Fetch-Site" in self.headers:
            raise Problem(403, "server_requests_only")
        scheme, _, token = self.single("Authorization").partition(" ")
        if scheme.lower() != "bearer":
            raise Problem(401, "unauthorized")
        hosted_keys.token_digest(token)
        return token

    def api(self, entity_id, suffix):
        bearer = self.bearer()
        if self.command == "GET" and suffix is None:
            return 200, hosted_keys.describe(rpc, entity_id, bearer)
        if self.command == "POST" and suffix == "/sessions":
            return 200, hosted_keys.session(rpc, entity_id, bearer, self.payload(1024))
        if self.command == "POST" and suffix == "/turns":
            return 200, hosted_console.api_turn(rpc, entity_id, bearer, self.payload(24576), *self.gateway())
        raise Problem(405, "method_not_allowed")

    def route(self):
        path = urlsplit(self.path).path
        if path == "/entities/stripe/webhook":
            if self.command != "POST":
                raise Problem(405, "method_not_allowed")
            signature = self.single("Stripe-Signature")
            return 200, hosted_billing.webhook(self.raw(262_144), signature, rpc)
        if path == "/entities/mcp":
            if self.command != "POST":
                raise Problem(405, "method_not_allowed")
            token = self.bearer()
            version = self.single("MCP-Protocol-Version")
            if version and version not in hosted_mcp.VERSIONS:
                raise ValueError
            payload = self.payload(24576)
            return hosted_mcp.handle(payload, hosted_keys.describe(rpc, None, token))
        match = re.fullmatch(r"/entities/v1/([0-9a-f]{32})(/turns|/sessions)?", path)
        if match:
            return self.api(*match.groups())
        if path == "/entities/status" and self.command == "GET":
            if not rpc("health", {}).get("ready"):
                raise Problem(503, "unavailable")
            return 200, {"ready": True}
        if path == "/entities/console" and self.command == "POST":
            return self.console()
        raise Problem(404, "not_found")

    def dispatch(self):
        self.cookie = None
        try:
            status, data = self.route()
        except Problem as exc:
            status, data = exc.status, {"error": exc.code}
        except (ValueError, TypeError, KeyError, RecursionError, OverflowError):
            status, data = 400, {"error": "invalid_request"}
        except Exception:
            status, data = 503, {"error": "unavailable"}
        raw = json.dumps(data, allow_nan=False).encode() if data is not None else b""
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store, private")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if status == 405 and urlsplit(self.path).path in ("/entities/mcp", "/entities/stripe/webhook"):
            self.send_header("Allow", "POST")
        if self.cookie is not None and status == 200:
            ttl = 43200 if self.cookie else 0
            self.send_header("Set-Cookie", f"{COOKIE}={self.cookie}; Path=/entities/console; "
                             f"Max-Age={ttl}; HttpOnly; SameSite=Strict; Secure")
        self.end_headers()
        self.wfile.write(raw)

    do_GET = do_POST = do_DELETE = dispatch
