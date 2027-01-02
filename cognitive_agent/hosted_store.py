"""Small server-only PostgREST client. No fallback to a private Studio project."""
from http.client import HTTPException
import json
import os
import re
from urllib.request import build_opener, ProxyHandler, Request

from .models import NoRedirect
from .playground import Problem


def rpc(op, args):
    project = os.getenv("EB_PROJECT_URL", "")
    public = os.getenv("EB_PUBLISHABLE", "")
    bridge = os.getenv("EB_BRIDGE", "")
    if (not re.fullmatch(r"https://[a-z0-9]{20}\.supabase\.co", project)
            or not public.startswith("sb_publishable_") or not re.fullmatch(r"[\w-]{64}", bridge, re.ASCII)):
        raise Problem(503, "unconfigured")
    req = Request(project + "/rest/v1/rpc/entities_gateway",
                  json.dumps({"op": op, "args": args}, allow_nan=False).encode(),
                  {"Content-Type": "application/json", "apikey": public, "X-EB-Service": bridge})
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(req, timeout=8) as response:
            data = json.loads(response.read(1_000_000))
        if not isinstance(data, dict):
            raise ValueError
        if "error" in data:
            if (data.get("status") not in (400, 401, 403, 404, 409, 429, 502, 503)
                    or not re.fullmatch("[a-z_]{1,64}", data["error"])):
                raise ValueError
            raise Problem(data["status"], data["error"])
        return data
    except (HTTPException, OSError, TypeError, ValueError, RecursionError):
        raise Problem(503, "storage_unavailable") from None
