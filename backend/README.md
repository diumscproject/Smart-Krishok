# Smart Krishok — backend API + mock CBS

FastAPI service that owns the database and every business rule, plus a separate mock core
banking system (`../mock-cbs`). Endpoint reference for client builders: [API.md](API.md)
(live spec at `/docs` on the running server).

## Run (whole stack)

```bash
docker compose up --build          # from the repo root
# backend  http://<laptop-ip>:8000/docs
# mock CBS http://<laptop-ip>:8001/docs
```

On first start the backend seeds the demo dataset (6 zones, 20 farmers, 9 dealers, one
active scheme with a fixed BDT 5,000 subsidy already disbursed, 8 past purchases, 3 past
rejections). Logins are in [API.md](API.md#auth).

```bash
docker compose exec backend python -m app.seed --reset   # wipe + reseed (backend DB and CBS)
python3 scripts/demo_transactions.py                     # walk both flows + every rejection
```

Find the laptop's LAN IP (`ipconfig` on Windows, `ip addr` / `ifconfig` elsewhere) and point
the phones' apps at `http://<that-ip>:8000`. Allow ports 8000/8001 through the firewall.

## Layout

| Path | What |
|---|---|
| `app/models.py` | Data model (zones, farmers, dealers, products, schemes, cards, stock, orders, transactions, OTPs, notifications, audit log) |
| `app/services/rules.py` | **The rule engine** — the 8 checks, one callable, used by both flows |
| `app/services/orders.py` | Order placement (Flow A and Flow B share it) |
| `app/services/otp.py` | OTP issue/verify: single use, 3-minute expiry, lockout after 3 failures |
| `app/services/payments.py` | Hold → debit → credit dealer, idempotency, reconciliation of unknown bank results |
| `app/services/disbursement.py` | Fixed subsidy to every card, never twice |
| `app/services/audit.py` | Append-only, hash-chained audit log (PostgreSQL trigger blocks UPDATE/DELETE) |
| `app/services/sms.py` | Pluggable SMS gateway; demo gateway prints to the log and keeps an outbox |
| `app/seed.py`, `app/seed_data.py` | Demo dataset, created through the real service layer |

## Tests

```bash
pip install -r requirements-dev.txt -r ../mock-cbs/requirements.txt
python -m pytest tests -q                                        # SQLite
TEST_DATABASE_URL=postgresql+psycopg2://user:pw@localhost/sk_test python -m pytest tests -q   # PostgreSQL
cd ../mock-cbs && python -m pytest tests -q
```

The tests run the real mock-CBS app in-process and reseed before every test. They cover both
purchase flows and the full rejection matrix: unknown / inactive farmer, blocked card,
inactive scheme, unauthorized and suspended dealer, out-of-zone dealer, unapproved product,
season limit, out of stock (at order and at payment), insufficient balance, wrong / expired /
locked / missing OTP, duplicate requests (same and different idempotency key, and five
concurrent payments), unknown CBS results (applied and not applied), CBS down during
reconciliation, dealer-credit failure, bank decline, disbursement idempotency, audit chain
integrity, role checks and the AI hook.

## Known limitations (demo scope)

- SMS goes to the container log and the `notifications` table; `/debug/*` exposes OTPs so the
  demo works without a gateway. Set `DEBUG_ENDPOINTS=false` to remove those routes.
- Settlement runs against the mock CBS, not a real core banking system.
- Reconciliation treats a CBS "not found" as "never applied" and releases the hold. A real
  bank integration would also need the bank to guarantee that a timed-out request cannot land
  later (or a cancel call).
- In Flow B a dealer holding the farmer's phone could read the OTP; this is accepted and named.
