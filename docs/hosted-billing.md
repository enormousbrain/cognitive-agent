# Hosted subscriptions

**The invited beta is free.** Neither the migration nor a console visit creates a Stripe customer or initiates payment. The default plan permits three entities and 100 turns per account per UTC day. Studio would permit ten entities and 1,000 turns. Usage counts enforce limits. No per-turn charges are sent to Stripe.

A paid launch requires operator approval, a selected price and terms, a separate Stripe sandbox test, a verified webhook destination and a deliberate live configuration. [Stripe Checkout](https://docs.stripe.com/billing/subscriptions/build-subscriptions) hosts payment. The [Customer Portal](https://docs.stripe.com/customer-management/integrate-customer-portal) hosts cancellation and payment-method changes. Only an authenticated developer can request either redirect. The console posts one action without accepting a customer ID, price or destination from the client.

## Sandbox checklist

1. Use an isolated test deployment and database with the same migrations, including [25_billing.sql](../deploy/25_billing.sql). Keep the production database in mode `off`. Use a dedicated Stripe sandbox, one Studio product, one fixed recurring price and a dedicated portal configuration. Disable plan and quantity changes. Only cancellation and payment method management are needed.
2. Verify the total, renewal interval and cancellation disclosures. Review [Stripe Tax](https://docs.stripe.com/billing/taxes/collect-taxes), product tax codes, price tax behavior and applicable registrations before any paid release. This beta has no automatic tax setting. Complete any required tax configuration and test it before enabling real payments.
3. Configure the Vercel server values below. Use sensitive write-only variables for secrets. The restricted key needs Customer creation, subscription and charge reads, and creation of Checkout and Portal sessions. Avoid account-wide keys. Scope variables to the intended deployment. Never put a Stripe credential in a profile, the browser, Git or diagnostics.

| Variable | Value |
| --- | --- |
| `EB_STRIPE_MODE` | `test` outside production. The `live` setting requires Vercel production. Omit to disable. |
| `EB_STUDIO_PRICE_ID` | Fixed recurring Stripe Price ID |
| `EB_PORTAL_CONFIG` | Dedicated portal configuration ID |
| `EB_STRIPE_KEY` | Restricted key from that environment |
| `EB_STRIPE_WEBHOOK_SECRET` | Signing secret for that environment's event destination |

4. Register the **snapshot** event destination at `/entities/stripe/webhook` on the deployment. Use the direct account, API version `2026-12-16.endive` and the exact events in [EVENTS](../cognitive_agent/hosted_billing.py). Verify ingress preserves raw POST bytes and a single Stripe-Signature header, allows up to 256 KiB and has no redirects or caching. The console returns to `https://enormousbrain.com/entities` without any token or fulfillment parameters. The sandbox return page does not change production access.
5. For the isolated test database only, set the singleton `eb.billing_config.mode` to `test` and `price` to the same sandbox Price ID. The database and server must agree. Verify a test purchase, repeated Checkout clicks, delayed payment, renewal, failure, customer cancellation, refunds, disputes and duplicate deliveries. Confirm a second workspace remains on beta. Reconcile the records before considering a separate live setup.

## Entitlement and recovery

[Subscription webhooks](https://docs.stripe.com/billing/subscriptions/webhooks) are required. A signed event identifies a dedicated Stripe customer. The adapter uses the server's account mapping and fetches current subscriptions. Metadata and the browser's return path have no authority. An active subscription must have a paid latest invoice and exactly one item matching the configured price and quantity. Access expires at the item period end or earlier cancellation. There is no grace period for unpaid invoices.

Retries reuse a database-reserved Checkout operation and Stripe idempotency key. Developers can retry a pending Checkout within an hour. Completed subscription events block additional purchases while a subscription remains. A verified event ID is recorded atomically with its update. A concurrent change returns a retryable error to force a fresh Stripe read. A stale payment event therefore cannot restore a canceled subscription. The database records customer associations, entitlement timing, review flags and event IDs. No card details or webhook bodies are stored.

Refunds, disputes, early fraud warnings and multiple current subscriptions put the dedicated account on a persistent review hold. Investigate with Stripe before clearing any hold and replay a current verified event to reconcile. Monitor webhook failures and resolve repeated failures before access expires. An operator must reconcile subscriptions before deleting linked accounts. Removing a credential, uninstalling the app or switching the database to `off` does **not** cancel Stripe subscriptions. A hard shutdown requires handling existing customers separately. Keep the database off until launch approval.

## Offline verification

Install the optional SDK and disposable PostgreSQL harness in a test environment.

```sh
python -m pip install stripe==17.2.0 pgserver==0.1.4
python -B -m unittest discover -s tests -p test_hosted_billing.py -v
```

The suite runs the official SDK with intercepted HTTP transport, signs synthetic events and runs a temporary PostgreSQL 16 backend in single-user mode. Without optional dependencies the corresponding cases skip. This does not exercise Stripe's hosted UI, delivery network or a real transaction.
