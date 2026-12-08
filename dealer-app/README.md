# Smart Krishok — Dealer app (Flutter, Android)

The dealer's side of the farmer-to-authorized-dealer transaction. Its main job is
**Flow B, the feature-phone farmer at the counter**:

1. The farmer walks into the shop. The dealer finds them by **phone, NID or card
   number**, or scans the QR code on the card.
2. The dealer builds the order **on the farmer's behalf** from what the farmer may buy
   here (approved under the scheme, in this shop's stock, within the season limit).
3. **Place order** runs rule checks 1–7 on the backend. A rejection shows the reason and
   the full check trace.
4. A **one-time password goes to the farmer's own phone** (never the dealer's). The farmer
   reads it out and the dealer types it in.
5. **Confirm payment** runs checks 1–8 and settles through the mock bank. The receipt shows
   the transaction and the farmer's new balance; the farmer gets an SMS receipt.
6. **Goods handed over** marks the order fulfilled.

It also has: incoming orders from smartphone farmers (hand over once paid), stock
management, restock alerts (orders rejected for lack of stock), and today's settlement.

The app holds **no business rules**. Everything is decided by the FastAPI backend
(`backend/API.md`). The app shows the backend's own rejection message, because the
reasons are the point of the system.

---

## 1. Get the APK

### Option A — download the APK built by GitHub (no tools needed)

Every push that touches `dealer-app/` is built by
[`.github/workflows/dealer-app.yml`](../.github/workflows/dealer-app.yml): analyze,
all tests, then `flutter build apk --debug`.

1. On GitHub open **Actions → dealer-app** and click the latest green run.
2. Under **Artifacts** download **smart-krishok-dealer-debug-apk** (a .zip).
3. Unzip it. Inside is `smart-krishok-dealer-debug.apk`.

### Option B — build it on the laptop

Needs Flutter (stable 3.50.2 was used; any stable ≥ 3.41 should work) with the Android
SDK, and JDK 17 or newer. Check with `flutter doctor`.

```bash
cd dealer-app
flutter pub get
flutter build apk --debug
# -> build/app/outputs/flutter-apk/app-debug.apk
```

## 2. Install on the Android phone

- **With a USB cable:** turn on *Developer options → USB debugging* on the phone, plug it
  in, then `adb install -r build/app/outputs/flutter-apk/app-debug.apk`
  (or `flutter install` from `dealer-app/`).
- **Without a cable:** copy the `.apk` to the phone (USB file transfer, Google Drive,
  Bluetooth), open it in the phone's Files app, and allow *Install unknown apps* for the
  Files app when asked.

The app is called **SK Dealer**. It is a debug build, so Android may warn that it is from
an unknown developer — that is expected.

## 3. First run: point it at the laptop

The backend runs on the presenter's laptop (`docker compose up` at the repo root). Phone
and laptop must be on **the same Wi-Fi**.

1. Find the laptop's Wi-Fi IP address:
   - Windows: `ipconfig` → *Wireless LAN adapter Wi-Fi → IPv4 Address*
   - macOS: `ipconfig getifaddr en0`
   - Linux: `hostname -I`
2. On the phone the app opens on **Server address**. Type the IP, e.g. `192.168.0.105`
   (port 8000 is added for you) and tap **Test connection and save**.
3. If it cannot connect: check the phone is on the same Wi-Fi (not mobile data), open
   `http://<laptop-ip>:8000/health` in the phone's browser, and on Windows allow port 8000
   through the firewall (or allow Docker/Python when Windows asks).

The address can be changed later from the ⚙ icon on the sign-in or home screen.

## 4. Demo logins (seeded data)

| Phone | Password | Who |
|---|---|---|
| `01711000001` | `dealer123` | **Karim Krishi Bitan**, Savar — authorized. Use this one. |
| `01711000002` | `dealer123` | Rahima Sar O Beej Ghar, Savar — authorized |
| `01711000003` | `dealer123` | Jalal Traders, Savar — **pending**, every sale is rejected |
| `01711000004` | `dealer123` | Dhamrai Krishi Seba, Dhamrai — other zone |

Farmers to look up at the counter (as Karim, Savar):

| Look up | Farmer | Shows |
|---|---|---|
| `01911000002` | Morium Akter, Savar, feature phone | **The happy path** |
| `01911000004` | Sufia Khatun, Savar, feature phone | Another happy path |
| `01911000006` | Nasima Begum, **Dhamrai** | Out-of-zone rejection (check 3) |
| `01811000020` | Sirajul Haque, Savar, **suspended** | Farmer-inactive rejection (check 1) |

## 5. Demo script

**Flow B, happy path** (Karim, farmer `01911000002`):
Sell to a farmer → type `01911000002` → Find → tap Morium → **+** on Urea → Place order →
the OTP goes to Morium's phone → type the code → Confirm payment → **PAID** receipt →
Goods handed over.

**Where is the OTP?** The demo has no SMS gateway: SMS are printed in the backend log
(`docker compose logs -f backend`) and stored in the outbox. Two shortcuts so the demo
never stalls:

- **Long-press the blue "OTP sent to the farmer's phone" card** — the app fetches the code
  from the backend's demo-only debug outbox and fills it in.
- Or ⚙ → **Demo mode** on → a *Fetch demo OTP* button appears on the OTP screen.

Both use `GET /debug/sms`, which only exists while the backend runs with
`DEBUG_ENDPOINTS=true` (the docker-compose default). Never enable it in real use.

**Rejections to show:**

| Do this | Rejected at | Code |
|---|---|---|
| Type a wrong OTP | 8 | `OTP_INVALID` — "2 attempts left"; order stays payable |
| Wrong OTP three times | 8 | `OTP_LOCKED` — order rejected |
| Order **MoP** (Karim has 0) | 6 | `OUT_OF_STOCK` — and a **restock alert** appears on the home screen |
| Order 4 bags of Urea | 5 | `SEASON_LIMIT_EXCEEDED` |
| Look up `01911000006` and order anything | 3 | `DEALER_OUT_OF_ZONE` — the app warns in red, the backend refuses and logs it |
| Sign in as Jalal Traders (`01711000003`) and sell | 2 | `DEALER_NOT_AUTHORIZED` |

Each rejection screen shows the backend's message and the 8-check trace (pass / fail /
skipped). Every rejection is in the audit log and the farmer gets an SMS.

**Bank result unknown** (optional, shows the payment is never ambiguous): before confirming
a payment, run on the laptop

```bash
curl -X POST http://localhost:8001/admin/faults -H 'content-type: application/json' \
  -d '{"mode": "unknown_after_commit", "operations": ["debit"], "remaining": 1}'
```

The app shows **Waiting for the bank to confirm — do NOT pay again**, checks every few
seconds, and switches to the receipt when reconciliation completes (within ~30 s).

## 6. Weak connections

Rural shops have poor signal, so the app never leaves a payment ambiguous:

- Each payment attempt has one **Idempotency-Key**, reused on every retry. A retry after a
  dropped connection can never charge the farmer twice — the backend replays the first
  result.
- If no answer arrives, the screen says **Payment result not known yet**, locks the OTP
  box, and offers *Retry the same payment* or *Check order status*. The back button is
  blocked until the outcome is known.
- The attempt is saved on the phone. If the app is closed mid-payment, the home screen
  shows **Payment not confirmed** for that order until it is checked.
- Reads (lists, stock) retry automatically. Sending an OTP is never retried automatically,
  because each request sends a new SMS.
- Order creation also carries an Idempotency-Key, so a retried *Place order* returns the
  same order instead of creating a second one.

## 7. Tests

```bash
cd dealer-app
flutter test                      # unit + widget tests, no backend needed
flutter analyze
```

- `test/api_client_test.dart` — error envelope and rule-check trace, auth, idempotency
  keys reused across retries, OTP request never auto-retried, exact money parsing.
- `test/sell_flow_test.dart` — Flow B widget tests: happy path to receipt, wrong OTP,
  OTP lock, dropped connection mid-payment, bank-pending polling, out-of-stock and
  out-of-zone rejections, demo OTP shortcut, back button blocked while unresolved.
- `test/shop_screens_test.dart` — first-run server address, sign-in, expired session,
  stock, incoming orders, restock alerts, daily settlement arithmetic.

**End-to-end against a running backend** (uses the app's own API client; changes demo
data, so reseed afterwards with `docker compose exec backend python -m app.seed --reset`):

```bash
dart run tool/smoke_flow_b.dart http://localhost:8000
```

## Code map

```
lib/
  api/money.dart          exact money: decimal strings <-> integer paisa (never double)
  api/models.dart         typed backend JSON
  api/api_client.dart     HTTP, error envelope, retries, idempotency keys
  state/                  session, server address, unresolved payments (shared_preferences)
  screens/sell/           Flow B: lookup, QR scan, order builder, OTP, payment check, receipt
  screens/                home, login, server address, orders, stock, restock, summary
```

## Known limitations

- In Flow B a dealer holding the farmer's phone could transact alone. This is accepted
  and named as a limitation (see `CLAUDE.md`).
- The QR scanner accepts any code whose text is a phone, NID or card number (or
  `card=…`/`phone=…`/`nid=…`). The demo cards' QR format is not fixed by the backend.
- Debug build, cleartext HTTP to a laptop on local Wi-Fi. Not for production.
