"""Offline integration run: python -B tests/hosted_scenario.py

Install pgserver==0.1.4 and webauthn==2.8.0 as a non-root user. Each run
initializes and destroys its own private PostgreSQL cluster. No DSN, socket,
HTTP listener, production credentials or external model is used.
"""
import argparse
from hashlib import sha256
from importlib.util import find_spec
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cognitive_agent import hosted_auth as auth
from cognitive_agent.playground import Problem
from test_hosted_auth import Authenticator

PROOF = "x" * 64


def literal(value):
    return "'" + value.replace("'", "''") + "'"


class Database:
    """Run one PostgreSQL single-user transaction per invocation."""

    def __init__(self, temporary):
        home = Path(find_spec("pgserver").origin).parent / "pginstall"
        self.bin = home / "bin"
        self.path = Path(temporary) / "cluster"
        subprocess.run([self.bin / "initdb", "--auth-local=peer", "--auth-host=reject",
                        "-D", self.path, "-L", home / "share/postgresql", "--no-sync",
                        "--no-locale", "-E", "UTF8"], check=True, capture_output=True)
        # pgserver omits pgcrypto. Only generating synthetic invite bytes
        # needs this substitute, never an application signature or digest.
        self.run("""
            create role anon;
            create role authenticated;
            create role service_role;
            create schema extensions;
            create function extensions.gen_random_bytes(n int) returns bytea language sql as $$
                select substring(uuid_send(gen_random_uuid()) || uuid_send(gen_random_uuid()) for n)
            $$;
        """)
        self.install("21_base.sql", "21_accounts.sql", "21_dispatch.sql")
        self.run("insert into eb.server_secret(digest) values (" +
                 literal(sha256(PROOF.encode()).hexdigest()) + ");")

    def run(self, sql):
        # The -j option terminates a command at a semicolon and an empty line.
        command = "\n".join(line for line in sql.splitlines() if line.strip()) + "\n\n"
        proc = subprocess.run([self.bin / "postgres", "--single", "-j", "-D", self.path, "postgres"],
                              input=command, text=True, capture_output=True, timeout=20)
        error = re.search(r"(?:ERROR|FATAL|PANIC): [^\n]*", proc.stderr)
        if error or proc.returncode:
            raise AssertionError(error.group(0) if error else "PostgreSQL failed")
        return proc.stdout

    def install(self, *names):
        for name in names:
            self.run((ROOT / "deploy" / name).read_text())

    def value(self, expression, setup=""):
        record = self.run(f"""{setup}
            select encode(convert_to(to_jsonb(({expression}))::text, 'UTF8'), 'hex') as result;
        """)
        line = re.search(r'result = "([a-f0-9]+)"', record)
        if not line:
            raise AssertionError("Missing query result")
        return json.loads(bytes.fromhex(line[1]))

    def __call__(self, op, args, proof=PROOF):
        headers = literal(json.dumps({"x-eb-service": proof}))
        encoded = literal(json.dumps(args, allow_nan=False))
        result = self.value(f"public.entities_gateway({literal(op)}, {encoded}::jsonb)",
                            f"set role anon; set request.headers = {headers};")
        if "error" in result:
            raise Problem(result["status"], result["error"])
        return result


def denied(status, fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except Problem as error:
        assert error.status == status, (status, error.status, error.code)
        return
    raise AssertionError(f"Expected HTTP {status} from {fn}")


def enroll(db, name, invitation):
    authenticator = Authenticator()
    authenticator.identifier = ("synthetic-" + name).encode()
    request = dict(action="register_begin", name=name, invite=invitation)
    challenge, _ = auth.handle(request, db, "")
    response = authenticator.finish(challenge)
    joined, cookie = auth.handle(response, db, "")
    denied(401, auth.handle, response, db, "")
    denied(403, auth.handle, request, db, "")
    assert joined["user"]["name"] == name
    assert auth.handle({"action": "session"}, db, cookie)[0] == joined
    assert auth.handle({"action": "signout"}, db, cookie) == ({"user": None}, "")
    assert auth.handle({"action": "session"}, db, cookie)[0] == {"user": None}
    challenge, _ = auth.handle({"action": "login_begin"}, db, "")
    signed_in, fresh = auth.handle(authenticator.finish(challenge), db, "")
    assert signed_in == joined and fresh != cookie
    return joined["user"], fresh


def accounts(db):
    denied(403, db, "health", {}, "y" * 64)
    assert db("health", {}) == {"ready": True}
    assert not db.value("has_function_privilege('anon', 'eb.invite_owner()', 'execute')")
    assert not db.value("has_table_privilege('authenticated', 'eb.account_sessions', 'select')")
    owner, first = enroll(db, "atlas", db.value("eb.invite_owner()"))
    assert owner["admin"]
    invitation, _ = auth.handle({"action": "invite"}, db, first)
    developer, second = enroll(db, "orion", invitation["invite"])
    assert not developer["admin"]
    denied(403, auth.handle, {"action": "invite"}, db, second)
    print("Passed gateway checks, developer enrollment, sign-in, sign-out and invitation isolation")
    return (auth.session_digest(first), owner["id"]), (auth.session_digest(second), developer["id"])


def profile(limit=100):
    return dict(version=1, name="Sol", curiosity=.85, energy=.7, model="mock", explore="mock",
                voice="Text", input="text", rate=1.35, fallback="stop", daily_limit=limit, history=False)


def console(db, actor, action, **details):
    from cognitive_agent import hosted_console
    return hosted_console.manage(dict(action=action, **details), db, *actor, {})


def relationships(db, first, second):
    db.install("22_runtime.sql")
    solar = console(db, first, "create", config=profile(1))
    target = {"id": solar["id"], "revision": solar["revision"]}
    denied(401, console, db, (first[0], second[1]), "list")
    assert console(db, second, "list")["entities"] == []
    for action in ("get", "clear", "delete"):
        denied(404, console, db, second, action, **({"id": solar["id"]} if action == "get" else target))

    # Idempotent replies do not consume a second allowance. Editing a profile
    # preserves memory, while clearing a journal invalidates stale writers.
    turn = dict(target, request_id="one", message="Call me Mira.")
    first_reply = console(db, first, "turn", **turn)
    replay = console(db, first, "turn", **turn)
    assert replay["receipt"] == first_reply["receipt"]
    assert len(replay["memory"]["entries"]) == 1
    denied(409, console, db, first, "turn", **dict(turn, message="Something else."))
    denied(429, console, db, first, "turn", **dict(turn, request_id="two"))
    saved = console(db, first, "save", **target, config=profile())
    assert saved["memory"] == replay["memory"]
    denied(409, console, db, first, "clear", **target)
    cleared = console(db, first, "clear", id=solar["id"], revision=saved["revision"])
    assert not cleared["memory"]["entries"]
    assert console(db, first, "usage")["used"] == 1
    assert console(db, second, "usage")["used"] == 0

    for _ in range(2):
        console(db, first, "create", config=profile())
    denied(429, console, db, first, "create", config=profile())
    assert console(db, first, "usage")["count"] == 3
    assert console(db, second, "create", config=profile())["id"] != solar["id"]
    print("Passed owner isolation, entity quota, retry, conflict, metering and clear")
    return {"id": solar["id"], "revision": cleared["revision"]}


def exercise(db, first, second, target):
    from cognitive_agent import hosted_console, hosted_keys
    db.install("23_keys.sql", "25_billing.sql")
    state = db("billing_status", {"who": first[0]})
    assert state["plan"] == "beta" and not state["enabled"]
    denied(503, db, "billing_checkout", {"who": first[0]})
    denied(503, db, "billing_apply", {"mode": "live"})
    assert not db.value("has_function_privilege('anon', 'eb.billing(text,jsonb)', 'execute')")
    assert not db.value("has_table_privilege('authenticated', 'eb.billing_accounts', 'select')")
    print("Passed default free plan, locked billing gateway and DB grants")
    eid = target["id"]

    def key(action, actor=first, **details):
        return hosted_keys.manage(dict(target, action=action, **details), db, *actor)

    def session(secret, subject):
        return hosted_keys.session(db, eid, secret, {"subject": subject})["token"]

    def turn(token, message, request_id):
        payload = {"message": message, "request_id": request_id}
        return hosted_console.api_turn(db, eid, token, payload, {})

    denied(404, key, "issue", actor=second, scope="talk", label="other")
    reader = key("issue", scope="read", label="reader")
    denied(403, turn, reader["token"], "Hello", "read_only")
    grant = key("issue", scope="talk", label="app")
    gid = grant["key_id"]
    root = grant["token"]
    assert hosted_keys.describe(db, None, root)["id"] == eid
    denied(404, key, "rotate", actor=second, key_id=gid)
    user_a = session(root, "person_one")
    user_b = session(root, "person_two")
    denied(403, session, user_b, "other")
    introduction = turn(user_a, "Call me Mira.", "first")
    assert turn(user_a, "Call me Mira.", "first") == introduction
    probe = "What is my name?"
    assert "Mira" not in turn(user_b, probe, "first")["reply"]
    assert "Mira" not in turn(root, probe, "first")["reply"]
    summary = console(db, first, "get", id=eid)
    assert not summary["memory"]["entries"]
    assert "Mira" not in str(summary) and root not in str(summary)
    assert console(db, first, "usage")["used"] == 4

    replacement = key("rotate", key_id=gid)["token"]
    for old in (root, user_a, user_b):
        denied(401, hosted_keys.describe, db, eid, old)
    again = session(replacement, "person_one")
    assert "Mira" in turn(again, probe, "next")["reply"]
    assert turn(again, "Call me Mira.", "first") == introduction

    # Interleave revocation between admission and commit. The draft is not
    # allowed to re-open the channel, but admitted usage remains charged.
    attempt = dict(id=eid, token=hosted_keys.token_digest(again),
                   request_id="inflight", fingerprint="synthetic")
    lease = db("turn_reserve", attempt)["lease"]
    key("revoke", key_id=gid)
    denied(401, db, "turn_commit", dict(attempt, lease=lease, receipt={}, memory={}))
    denied(401, hosted_keys.describe, db, eid, replacement)
    denied(401, hosted_keys.describe, db, eid, again)
    assert db.value("select count(*) from eb.journals") == 3
    denied(404, key, "forget", actor=second, key_id=gid)
    key("forget", key_id=gid)
    for table in ["journals", "attempts", "api_subjects"]:
        assert db.value(f"select count(*) from eb.{table}") == 0
    assert hosted_keys.describe(db, eid, reader["token"])["name"] == "Sol"
    print("Passed grant/role checks, subject isolation, replay, rotation, in-flight revoke and erasure")

    # Seed one unit below the account allowance to exercise admission without
    # simulating a full day. No usage is derived from user-controlled settings.
    writer = key("issue", scope="talk", label="bot")
    bot = session(writer["token"], "robot")
    db.run("update eb.meter set used=99 where bucket=" + literal(first[1]) + ";")
    turn(bot, "Hello", "final")
    denied(429, turn, bot, "Over limit", "over")
    assert console(db, first, "delete", **target)["deleted"]
    assert console(db, first, "usage")["used"] == 100
    assert console(db, second, "usage")["used"] == 0
    denied(401, hosted_keys.describe, db, eid, bot)
    for table in ["journals", "attempts", "api_subjects", "api_grants", "api_tokens"]:
        assert db.value(f"select count(*) from eb.{table}") == 0
    print("Passed shared daily budget, cascade deletion and accounting preservation")


def main():
    if not __debug__:
        raise SystemExit("Assertions must be enabled.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--accounts-only", action="store_true")
    parser.add_argument("--console-only", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="entities-tests-") as scratch:
        db = Database(scratch)
        first, second = accounts(db)
        if not args.accounts_only:
            target = relationships(db, first, second)
            if not args.console_only:
                exercise(db, first, second, target)


if __name__ == "__main__":
    main()
