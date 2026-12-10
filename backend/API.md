# Smart Krishok API — summary for client builders

The backend (FastAPI) owns the database and every business rule. The Django portal and both
Flutter apps are thin clients that call these endpoints. **Nothing writes to the database
except this API.**

- Live, always-current spec: `GET /docs` (Swagger UI) and `GET /openapi.json` on the running
  backend. A snapshot is committed at [`openapi.json`](openapi.json).
- Base URL in the demo: `http://<laptop-LAN-IP>:8000` (phones on the same Wi-Fi). Mock CBS:
  `:8001`.
- All bodies are JSON. Money is a **string** with two decimals (`"1350.00"`), BDT. Datetimes
  are ISO-8601 UTC with offset.

## Auth

`POST /auth/login` `{"username": "...", "password": "..."}` → 

```json
{"access_token": "eyJ...", "token_type": "bearer", "role": "farmer|dealer|admin",
 "user_id": 3, "farmer_id": 1, "dealer_id": null, "full_name": "Rafiqul Islam"}
```

Send `Authorization: Bearer <token>` on every other call. Tokens last 12 h.
Farmers and dealers log in with their **phone number** as username.
`POST /auth/token` is the same thing as an OAuth2 form (for the Swagger "Authorize" button).
`GET /auth/me` returns the current user.

| Seeded login | Password | Who |
|---|---|---|
| `admin` | `admin123` | Administrator |
| `01711000001` | `dealer123` | Karim Krishi Bitan, Savar (authorized) |
| `01711000002` | `dealer123` | Rahima Sar O Beej Ghar, Savar (authorized) |
| `01711000003` | `dealer123` | Jalal Traders, Savar (**PENDING** — not authorized) |
| `01711000004` | `dealer123` | Dhamrai Krishi Seba, Dhamrai (other zone) |
| `01811000001` | `farmer123` | Rafiqul Islam, Savar, smartphone |
| `01911000002` | `farmer123` | Morium Akter, Savar, **feature phone** |
| `01811000020` | `farmer123` | Sirajul Haque, Savar — **SUSPENDED** (login refused) |

All farmers: `018…` numbers are smartphone users, `019…` are feature-phone users.
Full list: `python -m app.seed` data in [`app/seed_data.py`](app/seed_data.py).

## Errors

Every error uses one envelope:

```json
{"error": {"code": "DEALER_OUT_OF_ZONE", "message": "human readable", "...": "extra fields"}}
```

Rule-engine rejections (HTTP 422) add: `check` (1–8), `check_name`, `order_id`,
`order_status`, and `checks` — the full trace, one entry per check with `result`
`PASS | FAIL | SKIPPED`. Show `message` to the user; branch on `code`.

| HTTP | Meaning |
|---|---|
| 400 | Missing header/field (`IDEMPOTENCY_KEY_REQUIRED`, `DEALER_REQUIRED`, `FARMER_REQUIRED`) |
| 401 | `UNAUTHENTICATED`, `TOKEN_EXPIRED`, `INVALID_CREDENTIALS`, `INVALID_SERVICE_KEY` |
| 403 | Wrong role or not your resource (`FORBIDDEN`, `DEALER_OUT_OF_ZONE` on browse) |
| 404 | `NOT_FOUND`, `UNKNOWN_DISEASE` |
| 409 | State conflict (`ORDER_ALREADY_PAID`, `PAYMENT_IN_PROGRESS`, `ORDER_NOT_PAYABLE`, `DUPLICATE`) |
| 422 | Rule-engine rejection or `VALIDATION_ERROR` (body/params malformed, `fields` lists them) |
| 429 | `OTP_RESEND_LIMIT` |
| 503 | `CBS_UNAVAILABLE` (onboarding needs the bank) |

## The rule engine (one service, both flows)

Runs at order placement (checks 1–7) and again at payment (1–8), stopping at the first failure.

| # | check_name | Failure codes |
|---|---|---|
| 1 | FARMER_ELIGIBLE | `FARMER_NOT_FOUND`, `FARMER_INACTIVE`, `NO_CARD`, `CARD_BLOCKED`, `SCHEME_INACTIVE` |
| 2 | DEALER_AUTHORIZED | `DEALER_NOT_FOUND`, `DEALER_NOT_AUTHORIZED` |
| 3 | DEALER_IN_FARMER_ZONE | `DEALER_OUT_OF_ZONE` (no override exists) |
| 4 | PRODUCTS_APPROVED | `PRODUCT_NOT_APPROVED`, `PRODUCT_NOT_FOUND`, `EMPTY_ORDER` |
| 5 | WITHIN_SEASON_LIMIT | `SEASON_LIMIT_EXCEEDED` (+ `limit`, `used`, `product_id`) |
| 6 | DEALER_HAS_STOCK | `OUT_OF_STOCK` (+ `out_of_stock` list). Dealer gets a RESTOCK alert |
| 7 | BALANCE_SUFFICIENT | `INSUFFICIENT_BALANCE` (+ `total`, `available`) |
| 8 | OTP_VALID | `OTP_INVALID` (+ `attempts_remaining`), `OTP_EXPIRED`, `OTP_LOCKED`, `OTP_NOT_ISSUED`, `OTP_ALREADY_USED` |

Every rejection is written to the append-only audit log with its reason and the farmer gets
an SMS. A failure in checks 1–7, or `OTP_LOCKED`, marks the order `REJECTED` (start a new
order). `OTP_INVALID` / `OTP_EXPIRED` leave the order payable — re-enter or request a new OTP.
Payment-time bank failures add `CBS_INSUFFICIENT_FUNDS`, `CBS_ACCOUNT_BLOCKED`,
`CBS_NOT_APPLIED`.

## The purchase — both flows, same four calls

```
POST /orders                 → order PENDING_PAYMENT  (checks 1–7; no money held)
POST /orders/{id}/otp        → SMS with OTP to the FARMER's own phone
POST /orders/{id}/pay        → checks 1–8, hold, debit card, credit dealer → PAID
POST /orders/{id}/fulfil     → dealer hands over goods → FULFILLED
```

**Flow A — smartphone farmer** (farmer token): `GET /farmer/dealers` →
`GET /farmer/dealers/{dealer_id}/catalogue` → `POST /orders {"dealer_id": 1, "items": [...]}` →
`POST /orders/{id}/otp` → farmer types the SMS code → `POST /orders/{id}/pay`.

**Flow B — feature-phone farmer at the shop** (dealer token):
`GET /dealer/farmers/lookup?q=<phone|NID|card no>` → `GET /dealer/farmers/{farmer_id}/catalogue` →
`POST /orders {"farmer_id": 2, "items": [...]}` → `POST /orders/{id}/otp` → farmer reads the code
off his phone → dealer enters it → `POST /orders/{id}/pay` → farmer receives SMS receipt.

### POST /orders

Headers: optional `Idempotency-Key` (lets an offline queue re-send safely; a repeat returns
the original order with HTTP 200 instead of 201).

```json
{"dealer_id": 1, "items": [{"product_id": 1, "quantity": 1}, {"product_id": 12, "quantity": 2}]}
```

(farmer token: send `dealer_id`; dealer token: send `farmer_id`.) Response 201 `Order`:

```json
{"id": 12, "order_no": "ORD-261208-84D522", "farmer_id": 2, "farmer_name": "Morium Akter",
 "farmer_phone_masked": "019*****002", "dealer_id": 1, "dealer_shop_name": "Karim Krishi Bitan",
 "scheme_id": 1, "channel": "FARMER_APP|DEALER_ASSISTED", "status": "PENDING_PAYMENT",
 "total_amount": "1350.00", "rejection_code": null, "rejection_reason": null,
 "items": [{"product_id": 1, "product_name": "Urea", "unit": "bag (50 kg)", "quantity": 1,
            "unit_price": "1350.00", "line_total": "1350.00"}],
 "created_at": "...", "paid_at": null, "fulfilled_at": null, "transaction": null}
```

Order `status`: `PENDING_PAYMENT → PAYMENT_PROCESSING → PAID → FULFILLED`, or `REJECTED`,
`CANCELLED`, `PENDING_RECONCILIATION` (bank result unknown).

### POST /orders/{id}/otp

No body. → `{"order_id": 12, "sent_to": "019*****002", "expires_at": "...", "expires_in_seconds": 180, "max_attempts": 3}`.
A new OTP supersedes the previous one. Max 5 per order. OTPs are single-use, expire in
3 minutes, and lock after 3 wrong attempts (which rejects the order).

### POST /orders/{id}/pay

Headers: **`Idempotency-Key` required** (≥ 8 chars; use a UUID generated once per payment
attempt and **reuse it on every retry**). Body `{"otp": "123456"}`.

| HTTP | `result` | Meaning |
|---|---|---|
| 200 | `COMPLETED` | Paid. Hand over goods. |
| 202 | `PENDING` | Bank result unknown. **Do not pay again.** Poll `GET /transactions/{txn_ref}` or the order. The farmer gets an SMS when reconciled. |
| 409 | — | `ORDER_ALREADY_PAID` / `PAYMENT_IN_PROGRESS` (different key on an already-paid order) |
| 422 | — | Rejected (see codes above) |

```json
{"result": "COMPLETED", "message": "Payment successful. Dealer may hand over the goods.",
 "idempotent_replay": false,
 "order": {"...": "Order"},
 "transaction": {"id": 29, "txn_ref": "TXN-261208125431-CFECAB", "type": "PURCHASE", "order_id": 12,
                 "farmer_id": 2, "dealer_id": 1, "amount": "1350.00", "status": "COMPLETED",
                 "failure_code": null, "failure_reason": null, "balance_after": "1750.00",
                 "created_at": "...", "completed_at": "..."}}
```

Response header `Idempotent-Replay: true` when the result is a replay. Transaction `status`:
`INITIATED`, `DEBITED` (farmer paid, dealer credit being settled — treat as paid),
`COMPLETED`, `FAILED`, `PENDING_RECONCILIATION`.

Other order calls: `GET /orders/{id}`, `POST /orders/{id}/cancel` (only `PENDING_PAYMENT`),
`POST /orders/{id}/fulfil` (dealer, only `PAID`), `GET /transactions/{txn_ref}`.

## Farmer app (`role=farmer`)

| Method | Path | Returns |
|---|---|---|
| GET | `/farmer/me` | Farmer profile with `zone` and `card` (`balance`, `held_amount`, `available_balance`) |
| GET | `/farmer/card` | Card, balance refreshed from the bank |
| GET | `/farmer/dealers` | **Only** authorized dealers in the farmer's own zone |
| GET | `/farmer/dealers/{dealer_id}/catalogue?in_stock_only=false` | `[{product_id, sku, name, name_bn, category, unit, unit_price, in_stock, season_limit, already_bought, remaining_limit}]` |
| GET | `/farmer/orders` | Order history (newest first, `limit`, `offset`) |
| GET | `/farmer/transactions` | Disbursements + purchases |
| GET | `/farmer/notifications` | SMS/in-app messages (OTP messages hidden unless `include_otp=true`) |
| POST | `/farmer/notifications/{id}/read` | Mark read |

## Dealer app (`role=dealer`)

| Method | Path | Notes |
|---|---|---|
| GET | `/dealer/me` | Dealer + zone |
| GET | `/dealer/farmers/lookup?q=` | By phone, NID or card number → `[{farmer_id, name, phone_masked, has_smartphone, zone_name, in_my_zone, status, card_number}]` |
| GET | `/dealer/farmers/{farmer_id}/catalogue` | What this farmer can buy here (403 if other zone) |
| GET | `/dealer/stock` | `[{product_id, sku, name, category, unit, unit_price, quantity, updated_at}]` |
| PUT | `/dealer/stock/{product_id}` | `{"quantity": 50}` absolute |
| POST | `/dealer/stock/{product_id}/adjust` | `{"delta": 10}` (or negative) |
| GET | `/dealer/orders?status=PAID` | Incoming + assisted orders |
| GET | `/dealer/transactions` | Settlements |
| GET | `/dealer/notifications?kind=` | Includes `NEW_ORDER`, `PAYMENT_RECEIVED`, `RESTOCK` |
| GET | `/dealer/restock-alerts` | Orders rejected for lack of stock |

## Admin / Django portal (`role=admin`)

| Method | Path | Body / notes |
|---|---|---|
| POST | `/admin/zones` | `{code, name, district, division, latitude?, longitude?}` |
| POST | `/admin/farmers` | `{nid, name, name_bn?, phone, has_smartphone, zone_id, village?, land_acres, crops[], scheme_id, password?}` — opens bank account, issues card, creates login |
| GET | `/admin/farmers?zone_id=&q=&status=` | |
| GET/PATCH | `/admin/farmers/{id}` | PATCH `{status: ACTIVE|SUSPENDED, has_smartphone?, land_acres?, crops?, village?}` |
| PATCH | `/admin/cards/{card_id}?status=ACTIVE|BLOCKED` | |
| POST | `/admin/dealers` | `{name, shop_name, phone, license_no, zone_id, address?, authorization_status, password?}` |
| GET | `/admin/dealers?zone_id=&authorization_status=` | |
| PATCH | `/admin/dealers/{id}` | `{authorization_status: PENDING|AUTHORIZED|SUSPENDED|REVOKED}` |
| GET | `/admin/dealers/{id}/stock` | |
| POST/PATCH | `/admin/products`, `/admin/products/{id}` | `{sku, name, name_bn?, category: FERTILISER|SEED|PESTICIDE, unit, unit_price}` |
| POST | `/admin/schemes` | `{code, name, season, start_date, end_date, subsidy_amount, status, products: [{product_id, max_qty_per_season}]}` |
| PATCH | `/admin/schemes/{id}` | `{name?, end_date?, status?}` (amount is fixed) |
| PUT | `/admin/schemes/{id}/products` | `[{product_id, max_qty_per_season}]` replaces the approved list |
| POST | `/admin/schemes/{id}/disburse` | `{}` or `{"farmer_ids": [..]}` → fixed amount to each card, never twice |
| GET | `/admin/orders`, `/admin/transactions` | filters: `status`, `farmer_id`, `dealer_id`, `type` |
| GET | `/admin/audit` | filters: `action`, `outcome`, `reason_code`, `farmer_id`, `dealer_id` |
| GET | `/admin/audit/verify` | Walks the hash chain → `{valid, entries_checked, head_hash}` |
| GET | `/admin/rejections` | Every rejection with reason |
| GET | `/admin/notifications?kind=&phone=` | SMS outbox |
| POST | `/admin/reconcile` | Resolve unknown bank results now (also runs every 30 s) |
| GET | `/admin/stats` | Dashboard counts and totals, `rejections_by_reason` |

Read-only for any logged-in user: `GET /zones`, `GET /products`, `GET /schemes`.

## AI service hook

Auth: farmer bearer token **or** header `X-Service-Key: <SERVICE_API_KEY>` (default
`dev-ai-service-key`).

`POST /ai/diagnoses`

```json
{"disease_code": "Tomato___Late_blight", "confidence": 0.93, "farmer_id": 1,
 "crop": "tomato", "model_version": "mnv2-0.1", "image_ref": "optional", "notify_sms": false}
```

`farmer_id` is required with the service key and ignored with a farmer token. Labels are the
PlantVillage class names as published (spaces → underscores, case-insensitive), plus rice:
`Rice___Bacterial_leaf_blight`, `Rice___Brown_spot`, `Rice___Leaf_smut`, `Rice___Leaf_blast`,
`Rice___Hispa`, `Rice___healthy`. `GET /ai/diseases` lists every supported label.

Response:

```json
{"diagnosis_id": 4, "disease_code": "Tomato___Late_blight", "display_name": "Tomato late blight",
 "crop": "tomato", "is_healthy": false, "confidence": 0.93,
 "remedy": "Remove and destroy infected leaves. Spray Mancozeb 80 WP ...", "remedy_bn": null,
 "recommended_products": [
   {"product_id": 12, "sku": "PST-MANC", "name": "Mancozeb 80 WP", "unit": "packet (500 g)",
    "unit_price": "260.00", "remaining_limit": 3,
    "dealers": [{"dealer_id": 1, "shop_name": "Karim Krishi Bitan", "phone": "01711000001", "in_stock": 41}]}],
 "note": null}
```

Only products **approved under the farmer's scheme**, sold by **authorized dealers in his
zone** with **stock > 0**, are recommended — so the app can go straight to `POST /orders`.

Also: `GET /ai/remedies/{disease_code}?farmer_id=` (lookup without recording),
`GET /ai/zones` (service key; zones with lat/lon for weather), `POST /ai/broadcast`
(service key) `{"zone_id": 1, "kind": "WEATHER", "message": "Heavy rain expected..."}` → SMS to
every active farmer in that zone.

## Debug (demo only, `DEBUG_ENDPOINTS=true`)

There is no real SMS gateway. SMS are printed to the backend log and stored in the outbox.

- `GET /debug/otp/latest?phone=01911000002` → `{"otp": "483920", "order_id": 12, ...}`
- `GET /debug/sms?phone=&limit=` → SMS outbox

## Mock CBS (port 8001)

`POST /accounts`, `GET /accounts/{no}`, `GET /accounts/{no}/statement`, `POST /debit`,
`POST /credit` (`{account_no, amount, reference, narration}`; idempotent by `reference`),
`GET /transactions/{reference}` (404 `NOT_FOUND` = never applied).

Fault injection for the demo of an unknown bank result:

```bash
curl -X POST http://localhost:8001/admin/faults -H 'content-type: application/json' \
  -d '{"mode": "unknown_after_commit", "operations": ["debit"], "remaining": 1}'
```

`unknown_after_commit` — debit applied, caller gets a 504 → payment `PENDING`, then
reconciliation completes it. `unknown_before_commit` — 504 without applying → reconciliation
releases the hold and fails the order (`CBS_NOT_APPLIED`). `down` — every matching call 504s.
`{"mode": "none"}` clears.
