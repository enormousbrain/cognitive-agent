"""No network, stored keys, real accounts, charges or changes to any hosted DB."""
import hashlib
import hmac
from importlib.util import find_spec
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from cognitive_agent import hosted_billing as billing
from cognitive_agent.playground import Problem

SESSION = "ebc_" + "s"*43


class Defaults(unittest.TestCase):
    def test_free_by_default_and_no_client_override(self):
        rpc = Mock(return_value={"enabled": False, "plan": "beta", "review": False})
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(billing.handle({"action": "billing"}, rpc, SESSION),
                             dict(plan="beta", enabled=False, checkout=False, portal=False, review=False))
            for action in ("checkout", "portal"):
                with self.assertRaises(Problem) as ctx:
                    billing.handle({"action": action}, rpc, SESSION)
                self.assertEqual(ctx.exception.status, 503)
            with self.assertRaises(Problem):
                billing.webhook(b"{}", "", rpc)
            for field in ("price", "customer", "plan", "account", "mode", "redirect"):
                with self.assertRaises(ValueError):
                    billing.handle({"action": "checkout", field: "ignored"}, rpc, SESSION)
            with self.assertRaises(Problem):
                billing.handle({"action": "billing"}, rpc, "")
        self.assertNotIn(SESSION, str(rpc.call_args_list))


@unittest.skipUnless(find_spec("stripe"), "Requires the optional Stripe SDK")
class Adapter(unittest.TestCase):
    def setUp(self):
        import stripe
        env = patch.dict(os.environ, {
            "VERCEL_ENV": "preview", "EB_STRIPE_MODE": "test", "EB_STUDIO_PRICE_ID": "price_studio",
            "EB_PORTAL_CONFIG": "bpc_demo", "EB_STRIPE_KEY": "rk_" + "test_" + "X"*32,
            "EB_STRIPE_WEBHOOK_SECRET": "whsec_" + "W"*32,
        }, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.requests, self.saved, self.paid = [], set(), []
        self.customer = None
        self.subscriptions = []
        self.checkout_url = "https://checkout.stripe.com/c/pay/synthetic"
        http = patch.object(stripe.RequestsClient, "request", side_effect=self.http)
        http.start()
        self.addCleanup(http.stop)

    def http(self, method, url, headers, data):
        path = urlsplit(url).path
        self.requests.append((path, headers.get("Idempotency-Key"), parse_qs(data or "")))
        response = {
            "/v1/customers": {"id": "cus_demo", "object": "customer", "livemode": False},
            "/v1/subscriptions": {"object": "list", "data": self.subscriptions, "has_more": False},
            "/v1/checkout/sessions": {"object": "checkout.session", "livemode": False, "url": self.checkout_url},
            "/v1/billing_portal/sessions": {"object": "billing_portal.session", "livemode": False,
                                             "url": "https://billing.stripe.com/p/session/synthetic"},
            "/v1/charges/ch_demo": {"object": "charge", "customer": "cus_demo", "livemode": False},
        }[path]
        return json.dumps(response).encode(), 200, {}

    def rpc(self, op, args):
        self.assertEqual(args["mode"], "test")
        self.assertEqual(args["price"], "price_studio")
        if op == "billing_status":
            return dict(enabled=True, checkout=True, portal=bool(self.customer), customer=self.customer,
                        plan="beta", review=False)
        if op == "billing_checkout":
            return dict(account="workspace", customer=self.customer, attempt="order", expires=2000000000)
        if op == "billing_bind":
            self.customer = args["customer"]
            return {}
        if op == "billing_snapshot":
            return dict(revision=len(self.saved), skip=args["customer"] != "cus_demo" or args["event"] in self.saved)
        self.assertEqual(op, "billing_apply")
        self.assertEqual(args["revision"], len(self.saved))
        self.saved.add(args["event"])
        self.paid.append(args)
        return {}

    def test_checkout_retries_reuse_keys_and_price_and_portal_is_customer_scoped(self):
        for _ in range(2):
            self.assertEqual(billing.handle({"action": "checkout"}, self.rpc, SESSION), {"url": self.checkout_url})
        self.assertEqual(self.requests[2], self.requests[-1])
        path, key, params = self.requests[-1]
        self.assertEqual((path, key), ("/v1/checkout/sessions", "eb-checkout-order"))
        self.assertEqual(params["line_items[0][price]"], ["price_studio"])
        self.assertEqual(params["success_url"], [billing.SITE])
        self.assertEqual(params["customer"], ["cus_demo"])
        self.assertRegex(params["integration_identifier"][0], r"^entities_[a-z]{8}$")
        billing.handle({"action": "portal"}, self.rpc, SESSION)
        self.assertEqual(self.requests[-1][-1]["customer"], ["cus_demo"])
        self.assertEqual(self.requests[-1][-1]["configuration"], ["bpc_demo"])
        self.assertFalse(self.saved)

    def test_never_duplicate_subscription_or_follow_arbitrary_redirects(self):
        self.subscriptions = [self.subscription()]
        with self.assertRaises(Problem):
            billing.handle({"action": "checkout"}, self.rpc, SESSION)
        self.assertFalse(any(path.endswith("sessions") for path, *_ in self.requests))
        self.subscriptions = []
        self.checkout_url = "https://checkout.stripe.com.example.invalid/"
        with self.assertRaises(Problem):
            billing.handle({"action": "checkout"}, self.rpc, SESSION)

    def test_production_rejects_test_and_preview_rejects_live(self):
        with patch.dict(os.environ, VERCEL_ENV="production"):
            self.assertIsNone(billing._settings())
        with patch.dict(os.environ, EB_STRIPE_MODE="live", EB_STRIPE_KEY="rk_"+"live_"+"X"*32):
            self.assertIsNone(billing._settings())
        with patch.dict(os.environ, EB_STRIPE_KEY="rk_"+"live_"+"X"*32):
            self.assertIsNone(billing._settings())

    @staticmethod
    def subscription():
        return dict(object="subscription", customer="cus_demo", livemode=False, status="active",
                    latest_invoice=dict(status="paid", customer="cus_demo"), items=dict(has_more=False, data=[
                        dict(quantity=1, price={"id": "price_studio"}, current_period_end=2000000000)]))

    def event(self, kind, identifier="evt_1", obj=None, live=False, age=0, tamper=False):
        payload = json.dumps({"id": identifier, "object": "event", "livemode": live, "type": kind,
                              "data": {"object": obj or {"customer": "cus_demo"}}}).encode()
        ts = str(int(time.time()) - age)
        sig = hmac.digest(os.environ["EB_STRIPE_WEBHOOK_SECRET"].encode(), ts.encode()+b"."+payload, "sha256")
        return billing.webhook(payload + (b" " if tamper else b""), "t="+ts+",v1="+sig.hex(), self.rpc)

    def test_webhook_requires_signature_exact_bytes_and_matching_mode(self):
        for override in (dict(live=True), dict(age=1000), dict(tamper=True)):
            with self.assertRaises(Problem):
                self.event("invoice.paid", **override)
        self.event("invoice.paid", obj={"customer": "cus_other", "metadata": {"account": "workspace"}})
        self.event("checkout.session.completed", obj={"customer": "cus_demo", "payment_status": "unpaid"})
        self.assertEqual((self.requests, self.paid), ([], []))

    def test_reconcile_replay_and_stale_snapshot_from_live_subscription_state(self):
        self.subscriptions = [self.subscription()]
        self.event("checkout.session.async_payment_succeeded", obj={"customer": "cus_demo", "payment_status": "paid"})
        self.event("invoice.paid")  # Same event ID
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.paid[-1]["paid_until"], 2000000000)
        self.subscriptions[0]["status"] = "canceled"
        self.event("invoice.paid", "evt_older")
        self.assertIsNone(self.paid[-1]["paid_until"])
        self.assertFalse(self.paid[-1]["subscribed"])

    def test_unpaid_wrong_price_and_risk_events(self):
        sub = self.subscription()
        self.subscriptions = [sub]
        sub["latest_invoice"]["status"] = "open"
        self.event("invoice.payment_failed")
        self.assertIsNone(self.paid[-1]["paid_until"])
        sub["latest_invoice"]["status"] = "paid"
        sub["items"]["data"][0]["price"]["id"] = "price_other"
        self.event("customer.subscription.updated", "evt_other")
        self.assertIsNone(self.paid[-1]["paid_until"])
        for i, kind in enumerate(sorted(billing.RISK)):
            self.event(kind, "evt_risk"+str(i), {"charge": "ch_demo"})
            self.assertTrue(self.paid[-1]["review"])


@unittest.skipUnless(find_spec("pgserver"), "Optional standalone PostgreSQL 16 from pgserver")
class BillingDatabase(unittest.TestCase):
    def test_atomic_binding_deduplication_retry_risk_hold_and_isolation(self):
        # No socket or DB URL. Run a disposable PostgreSQL back end in single-user mode.
        pg = Path(find_spec("pgserver").origin).parent / "pginstall/bin"
        sql = Path(__file__).resolve().parents[1] / "deploy"
        setup = "create role anon; create role authenticated; create role service_role;\n"
        setup += "".join((sql / f).read_text() for f in ("21_base.sql", "21_accounts.sql", "25_billing.sql"))
        check = """
            do $test$
            declare
                first uuid := gen_random_uuid();
                other uuid := gen_random_uuid();
                req jsonb := '{"who":"sample","price":"price_test","mode":"test"}';
                order1 jsonb;
                evt jsonb := '{"mode":"test","price":"price_test","customer":"cus_demo","revision":0,
                              "event":"evt_1","subscribed":true,"review":false}';
            begin
                insert into eb.accounts(id,name,credential,public_key,sign_count)
                    values (first,'sam','one','public',0), (other,'lee','two','public',0);
                insert into eb.account_sessions(digest,account) values ('sample',first),('second',other);
                assert eb.billing('billing_checkout',req)->>'error' = 'billing_disabled';
                update eb.billing_config set mode='test',price='price_test';
                assert eb.billing('billing_checkout',req-'who')->>'error' = 'unauthorized';
                order1 := eb.billing('billing_checkout',req);
                assert eb.billing('billing_checkout',req) = order1;
                assert eb.billing('billing_bind',req || '{"customer":"cus_demo"}')->>'error' = 'billing_conflict';
                perform eb.billing('billing_bind',req || jsonb_build_object('customer','cus_demo',
                                                                           'attempt',order1->>'attempt'));
                assert eb.billing('billing_status',req)->>'customer' = 'cus_demo';
                assert eb.billing('billing_status',req || '{"who":"second"}')->>'customer' is null;
                assert eb.billing('billing_snapshot',evt)->>'revision' = '0';
                evt := evt || jsonb_build_object('paid_until',extract(epoch from now()) + 3600);
                perform eb.billing('billing_apply',evt);
                assert eb.plan(first) = 'studio' and eb.plan(other) = 'beta';
                assert eb.billing('billing_checkout',req)->>'error' = 'billing_conflict';
                assert eb.billing('billing_apply',evt)->>'skip' = 'true';
                update eb.billing_config set mode='live';
                assert eb.plan(first) = 'beta';
                assert eb.billing('billing_snapshot',evt)->>'error' = 'billing_disabled';
                update eb.billing_config set mode='test';
                evt := evt || '{"event":"evt_2","review":true}';
                assert eb.billing('billing_apply',evt)->>'error' = 'billing_retry';
                perform eb.billing('billing_apply',evt || '{"revision":1}');
                assert eb.plan(first) = 'beta';
                perform eb.billing('billing_apply',evt || '{"event":"evt_3","revision":2,"review":false}');
                assert eb.plan(first) = 'beta';
                assert (select count(*) from eb.billing_receipts) = 3;
                assert not has_function_privilege('anon','eb.billing(text,jsonb)','execute');
            end $test$;
        """
        command = " ".join(line.partition("--")[0] for line in (setup + check).splitlines()) + "\n"
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([pg / "initdb", "-D", tmp, "-A", "trust", "--no-sync", "-E", "UTF8"],
                           capture_output=True, check=True)
            result = subprocess.run([pg / "postgres", "--single", "-D", tmp, "postgres"], input=command,
                                    capture_output=True, text=True, check=True)
        self.assertNotIn("ERROR:", result.stderr, result.stderr[:400])
