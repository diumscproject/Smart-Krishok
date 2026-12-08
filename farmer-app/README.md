# Smart Krishok: farmer app (Flutter, Android)

The farmer's (krishok's) side of Flow A: log in, see the subsidy card balance, browse
**only authorized dealers in his own zone**, order approved products, confirm with the
one-time code sent to his own phone, and get a receipt. Also: order and card history,
SMS messages, the leaf doctor (crop disease photo → remedy → approved products from a dealer in
his zone) and weather alerts.

The app is a thin client. Every rule (zone, authorization, approved products, season limit,
stock, balance, OTP) is enforced by the FastAPI backend; the app shows the backend's own
reason when something is refused, with the rule-check trace.

## 1. Get the APK

**Ready-made (recommended).** Every push that touches `farmer-app/` runs the
`farmer-app` GitHub Actions workflow, which runs the tests and builds a debug APK.
On GitHub: **Actions → farmer-app → the latest green run → Artifacts →
`smart-krishok-farmer-debug-apk`**. Unzip it to get `smart-krishok-farmer-debug.apk`.

**Or build it yourself** (needs Flutter 3.50.x and the Android SDK, e.g. from Android Studio):

```bash
cd farmer-app
flutter pub get
flutter build apk --debug
# → build/app/outputs/flutter-apk/app-debug.apk
```

## 2. Install on the phone

1. Copy the APK to the phone (USB, Google Drive, or `adb install -r app-debug.apk`).
2. Open it on the phone. Android asks to allow installs from this source: allow it.
3. The app appears as **Smart Krishok**.

## 3. Point it at the laptop

The phones and the laptop must be on the **same Wi-Fi**.

1. On the laptop, start the system from the repo root: `docker compose up --build`.
2. Find the laptop's Wi-Fi IP address:
   - Windows: `ipconfig` → "Wireless LAN adapter Wi-Fi" → IPv4 Address (e.g. `192.168.0.105`)
   - macOS: `ipconfig getifaddr en0`
   - Linux: `hostname -I`
3. Open the app. On first run it asks for the server address. Type the IP, e.g.
   `192.168.0.105` (port 8000 is added automatically), tap **Test connection**, then **Save**.
4. To change it later: the gear icon (top right) → Settings.

The AI service (leaf doctor, weather) is assumed to be on the same IP at port 8002. If it
runs elsewhere, fill in "AI service address" in Settings.

If **Test connection** fails: check both devices are on the same Wi-Fi, the laptop firewall
allows ports 8000 and 8002 (Windows: allow Docker/Python on *Private* networks), and
`http://<ip>:8000/health` opens in the phone's browser.

## 4. Demo logins (seeded data)

| Phone | Password | Who |
|---|---|---|
| `01811000001` | `farmer123` | Rafiqul Islam, Savar, smartphone farmer |
| `01811000020` | `farmer123` | Sirajul Haque: **suspended**, login is refused |

Feature-phone farmers (`019…`) do not use this app: the dealer buys on their behalf (Flow B)
and they receive the code by SMS.

## 5. Demo mode and the one-time code

There is no real SMS gateway in the demo; SMS go to the backend log and outbox. **Demo mode**
(Settings, on by default) adds a button on the code screen, **"Demo: fill code from server SMS
log"**, which reads the latest code from `GET /debug/otp/latest`. Turn it off to type the code
by hand (read it from `docker compose logs backend`).

Demo mode also lets the + button go past the season limit, so the presenter can show the
rule engine refusing the order live. Normal mode stops at the limit.

## 6. What to show

- **Zone restriction**: "Buy farm inputs" opens with a banner naming the farmer's zone; only
  authorized dealers in that zone are listed.
- **Happy path**: dealer → add Urea → Review order → Place order → code is sent to the
  farmer's own phone → fill code → Pay → receipt with transaction number and new balance.
- **Refusals** (each shows the reason, the reason code and the 8-check trace):
  - Out of stock: add a product the dealer has 0 of → "Order refused", rule 6. The dealer gets
    a restock alert.
  - Season limit (demo mode): add more than "season limit left" → rule 5.
  - Balance: order more than the balance → rule 7.
  - Wrong code: enter a wrong code → "(2 tries left)"; three wrong codes lock the order.
- **Weak connection**: requests retry automatically with an orange "retrying" banner. A
  payment whose reply is lost is never shown as paid or failed by guesswork: the screen says
  "Not confirmed yet" and **Check again** reads the true state. The same idempotency key is
  reused on every retry (kept on the phone), so the card is never debited twice. A payment
  the bank has not confirmed shows "Waiting for bank confirmation, do NOT pay again" and
  updates itself when the backend reconciles.
- **Leaf doctor**: take or pick a leaf photo → disease, confidence, remedy, and the approved
  products for it in stock at dealers in the farmer's zone; tap a dealer to start the order.
- **Weather alerts**: forecast threshold alerts for the zone (demo scenarios selectable in
  demo mode) plus the weather SMS already sent.

## 7. Tests

```bash
cd farmer-app
flutter test                 # 45 unit + widget tests, no server needed
```

- `test/money_test.dart`: money is exact (paisa from the backend's strings, never doubles).
- `test/api_client_test.dart`: server address handling, the error envelope (rule rejection
  with trace, OTP attempts, FastAPI `detail`, non-JSON), retries on dropped connections,
  idempotent order and payment retries, the AI upload and weather shapes.
- `test/payment_controller_test.dart`: paid / pending / wrong code / lockout / lost reply /
  network down / already paid, and that one key is used per payment.
- `test/order_flow_test.dart`: widget tests of the whole purchase on a 360 dp phone: first-run
  server setup, Flow A to the receipt, wrong code, lockout, rule-engine refusal, lost
  connection, bank pending then reconciled.
- `test/live_backend_test.dart`: the same client against a **real** running backend (skipped
  unless `LIVE_BACKEND` is set):

  ```bash
  LIVE_BACKEND=http://localhost:8000 flutter test test/live_backend_test.dart
  ```

## Layout

```
lib/
  api/money.dart            exact money (paisa), formatting
  api/models.dart           typed views over the API JSON
  api/api_client.dart       HTTP client, error envelope, retries, AI service calls
  state/payment_controller  safe payment: one persisted idempotency key per order
  state/app_state.dart      server address, login, profile, demo mode
  screens/                  login, home, dealers, catalogue, review, OTP, result, history,
                            leaf doctor, weather, messages, settings
  ui/                       theme, banners, error panel, rule-check trace
```
