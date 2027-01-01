"""Supabase Auth and owner-scoped RPC transport for the protected Talk preview.

No project secrets. Auth access and refresh tokens stay in host-only, HttpOnly
cookies. The database only sees a signed-in user's bearer, never a service role.
"""
from http.client import HTTPException
from http.cookies import SimpleCookie, CookieError
import json
import os
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from .models import NoRedirect


class Fault(Exception):
    def __init__(self, status, code):
        super().__init__(code)
        self.status, self.code = status, code


def project_settings(source):
    url = source.get("LUMEN_SUPABASE_URL", "")
    key = source.get("LUMEN_SUPABASE_PUBLISHABLE_KEY", "")
    if (isinstance(url, str) and isinstance(key, str)
            and re.fullmatch(r"https://[a-z0-9]{20}\.supabase\.co", url)
            and re.fullmatch(r"sb_publishable_[A-Za-z0-9_-]{16,160}", key)):
        return url, key
    return None


def configuration():
    if os.environ.get("VERCEL_ENV") != "preview" or os.environ.get("VERCEL") != "1":
        return None
    # A standalone preview can pin its own public project settings without
    # changing the environment of other deployments on the same Vercel project.
    try:
        settings = json.loads(Path(__file__).with_name("lumen-project.json").read_text("utf-8"))
    except FileNotFoundError:
        return project_settings(os.environ)
    except (OSError, ValueError):
        return None
    return project_settings(settings) if isinstance(settings, dict) else None


def email_address(value):
    if (not isinstance(value, str) or len(value) > 254
            or not re.fullmatch(r"[^\s@\x00-\x1f]+@[^\s@\x00-\x1f]+\.[^\s@\x00-\x1f]+", value)):
        raise Fault(400, "email")
    return value.lower()


def _token(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9._~-]{8,3800}", value)


class Store:
    def __init__(self, handler, config):
        self.url, self.key = config
        self.handler = handler
        self.cookies = SimpleCookie()
        try:
            for header in handler.headers.get_all("Cookie", []):
                self.cookies.load(header)
        except CookieError:
            self.cookies.clear()
        self.access = self._get("access")
        self.refresh = self._get("refresh")

    def _get(self, key):
        cookie = self.cookies.get("__Host-lumen-" + key)
        if cookie and _token(cookie.value):
            return cookie.value
        return None

    def _set(self, key, value, seconds):
        self.handler.private_cookies.append(
            f"__Host-lumen-{key}={value}; Max-Age={seconds}; Path=/; Secure; HttpOnly; SameSite=Strict"
        )

    def clear(self):
        for key in ("access", "refresh"):
            self._set(key, "", 0)
        self.access = self.refresh = None

    def _call(self, path, payload=None, *, bearer=False):
        # Only fixed paths on the configured Supabase host are reachable.
        headers = {"apikey": self.key, "Content-Type": "application/json", "Accept": "application/json"}
        if bearer:
            if not self.access:
                raise Fault(401, "auth")
            headers["Authorization"] = "Bearer " + self.access
        body = None if payload is None else json.dumps(payload, allow_nan=False, ensure_ascii=False).encode()
        req = Request(self.url + path, body, headers)
        opener = build_opener(ProxyHandler({}), NoRedirect())
        try:
            with opener.open(req, timeout=8) as response:
                raw = response.read(256_001)
                if len(raw) > 256_000:
                    raise Fault(502, "store")
                result = json.loads(raw) if raw else {}
                if not isinstance(result, dict):
                    raise Fault(502, "store")
                return result
        except HTTPError as exc:
            exc.close()
            if exc.code == 429:
                raise Fault(429, "rate") from None
            if path == "/auth/v1/otp":
                raise Fault(400, "delivery") from None
            if path == "/auth/v1/verify":
                raise Fault(400, "code") from None
            if exc.code in (401, 403) or (exc.code == 400 and path.startswith("/auth/v1/token")):
                raise Fault(401, "auth") from None
            raise Fault(503, "store") from None
        except (OSError, HTTPException, ValueError):
            raise Fault(503, "store") from None

    def request(self, email):
        self._call("/auth/v1/otp", {"email": email_address(email), "create_user": True})

    def _install(self, tokens, *, expected_email=None):
        access, refresh = tokens.get("access_token"), tokens.get("refresh_token")
        expires = tokens.get("expires_in")
        if not _token(access) or not _token(refresh) or type(expires) is not int or expires <= 60:
            raise Fault(502, "auth")
        self.access, self.refresh = access, refresh
        # A link authenticates its recipient independently of the address
        # typed on this device. Bind them before issuing either cookie.
        if expected_email is not None:
            user = self.user()
            if user["email"].lower() != expected_email:
                self.access = self.refresh = None
                raise Fault(400, "code")
        self._set("access", access, min(expires - 45, 3600))
        self._set("refresh", refresh, 14 * 86400)
        if expected_email is not None:
            return user

    def verify(self, email, code, *, link=False):
        email = email_address(email)
        pattern = r"[A-Za-z0-9_-]{32,128}" if link else r"[0-9]{6,12}"
        if not isinstance(code, str) or not re.fullmatch(pattern, code):
            raise Fault(400, "code")
        fields = {"token_hash": code} if link else {"email": email, "token": code}
        tokens = self._call("/auth/v1/verify", {"type": "email", **fields})
        return self._install(tokens, expected_email=email)

    def user(self):
        try:
            if not self.access and self.refresh:
                self._install(self._call("/auth/v1/token?grant_type=refresh_token", {"refresh_token": self.refresh}))
            user = self._call("/auth/v1/user", bearer=True)
            if (not user.get("email_confirmed_at") or not user.get("email") or not user.get("id")
                    or user.get("role") != "authenticated" or user.get("is_anonymous") is not False):
                raise Fault(401, "auth")
            return {"email": user["email"], "account": user["id"]}
        except Fault as exc:
            if exc.status == 401:
                self.clear()
            raise

    def sign_out(self):
        try:
            if self.access or self.refresh:
                self.user()
                self._call("/auth/v1/logout?scope=local", {}, bearer=True)
        finally:
            self.clear()

    def rpc(self, op, device, revision=None, data=None):
        response = self._call("/rest/v1/rpc/lumen_session", {
            "p_op": op, "p_device": device, "p_revision": revision, "p_data": data
        }, bearer=True)
        status = response.get("status")
        if status in ("busy", "lost", "stale"):
            raise Fault(409, status)
        if status != "ok":
            raise Fault(503, "store")
        return response
