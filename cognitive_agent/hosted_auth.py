"""Invitation-only WebAuthn for the hosted console. No API-key authentication here."""
from hashlib import sha256
import json
import re
import secrets
from uuid import UUID, uuid4

from .playground import Problem

RP = "enormousbrain.com"
ORIGIN = "https://" + RP
HANDLE = re.compile(r"[a-z][a-z0-9_-]{2,31}")
ACTIONS = {
    "session": set(), "signout": set(), "invite": set(), "login_begin": set(),
    "register_begin": {"invite", "name"}, "login_finish": {"flow", "credential"},
    "register_finish": {"flow", "credential"},
}


def _digest(token):
    return sha256(token.encode("ascii")).hexdigest()


def _valid(token, prefix=""):
    return isinstance(token, str) and re.fullmatch(prefix + r"[a-zA-Z0-9_-]{43}", token)


def session_digest(raw):
    return _digest(raw) if _valid(raw, "ebc_") else ""


def _begin(body, rpc, register):
    from webauthn import generate_authentication_options, generate_registration_options, options_to_json
    from webauthn.helpers.structs import (AuthenticatorSelectionCriteria, ResidentKeyRequirement,
                                         UserVerificationRequirement)

    flow = secrets.token_urlsafe(32)
    args = {"flow": _digest(flow)}
    uv = UserVerificationRequirement.REQUIRED
    if register:
        name = body["name"]
        if not isinstance(name, str) or not HANDLE.fullmatch(name):
            raise Problem(400, "invalid_handle")
        if not _valid(body["invite"], "ebi_"):
            raise Problem(403, "invalid_invite")
        user = uuid4()
        args.update(invitation=_digest(body["invite"]), name=name, id=str(user))
        options = generate_registration_options(
            rp_id=RP, rp_name="Enormous Brain", user_name=name, user_id=user.bytes, timeout=120000,
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.REQUIRED, require_resident_key=True,
                user_verification=uv))
    else:
        options = generate_authentication_options(rp_id=RP, timeout=120000, user_verification=uv)
    public = json.loads(options_to_json(options))
    rpc("auth_begin", dict(args, challenge=public["challenge"]))
    return {"flow": flow, "options": public}, None


def _verify(credential, record, register):
    """Only values verified by the library or loaded from storage reach a commit."""
    from webauthn import verify_authentication_response, verify_registration_response
    from webauthn.helpers import base64url_to_bytes, bytes_to_base64url

    if register != ("invitation" in record):
        raise ValueError
    response = credential["response"]
    client = json.loads(base64url_to_bytes(response["clientDataJSON"]))
    if client.get("crossOrigin", False) is not False or "topOrigin" in client:
        raise ValueError
    expected = dict(credential=credential, expected_rp_id=RP, expected_origin=ORIGIN,
                    expected_challenge=base64url_to_bytes(record["challenge"]),
                    require_user_verification=True)
    if register:
        result = verify_registration_response(**expected)
        key = bytes_to_base64url(result.credential_public_key)
        if len(key) > 8192 or bytes_to_base64url(result.credential_id) != credential["id"]:
            raise ValueError
        return dict(invitation=record["invitation"], name=record["name"],
                    public_key=key, sign_count=result.sign_count)

    if response["userHandle"] != bytes_to_base64url(UUID(record["id"]).bytes):
        raise ValueError
    result = verify_authentication_response(
        **expected, credential_public_key=base64url_to_bytes(record["public_key"]),
        credential_current_sign_count=record["sign_count"])
    return dict(previous_count=record["sign_count"], sign_count=result.new_sign_count)


def _finish(body, rpc, register, previous):
    credential = body["credential"]
    key = credential.get("id") if isinstance(credential, dict) else None
    if (not _valid(body["flow"]) or not isinstance(key, str)
            or not re.fullmatch(r"[a-zA-Z0-9_-]{1,1400}", key)):
        raise Problem(401, "sign_in_failed")
    record = rpc("auth_take", {"flow": _digest(body["flow"]), "credential": key})
    try:
        verified = _verify(credential, record, register)
    except Exception:
        # Library and parser errors may include private credential data.
        raise Problem(401, "sign_in_failed") from None
    session = "ebc_" + secrets.token_urlsafe(32)
    args = dict(verified, id=record["id"], credential=key, session=session_digest(session),
                previous=previous)
    result = rpc("auth_register" if register else "auth_login", args)
    return {"user": result["user"]}, session


def handle(body, rpc, session):
    """Return (public JSON, new cookie value). None preserves the cookie, '' clears it."""
    action = body.get("action") if isinstance(body, dict) else None
    if not isinstance(action, str) or action not in ACTIONS or set(body) != ACTIONS[action] | {"action"}:
        raise Problem(400, "invalid_action")
    who = session_digest(session)
    if action == "session":
        user = rpc("auth_session", {"who": who})["user"] if who else None
        return {"user": user}, None
    if action == "signout":
        if who:
            rpc("auth_signout", {"who": who})
        return {"user": None}, ""
    if action == "invite":
        if not who:
            raise Problem(401, "sign_in_failed")
        token = "ebi_" + secrets.token_urlsafe(32)
        rpc("auth_invite", {"who": who, "invitation": _digest(token)})
        return {"invite": token}, None
    register = action.startswith("register_")
    return (_begin(body, rpc, register) if action.endswith("_begin")
            else _finish(body, rpc, register, who))
