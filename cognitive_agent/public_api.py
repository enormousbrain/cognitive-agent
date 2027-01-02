"""Serve only the scoped entity API on loopback, without the lab or console."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sqlite3

from . import access, developers, sdk, talk
from .models import ModelError, exact, load_faculties
from .playground import Problem

ROUTE = re.compile(r"/v1/entities/(" + sdk.ENTITY.pattern + r")(/turns|/sessions)?")
JSON_TYPE = re.compile(r'application/json(?:[ \t]*;[ \t]*charset=(?:utf-8|"utf-8"))?', re.I | re.ASCII)
ACTIONS = {("GET", None): "describe", ("POST", "/turns"): "turn", ("POST", "/sessions"): "session"}
MAX_BODY = 24 * 1024  # Also fits 1,600 characters escaped as JSON surrogate pairs.
ERRORS = {400: "invalid_request", 401: "unauthorized", 403: "forbidden", 404: "not_found",
          409: "conflict", 429: "limited", 500: "internal_error", 502: "provider_unavailable",
          503: "unavailable"}


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _payload(handler, action):
    headers = handler.headers
    lengths = headers.get_all("Content-Length", [])
    if "Transfer-Encoding" in headers or "Content-Encoding" in headers or "Expect" in headers:
        raise ValueError
    if action == "describe":
        if lengths not in ([], ["0"]):
            raise ValueError
        return {}
    types = headers.get_all("Content-Type", [])
    if (len(types) != 1 or not JSON_TYPE.fullmatch(types[0])
            or len(lengths) != 1 or not re.fullmatch(r"[1-9][0-9]{0,4}", lengths[0])):
        raise ValueError
    size = int(lengths[0])
    if size > MAX_BODY:
        raise ValueError
    handler.connection.settimeout(10)
    raw = handler.rfile.read(size)
    if len(raw) != size:
        raise ValueError
    body = json.loads(raw.decode("utf-8"), object_pairs_hook=_object)
    exact(body, {"message", "request_id"} if action == "turn" else set())
    if action == "turn":
        talk.words(body["message"])
        if not sdk.REQUEST.fullmatch(body["request_id"]) or any(sdk.TOKEN.search(v) for v in body.values()):
            raise ValueError
    return body


def _request(handler):
    headers = handler.headers
    port = handler.server.server_port
    if (headers.get_all("Host") not in ([f"127.0.0.1:{port}"], [f"localhost:{port}"])
            or "Origin" in headers or "Sec-Fetch-Site" in headers):
        raise Problem(403, "forbidden")
    # BaseHTTPRequestHandler folds a leading double slash. Require a literal path.
    route = ROUTE.fullmatch(handler.path)
    if not route or handler.requestline.split()[1] != handler.path:
        raise Problem(404, "not_found")
    entity_id, suffix = route.groups()
    action = ACTIONS.get((handler.command, suffix))
    if action is None:
        raise Problem(404, "not_found")
    credentials = headers.get_all("Authorization", [])
    if len(credentials) != 1:
        raise Problem(401, "unauthorized")
    scheme, _, token = credentials[0].partition(" ")
    if scheme.lower() != "bearer" or not sdk.TOKEN.fullmatch(token):
        raise Problem(401, "unauthorized")
    body = _payload(handler, action)
    data = access.request(handler.developer_path, handler.faculties, entity_id, token, action, body)
    if action == "session":
        # Only a newly issued short-lived credential may cross this boundary.
        if (not sdk.TOKEN.fullmatch(data["token"]) or not data["token"].startswith("ebs_")
                or data["token"] == token or type(data["expires_at"]) is not int):
            raise Problem(500, "internal_error")
        return {"token": data["token"], "expires_at": data["expires_at"]}
    fields = (("id", "name", "model", "voice", "input", "capabilities", "revision")
              if action == "describe" else ("entity_id", "request_id", "reply", "delivery", "voice", "revision"))
    public = {k: data[k] for k in fields}
    if sdk.TOKEN.search(json.dumps(public, allow_nan=False)):
        raise Problem(502, "provider_unavailable")
    return public


def handle(handler):
    """Shared by the local lab and the API-only host. Never echo raw diagnostics."""
    handler.close_connection = True
    try:
        value = _request(handler)
    except Problem as problem:
        status = problem.status if problem.status in ERRORS else 500
    except (ValueError, KeyError, TypeError, OverflowError, RecursionError, TimeoutError):
        status = 400
    except ModelError:
        status = 502
    except (OSError, sqlite3.Error):
        status = 503
    except Exception:
        # A provider exception can include credentials. Avoid the server traceback.
        status = 500
    else:
        return handler.send_json(200, value)
    return handler.send_json(status, {"error": ERRORS[status]})


class Handler(BaseHTTPRequestHandler):
    timeout = 10
    developer_path = developers.DEFAULT
    faculties = load_faculties()
    do_GET = do_POST = handle

    def log_message(self, *args):
        # The default logger records the raw request target, including queries.
        pass

    def send_error(self, code, message=None, explain=None):
        self.close_connection = True
        self.send_json(code, {"error": "invalid_request"})

    def send_json(self, status, value):
        raw = json.dumps(value, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        if status == 401:
            self.send_header("WWW-Authenticate", "Bearer")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--developer-db", type=Path, default=developers.DEFAULT)
    parser.add_argument("--model-config", help="Use the same trusted JSON model file as the lab")
    args = parser.parse_args()

    class Configured(Handler):
        developer_path = args.developer_db

    try:
        Configured.faculties = load_faculties(args.model_config)
    except (OSError, ValueError, TypeError):
        parser.error("Check the local model configuration")
    with ThreadingHTTPServer(("127.0.0.1", args.port), Configured) as server:
        print(f"Entity API listening on http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
