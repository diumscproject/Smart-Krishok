# Smart Krishok — admin + dealer web portal (Django)

Server-rendered Django app for two kinds of user:

- **Administrator**: zones, dealer onboarding and authorization, krishok onboarding, product
  catalogue, schemes (approved products and per-season limits), disbursing the fixed subsidy,
  orders, transactions, rejections, the audit log (with hash-chain check) and the SMS outbox.
- **Dealer**: stock, incoming orders, restock alerts, selling at the counter to a
  feature-phone krishok with the one-time password step (Flow B), daily settlement.

## Thin client: the backend owns everything

This app has **no database and no Django models**. `django.contrib.auth` and the Django admin
are not installed. Every read and write is an HTTP call to the FastAPI backend
(`portal/api.py`), exactly like the mobile apps, so the backend's rule engine and append-only
audit log see every action. Login state (the backend's JWT) is kept in a server-side file
session.

- Money stays a string from the API (`"1350.00"`). The only arithmetic (the dealer's daily
  settlement) uses `Decimal`, never float.
- Errors from the backend (`{"error": {"code", "message"}}`) are shown with the backend's own
  message; rule-engine rejections also show the check-by-check trace.
- Payment: one `Idempotency-Key` per order, kept in the session and reused on every retry, so
  a double click or a retry after a timeout can never debit twice. A `202 PENDING` bank result
  tells the dealer not to take payment again.
- `/admin/` here is the Smart Krishok admin portal, not Django's admin.

## Run

With the whole system: `docker compose up --build` at the repo root, then open
`http://<laptop-ip>:8080`.

Alone, against a backend already running:

```bash
cd admin-web
pip install -r requirements.txt
API_BASE_URL=http://localhost:8000 python manage.py runserver 0.0.0.0:8080
```

| Variable | Default | Meaning |
|---|---|---|
| `API_BASE_URL` | `http://localhost:8000` | Backend address (`http://backend:8000` in compose) |
| `API_TIMEOUT_SECONDS` | `15` | Per-request timeout |
| `DEMO_SHOW_OTP` | `true` | Shows the "krishok's phone" demo page (`/demo/phone/`), which reads the backend's SMS outbox. Needs `DEBUG_ENDPOINTS=true` on the backend. Demo only. |
| `DJANGO_SECRET_KEY` | dev value | Set anything outside a demo |
| `DJANGO_ALLOWED_HOSTS` | `*` | Comma separated |
| `DJANGO_DEBUG` | `false` | |
| `DISPLAY_TIME_ZONE` | `Asia/Dhaka` | Times are shown in this zone |

Demo logins come from the backend seed: `admin` / `admin123`, dealer `01711000001` /
`dealer123`. Krishok log in to the farmer app, not here.

## Demo walk-through (Flow B at the counter)

1. Log in as dealer `01711000001`. **Sell to krishok** → search `01911000002` (Morium Akter,
   feature phone) → **Build order** → enter quantities → **Place order and send OTP**.
2. Checks 1–7 run when the order is placed. The OTP goes to the krishok's own phone. In the
   demo, click **Open phone** to see that phone's SMS in a second tab.
3. Type the OTP → **Confirm payment** (checks 1–8, debit, credit dealer) → **Goods handed over**.
4. Rejections to show: quantity above the season limit, a product at 0 stock (the dealer gets
   a restock alert), a wrong OTP (attempts remaining), three wrong OTPs (locked), a krishok
   from another zone (cannot even start an order). As admin, each appears under **Rejections**
   and **Audit log** with its reason.

## Tests

```bash
cd admin-web
python manage.py test portal.tests.test_unit            # backend mocked, runs anywhere
SK_LIVE_API_URL=http://localhost:8000 python manage.py test portal   # + end-to-end against a live backend
```

- `test_unit.py` (24 tests, backend **mocked**): no database/no models, error envelope
  handling, backend-down and expired-token pages, role guards, farmer login refused, payment
  idempotency key reused across retries and distinct per order, pending bank result, form
  validation, money without float.
- `test_live.py` (16 tests, **real backend + mock CBS, no mocks**; skipped unless
  `SK_LIVE_API_URL` is set). Each run onboards its own zones, dealer, krishok, products and
  scheme through the admin screens and disburses the subsidy, then drives Flow B end to end
  (wrong OTP, correct OTP, repeated payment does not debit twice, fulfil, SMS receipt, stock
  decrement, settlement) and the rejection matrix from the dealer screens: season limit,
  insufficient balance, out of stock + restock alert, product not approved, out of zone,
  krishok suspended, card blocked, dealer not authorized, OTP lockout, cancel. Each rejection
  is checked in the admin audit log.
