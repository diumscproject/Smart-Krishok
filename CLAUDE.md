# Smart Krishok — Project Context

MSc project, Dept. of CSE, Dhaka International University.
Supervisor: Md. Tahzib Ul Islam (Associate Professor). Team of 5.

Full title: "An AI-Based Traceable Benefit Settlement Framework for Purpose-Restricted
Agricultural Subsidies with Feature-Phone Inclusion".

## The one thing that matters

The core of this project is the **farmer-to-authorized-dealer transaction**: a government
subsidy that reaches a farmer as a card balance and can be spent only on approved
agricultural products, only with a dealer authorized in the farmer's own zone, with every
check and every rejection logged. Every other feature, the AI included, exists to support
that transaction. If a decision trades away transaction correctness for a nicer feature,
the transaction wins.

Farmers are referred to as *krishok*.

## The two purchase flows

Both flows must hit the same backend endpoints and the same rule engine. Only the channel
differs. This is what makes it one system rather than two.

**Flow A — smartphone farmer.** Opens the farmer app, sees only authorized dealers in his
own zone, picks products from that dealer's catalogue, places the order, pays from his card
balance. Dealer hands over the goods.

**Flow B — feature-phone farmer.** Goes to the dealer's shop. The dealer looks him up and
builds the order on his behalf, then requests payment. A one-time password goes to the
*farmer's own* phone. The farmer reads it out, the dealer enters it, the transaction
settles. The farmer gets an SMS receipt.

Nothing moves without the farmer's one-time password. That is the identity control, and it
works on any phone.

## Business rules (settled by DIU, do not change without asking)

- Dealers are authorized **zone-wise**. A farmer can **never** buy outside his zone. No
  admin override.
- The dealer **holds stock** and updates it in the dealer app.
- If an item is out of stock, the order is **rejected** and the dealer gets a **restock
  notification**. Money is not held on a pending order.
- The card is **scheme-only**: no cash withdrawal, ever.
- The subsidy is a **fixed amount for every farmer** — not scaled by land size or crop.
- Only **approved products** under the farmer's scheme can be bought.
- Every rejection is logged with its reason, and the farmer is notified by SMS.
- Payment requests are **idempotent**: a retried request must never debit twice.

## What gets built (6 pieces)

| Piece | Stack | Purpose |
|---|---|---|
| Backend API | **FastAPI** (Python) | Owns the data and all business rules |
| Mock CBS | separate service | Card balances, debit, credit, status check |
| Admin/Dealer web app | **Django** | Onboarding, schemes, disbursement, audit views |
| Farmer app | **Flutter** | Browse by zone, order, pay, history, leaf photo |
| Dealer app | **Flutter** | Order on behalf, OTP entry, stock, incoming orders |
| AI service | **Python** | Crop disease detection, weather alerts |

Datasets come from Kaggle (PlantVillage plus a rice leaf dataset).

### Architecture rule

**FastAPI owns the database and every business rule.** The Django app is a front end that
calls the API exactly like the mobile apps do. Do not write to the transaction tables from
Django, and do not use Django's built-in admin for onboarding — writes the API cannot see
will break the audit trail.

## Data model (the spine)

zones · farmers (zone, land, crops) · dealers (zone, authorization status) · products
(category, unit) · schemes (approved product list, limits) · cards (balance) · stock
(dealer, product, quantity) · orders · transactions · audit log (append-only).

## Rule engine — checks before any payment

1. Farmer eligible and active
2. Dealer authorized
3. Dealer in the farmer's zone
4. Every product approved under the scheme
5. Quantity within the per-season limit
6. Dealer has stock
7. Card balance sufficient
8. One-time password valid (single use, short expiry, lockout after 3 failures)

A failure at any step rejects the transaction, logs the reason, and notifies the farmer.

## AI features

**In scope now**
- **Crop disease detection.** MobileNetV2 transfer learning, served from the Python
  service, returning disease, confidence and remedy. The remedy must link to the approved
  products in the farmer's scheme that treat that disease, available from a dealer in his
  zone. This is what ties the AI to the transaction.
- **Weather alerts.** Live forecast API with thresholds over it for rain, heat and storm
  risk, pushed by SMS so feature-phone farmers get them too. This is rules over an API, not
  a trained model — describe it honestly as such.

**Deferred (phase 2)**
Fraud and anomaly detection on transactions, dealer demand forecasting, soil analysis,
seasonal crop suggestion, Bangla question-answering assistant, maker-checker approval on
disbursement.

## Two-day demo scope (agreed)

Demo-grade, not production. Everything runs with one `docker compose up`, plus a demo
script that walks through both flows and the rejection cases.

Deliberately out of scope for the two days:
- SMS goes to a console log and an endpoint behind a pluggable interface, not a real gateway.
- The disease model is trained on a subset for a short run; accuracy will be modest. The
  pipeline is real and retrainable.
- Tests cover the rejection matrix on the transaction path only.

## Known limitations to state openly

- PlantVillage images are lab photos on plain backgrounds, so field accuracy drops. Saying
  this is a strength in the defence, not a weakness.
- In Flow B, a dealer holding the farmer's phone could transact alone. This is accepted and
  named as a limitation rather than patched with biometrics that cannot be tested.
- Settlement runs against a mock CBS, not a real core banking system.

## Working style

- **Build nothing until DIU says "start".** Planning happens in the project chat first.
- Apps must tolerate a weak connection: queue requests, show clear pending states. This is
  rural use.
- The proposal deck is at `Project Presentation.pptx`. It still says Spring Boot, which is
  out of date. DIU does not want slide edits for now.
