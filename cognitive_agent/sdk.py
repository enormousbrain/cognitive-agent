"""Small synchronous v1 client. No provider SDK, cookies, redirects or proxy discovery."""
import http.client
import json
import math
import os
import re
from urllib.parse import urlsplit
from uuid import uuid4

LOCAL = "http://127.0.0.1:8765"
HOSTED = "https://enormousbrain.com"
REQUEST = re.compile(r"[\w-]{1,64}", re.ASCII)
TOKEN = re.compile(r"eb[ks]_[a-zA-Z0-9_-]{43}")
ENTITY = re.compile(r"[a-f0-9]{32}")
_DEFAULT_RELATIONSHIP = object()


class EntityError(Exception):
    def __init__(self, code, status):
        self.code, self.status = code, status
        super().__init__(f"Entity request failed ({status}, {code})")


def origin(url):
    if not isinstance(url, str) or not re.fullmatch(r"https?://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?/?", url):
        raise ValueError("Expected a bare HTTPS origin or loopback HTTP")
    parts = urlsplit(url)
    if parts.port == 0 or (parts.scheme == "http" and parts.hostname not in ("127.0.0.1", "localhost")):
        raise ValueError("Use HTTPS outside loopback")
    return parts


class EntityClient:
    def __init__(self, base_url, entity_id, token, *, timeout=25):
        self._origin = origin(base_url)
        self._hosted = base_url.rstrip("/") == HOSTED
        if not isinstance(entity_id, str) or not ENTITY.fullmatch(entity_id):
            raise ValueError("Invalid EB_ENTITY_ID")
        if not isinstance(token, str) or not TOKEN.fullmatch(token):
            raise ValueError("Invalid EB_API_KEY")
        if type(timeout) not in (float, int) or not 1 <= timeout <= 60 or not math.isfinite(timeout):
            raise ValueError("Invalid timeout")
        self.entity_id, self._token, self.timeout = entity_id, token, timeout

    @classmethod
    def from_env(cls):
        return cls(os.getenv("EB_BASE_URL", LOCAL), os.getenv("EB_ENTITY_ID"), os.getenv("EB_API_KEY"))

    def _request(self, suffix="", payload=None):
        cls = http.client.HTTPSConnection if self._origin.scheme == "https" else http.client.HTTPConnection
        conn = cls(self._origin.hostname, self._origin.port, timeout=self.timeout)
        try:
            headers = {"Authorization": "Bearer " + self._token}
            body = None
            if payload is not None:
                body = json.dumps(payload).encode()
                headers["Content-Type"] = "application/json"
            prefix = "/entities/v1" if self._hosted else "/v1/entities"
            conn.request("GET" if body is None else "POST", f"{prefix}/{self.entity_id}{suffix}",
                         body=body, headers=headers)
            response = conn.getresponse()
            if response.status != 200:
                codes = {400: "invalid_request", 401: "unauthorized", 403: "forbidden",
                         404: "not_found", 409: "conflict", 429: "limited", 502: "provider_unavailable"}
                raise EntityError(codes.get(response.status, "request_failed"), response.status)
            data = response.read(32769)
            if len(data) > 32768:
                raise ValueError
            result = json.loads(data)
            if not isinstance(result, dict):
                raise ValueError
            return result
        except (OSError, http.client.HTTPException):
            raise EntityError("connection_error", 0) from None
        except (ValueError, RecursionError):
            raise EntityError("invalid_response", 502) from None
        finally:
            conn.close()

    def describe(self):
        return self._request()

    def session(self, *, subject=_DEFAULT_RELATIONSHIP):
        """Use a stable, server-selected subject for each hosted app user."""
        if subject is _DEFAULT_RELATIONSHIP:
            return self._request("/sessions", {})
        # Never fall back to the shared default when an identity lookup failed.
        if (not self._hosted or not isinstance(subject, str) or not REQUEST.fullmatch(subject)
                or TOKEN.search(subject)):
            raise ValueError("Expected an opaque hosted subject")
        return self._request("/sessions", {"subject": subject})

    def turn(self, message, *, request_id=None):
        key = uuid4().hex if request_id is None else request_id
        if (not isinstance(message, str) or not message.strip() or len(message) > 1600
                or not isinstance(key, str) or not REQUEST.fullmatch(key)):
            raise ValueError("Invalid turn")
        return self._request("/turns", {"message": message, "request_id": key})
