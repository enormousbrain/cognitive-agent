"""Single-function entrypoint for a deployment-protected Vercel preview."""
from http.server import BaseHTTPRequestHandler
import json
import os
import re

from cognitive_agent import private_api, playground, rehearsal, stays, studio, talk
from cognitive_agent.models import ChatCompletionsFaculty


GATEWAY_URL = "https://ai-gateway.vercel.sh/v1/chat/completions"
# A saved entity can select a label. Only the host defines its route.
GATEWAY_MODELS = (
    ChatCompletionsFaculty("gemini", GATEWAY_URL, "google/gemini-3.5-flash-lite"),
    ChatCompletionsFaculty("openai", GATEWAY_URL, "openai/gpt-4.1-mini"),
)
MAX_BODY = 256_000


class handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Keep request details out of application logs.

    def end_headers(self):
        for cookie in getattr(self, "private_cookies", ()):
            self.send_header("Set-Cookie", cookie)
        super().end_headers()

    def send_json(self, status, value):
        body = json.dumps(value, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def single(self, name):
        values = self.headers.get_all(name, [])
        return values[0] if len(values) == 1 else ""

    def gateway(self):
        # The platform injects this header at its edge. Never trust it when
        # running this handler standalone, and never mutate process credentials.
        token = None
        if os.environ.get("VERCEL_ENV") == "preview":
            if os.environ.get("VERCEL") == "1":
                token = self.single("x-vercel-oidc-token")
            token = token or os.environ.get("VERCEL_OIDC_TOKEN")
        return ({model.label: model for model in GATEWAY_MODELS}, token) if token else ({}, None)

    def do_GET(self):
        if self.path != "/api/lumen":
            return self.send_json(404, {"error": "Not found"})
        faculties, _ = self.gateway()
        metadata = talk.metadata(faculties, organism=True, physical=True, hosted=True)
        self.send_json(200, {**metadata, "privateEnabled": private_api.configuration() is not None})

    def do_POST(self):
        if self.path != "/api/lumen":
            return self.send_json(404, {"error": "Not found"})
        host = self.single("Host")
        if (not re.fullmatch(r"[a-zA-Z0-9.-]+(?::[0-9]{1,5})?", host)
                or self.single("Origin") != "https://" + host):
            return self.send_json(403, {"error": "Same HTTPS origin required"})
        length = self.single("Content-Length")
        if ("Transfer-Encoding" in self.headers or not re.fullmatch(r"[0-9]{1,6}", length)
                or not 0 < int(length) <= MAX_BODY
                or self.single("Content-Type").split(";", 1)[0].strip().lower() != "application/json"):
            return self.send_json(400, {"error": "Expected a bounded JSON request"})
        try:
            body = self.rfile.read(int(length))
            if len(body) != int(length):
                raise ValueError
            data = json.loads(body.decode("utf-8"))
            if isinstance(data, dict) and data.get("op") == "studio":
                return self.send_json(200, studio.evaluate(data))
            if isinstance(data, dict) and data.get("op") == "rehearsal":
                return self.send_json(200, rehearsal.evaluate(data))
            if isinstance(data, dict) and data.get("op") == "stays":
                return self.send_json(200, stays.evaluate(data))
            faculties, token = self.gateway()
            if isinstance(data, dict) and data.get("op") == "sandbox":
                try:
                    return self.send_json(200, playground.sandbox(data, faculties, token))
                except playground.Problem as problem:
                    return self.send_json(problem.status, {"error": problem.code})
            if isinstance(data, dict) and data.get("op") == "private":
                self.private_cookies = []
                private_api.respond(self, data, faculties, token)
            else:
                talk.respond(self, data, faculties, token=token)
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
            self.send_json(400, {"error": "Invalid conversation request"})
