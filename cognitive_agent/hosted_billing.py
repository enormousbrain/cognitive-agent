"""Optional hosted Stripe Billing. All prices, accounts and origins are server selected."""
from dataclasses import dataclass
from hashlib import sha256
import os
import re
from urllib.parse import urlsplit

from .hosted_auth import session_digest
from .models import exact
from .playground import Problem

SITE = "https://enormousbrain.com/entities"
VERSION = "2026-12-16.endive"
RISK = {"charge.refunded", "charge.dispute.created", "radar.early_fraud_warning.created"}
EVENTS = RISK | {
    "checkout.session.completed", "checkout.session.async_payment_succeeded",
    "checkout.session.async_payment_failed", "customer.subscription.created",
    "customer.subscription.updated", "customer.subscription.deleted",
    "customer.subscription.paused", "customer.subscription.resumed",
    "invoice.paid", "invoice.payment_failed", "invoice.voided",
    "invoice.marked_uncollectible",
}


@dataclass(frozen=True, repr=False)
class _Settings:
    mode: str
    price: str
    config: str
    key: str
    secret: str

    def scope(self):
        return {"mode": self.mode, "price": self.price}


def _settings():
    env = os.environ
    mode = env.get("EB_STRIPE_MODE")
    if (mode not in ("test", "live") or
            (mode == "live") != (env.get("VERCEL_ENV") == "production")):
        return None
    cfg = _Settings(mode, env.get("EB_STUDIO_PRICE_ID", ""), env.get("EB_PORTAL_CONFIG", ""),
                    env.get("EB_STRIPE_KEY", ""), env.get("EB_STRIPE_WEBHOOK_SECRET", ""))
    if (re.fullmatch(r"price_[a-zA-Z0-9]+", cfg.price)
            and re.fullmatch(r"bpc_[a-zA-Z0-9]+", cfg.config)
            and cfg.key.startswith("rk_" + mode + "_") and len(cfg.key) >= 32
            and cfg.secret.startswith("whsec_") and len(cfg.secret) >= 24):
        return cfg


def _client(cfg):
    try:
        import stripe
    except ImportError:
        raise Problem(503, "billing_unavailable") from None
    return stripe.StripeClient(cfg.key, stripe_version=VERSION, max_network_retries=0,
                               http_client=stripe.RequestsClient(timeout=6))


def _request(method, *args, **kwargs):
    import stripe
    try:
        return method(*args, **kwargs).to_dict()
    except stripe.StripeError:
        raise Problem(503, "billing_unavailable") from None


def _redirect(response, host, cfg):
    url = response.get("url", "")
    parsed = urlsplit(url)
    if (response.get("livemode") is not (cfg.mode == "live") or parsed.scheme != "https"
            or parsed.netloc != host or not parsed.path.startswith("/")):
        raise Problem(503, "billing_unavailable")
    return {"url": url}


def _subscriptions(api, customer, cfg):
    # Dedicated customer per workspace. Inspect the current state even when the event
    # is old or mentions a subscription superseded by another purchase.
    page = _request(api.subscriptions.list, {
        "customer": customer, "status": "all", "expand": ["data.latest_invoice"], "limit": 100,
    })
    if page["has_more"]:
        raise Problem(503, "billing_review")
    found = []
    for sub in page["data"]:
        if sub["customer"] != customer or sub["livemode"] is not (cfg.mode == "live"):
            raise Problem(503, "billing_unavailable")
        if sub["status"] not in ("canceled", "incomplete_expired"):
            found.append(sub)
    return found


def handle(body, rpc, session):
    """Same-origin, authenticated POSTs only. The host enforces Origin and CSRF."""
    exact(body, {"action"})
    action = body["action"]
    if action not in ("billing", "checkout", "portal"):
        raise Problem(400, "invalid_request")
    who = session_digest(session)
    if not who:
        raise Problem(401, "unauthorized")
    cfg = _settings()
    args = {"who": who, **(cfg.scope() if cfg else {})}
    state = rpc("billing_status", args)
    enabled = bool(cfg and state["enabled"])
    if action == "billing":
        return dict(enabled=enabled, plan=state["plan"], review=state["review"],
                    checkout=enabled and state["checkout"], portal=enabled and state["portal"])
    if not enabled:
        raise Problem(503, "billing_disabled")
    if not state[action]:
        raise Problem(409, "billing_conflict")
    api = _client(cfg).v1
    if action == "portal":
        portal = _request(api.billing_portal.sessions.create, {
            "customer": state["customer"], "configuration": cfg.config, "return_url": SITE,
        })
        return _redirect(portal, "billing.stripe.com", cfg)

    # Retries across different Vercel instances reuse the DB-reserved operation.
    order = rpc("billing_checkout", args)
    customer = order["customer"]
    if not customer:
        created = _request(api.customers.create, {}, options={
            "idempotency_key": "eb-customer-" + cfg.mode + "-" + order["account"],
        })
        if created["livemode"] is not (cfg.mode == "live"):
            raise Problem(503, "billing_unavailable")
        customer = created["id"]
        rpc("billing_bind", dict(args, customer=customer, attempt=order["attempt"]))
    if _subscriptions(api, customer, cfg):
        raise Problem(409, "billing_conflict")
    attempt = order["attempt"]
    suffix = "".join(chr(97 + c % 26) for c in sha256(attempt.encode()).digest()[:8])
    checkout = _request(api.checkout.sessions.create, {
        "mode": "subscription", "customer": customer, "line_items": [{"price": cfg.price, "quantity": 1}],
        "success_url": SITE, "cancel_url": SITE, "expires_at": order["expires"],
        "integration_identifier": "entities_" + suffix,
    }, options={"idempotency_key": "eb-checkout-" + attempt})
    return _redirect(checkout, "checkout.stripe.com", cfg)


def _paid_until(sub, price):
    items = sub["items"]
    invoice = sub["latest_invoice"]
    if (sub["status"] != "active" or sub.get("pause_collection") or not isinstance(invoice, dict)
            or invoice["status"] != "paid" or invoice["customer"] != sub["customer"]
            or items["has_more"] or len(items["data"]) != 1):
        return None
    item = items["data"][0]
    if item["price"]["id"] != price or item["quantity"] != 1:
        return None
    end = item["current_period_end"]
    return min(end, sub.get("cancel_at") or end)


def webhook(raw_bytes, signature, rpc):
    """Only a verified snapshot webhook reconciled against Stripe can grant access."""
    cfg = _settings()
    if not cfg:
        raise Problem(503, "billing_disabled")
    if not isinstance(raw_bytes, bytes) or len(raw_bytes) > 262144 or not isinstance(signature, str) or not signature:
        raise Problem(400, "invalid_webhook")
    client = _client(cfg)
    import stripe
    try:
        event = client.construct_event(raw_bytes, signature, cfg.secret, tolerance=300).to_dict()
        kind = event["type"]
        if event["livemode"] is not (cfg.mode == "live") or event.get("account") or event.get("context"):
            raise Problem(400, "invalid_webhook")
        if kind not in EVENTS:
            return {"received": True}
        obj = event["data"]["object"]
        # Pending or failed attempts never grant a plan. A late notification
        # must not undo a later successful payment on this customer.
        if kind.startswith("checkout.session.") and obj.get("payment_status") != "paid":
            return {"received": True}
        customer = obj.get("customer")
        if kind in RISK and not customer and obj.get("charge"):
            charge = _request(client.v1.charges.retrieve, obj["charge"])
            customer = charge["customer"]
        if not customer:
            return {"received": True}
        args = dict(cfg.scope(), event=event["id"], customer=customer)
        snapshot = rpc("billing_snapshot", args)
        if snapshot.get("skip"):
            return {"received": True}
        active = _subscriptions(client.v1, customer, cfg)
        until = _paid_until(active[0], cfg.price) if len(active) == 1 else None
        rpc("billing_apply", dict(args, revision=snapshot["revision"], subscribed=bool(active),
                                 paid_until=until, review=kind in RISK or len(active) > 1))
    except (ValueError, TypeError, KeyError, AttributeError, stripe.SignatureVerificationError):
        raise Problem(400, "invalid_webhook") from None
    return {"received": True}
