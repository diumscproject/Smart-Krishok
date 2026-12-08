// Widget tests for Flow B: a feature-phone farmer at the counter.
// The dealer finds the farmer, builds the order, the farmer's OTP confirms it.

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:smart_krishok_dealer/api/api_client.dart';
import 'package:smart_krishok_dealer/api/models.dart';
import 'package:smart_krishok_dealer/app.dart';
import 'package:smart_krishok_dealer/state/app_state.dart';
import 'package:smart_krishok_dealer/state/settings_store.dart';

import 'support/fake_backend.dart';

late FakeBackend be;
late AppState state;

Future<void> startSignedIn(WidgetTester tester, {bool demoMode = false}) async {
  tester.view.physicalSize = const Size(1200, 2600);
  tester.view.devicePixelRatio = 2.0;
  addTearDown(tester.view.reset);
  SharedPreferences.setMockInitialValues({
    'base_url': 'http://192.168.0.10:8000',
    'token': 'tok',
    'demo_mode': demoMode,
  });
  final store = await SettingsStore.load();
  final api = ApiClient(
    baseUrl: store.baseUrl!,
    httpClient: be.client,
    retryDelays: const [Duration.zero, Duration.zero],
  );
  state = AppState(store: store, api: api)..dealer = Dealer.fromJson(dealerJson());
  await tester.pumpWidget(DealerApp(state: state, restoreOnStart: false));
  await tester.pumpAndSettle();
}

/// Home -> Sell -> look up the farmer -> pick him.
Future<void> openOrderFor(WidgetTester tester, String query) async {
  await tester.tap(find.byKey(const Key('tile-sell')));
  await tester.pumpAndSettle();
  await tester.enterText(find.byKey(const Key('lookup-field')), query);
  await tester.tap(find.byKey(const Key('lookup-search')));
  await tester.pumpAndSettle();
}

Future<void> tapKey(WidgetTester tester, String key) async {
  final f = find.byKey(Key(key));
  await tester.ensureVisible(f);
  await tester.pumpAndSettle();
  await tester.tap(f);
  await tester.pumpAndSettle();
}

void baseRoutes() {
  be.json('GET /dealer/restock-alerts', []);
  be.json('GET /dealer/orders', []);
  be.json('GET /dealer/farmers/lookup', [farmerMatchJson()]);
  be.json('GET /dealer/farmers/2/catalogue', catalogueJson());
}

/// Builds a 2 x Urea order and lands on the OTP screen with the OTP sent.
Future<void> reachOtpScreen(WidgetTester tester) async {
  be.json('POST /orders', orderJson(qty: 2), status: 201);
  be.json('POST /orders/12/otp', otpIssuedJson());
  await openOrderFor(tester, '01911000002');
  await tapKey(tester, 'farmer-2');
  await tapKey(tester, 'plus-1');
  await tapKey(tester, 'plus-1');
  expect(find.text('Tk 2,700.00'), findsOneWidget);
  await tapKey(tester, 'place-order');
  expect(find.text('Farmer\'s OTP'), findsOneWidget);
}

void main() {
  setUp(() {
    be = FakeBackend();
    baseRoutes();
  });

  testWidgets('happy path: lookup, order on behalf, farmer OTP, receipt', (tester) async {
    await startSignedIn(tester);
    expect(find.text('Karim Krishi Bitan'), findsOneWidget);

    await openOrderFor(tester, '01911000002');
    expect(find.text('Morium Akter'), findsOneWidget);
    expect(find.text('Feature phone'), findsOneWidget);
    expect(find.text('In your zone. Tap to start the order.'), findsOneWidget);

    await tapKey(tester, 'farmer-2');
    // Catalogue: price, stock and remaining season limit are shown.
    expect(find.text('Urea'), findsOneWidget);
    expect(find.textContaining('Season limit: 2 of 3 left'), findsOneWidget);
    expect(find.byKey(const Key('place-order')), findsOneWidget);

    be.json('POST /orders', orderJson(qty: 2), status: 201);
    be.json('POST /orders/12/otp', otpIssuedJson());
    be.json('POST /orders/12/pay', paymentJson());

    await tapKey(tester, 'plus-1');
    await tapKey(tester, 'plus-1');
    expect(find.byKey(const Key('order-total')), findsOneWidget);
    expect(find.text('Tk 2,700.00'), findsOneWidget);
    await tapKey(tester, 'place-order');

    // Order went to the backend on the farmer's behalf, with an idempotency key.
    final create = be.calls('POST /orders').single;
    expect(create.json, {
      'farmer_id': 2,
      'items': [
        {'product_id': 1, 'quantity': 2}
      ],
    });
    expect(create.idempotencyKey, isNotNull);

    // OTP is requested automatically and goes to the FARMER's phone.
    expect(be.calls('POST /orders/12/otp'), hasLength(1));
    expect(find.text('OTP sent to the farmer\'s phone 019*****002'), findsOneWidget);
    expect(find.text('Expires in 3:00'), findsOneWidget);

    await tester.enterText(find.byKey(const Key('otp-field')), '483920');
    await tapKey(tester, 'confirm-payment');

    final pay = be.calls('POST /orders/12/pay').single;
    expect(pay.json, {'otp': '483920'});
    expect(pay.idempotencyKey, isNotNull);
    expect(pay.idempotencyKey!.length, greaterThanOrEqualTo(8));

    // Receipt.
    expect(find.text('PAID'), findsOneWidget);
    expect(find.text('TXN-261208125431-CFECAB'), findsOneWidget);
    expect(find.text('Tk 2,300.00'), findsOneWidget); // farmer's balance after
    expect(find.textContaining('SMS receipt'), findsOneWidget);
    // Nothing left marked as unresolved.
    expect(state.store.unresolvedPayments, isEmpty);

    // Hand over the goods.
    be.json('POST /orders/12/fulfil', orderJson(status: 'FULFILLED', transaction: txnJson()));
    await tapKey(tester, 'fulfil');
    expect(find.text('PAID · GOODS HANDED OVER'), findsOneWidget);

    await tapKey(tester, 'receipt-done');
    expect(find.byKey(const Key('tile-sell')), findsOneWidget);
  });

  testWidgets('wrong OTP: stays on the screen, shows attempts left, next try uses a new key', (tester) async {
    await startSignedIn(tester);
    await reachOtpScreen(tester);

    be.error('POST /orders/12/pay', 422, 'OTP_INVALID', 'Wrong OTP', {
      'check': 8,
      'check_name': 'OTP_VALID',
      'attempts_remaining': 2,
      'order_status': 'PENDING_PAYMENT',
    });
    be.json('POST /orders/12/pay', paymentJson());

    await tester.enterText(find.byKey(const Key('otp-field')), '111111');
    await tapKey(tester, 'confirm-payment');

    expect(find.text('Wrong code. 2 attempts left before the order is locked.'), findsOneWidget);
    expect(find.text('Farmer\'s OTP'), findsOneWidget);
    expect(find.text('PAID'), findsNothing);
    expect(state.store.unresolvedPayments, isEmpty);

    await tester.enterText(find.byKey(const Key('otp-field')), '483920');
    await tapKey(tester, 'confirm-payment');
    expect(find.text('PAID'), findsOneWidget);

    final keys = be.calls('POST /orders/12/pay').map((r) => r.idempotencyKey).toList();
    expect(keys, hasLength(2));
    expect(keys[0], isNot(keys[1]));
  });

  testWidgets('OTP locked after 3 wrong codes: order rejected, reason shown', (tester) async {
    await startSignedIn(tester);
    await reachOtpScreen(tester);
    be.error('POST /orders/12/pay', 422, 'OTP_LOCKED', 'Wrong OTP entered 3 times; OTP locked',
        {'check': 8, 'check_name': 'OTP_VALID', 'attempts_remaining': 0, 'order_status': 'REJECTED'});

    await tester.enterText(find.byKey(const Key('otp-field')), '999999');
    await tapKey(tester, 'confirm-payment');

    expect(find.text('Payment rejected'), findsOneWidget);
    expect(find.text('Wrong OTP entered 3 times; OTP locked'), findsOneWidget);
    expect(find.textContaining('Code: OTP_LOCKED'), findsOneWidget);
  });

  testWidgets('connection drops during payment: result shown as unknown, retry reuses the same key',
      (tester) async {
    await startSignedIn(tester);
    await reachOtpScreen(tester);

    // First attempt: the request and its two automatic retries all fail.
    be.networkFailure('POST /orders/12/pay');
    be.networkFailure('POST /orders/12/pay');
    be.networkFailure('POST /orders/12/pay');
    // Manual retry: the backend replays the payment it already made.
    be.json('POST /orders/12/pay', paymentJson(), headers: {'idempotent-replay': 'true'});

    await tester.enterText(find.byKey(const Key('otp-field')), '483920');
    await tapKey(tester, 'confirm-payment');

    expect(find.byKey(const Key('payment-unknown')), findsOneWidget);
    expect(find.text('Payment result not known yet'), findsOneWidget);
    expect(find.text('PAID'), findsNothing);
    // The OTP box is locked so nobody starts a second payment.
    expect(tester.widget<TextField>(find.byKey(const Key('otp-field'))).enabled, isFalse);
    // Remembered on the phone in case the app is closed now.
    expect(state.store.unresolvedPayments.single.orderId, 12);

    await tapKey(tester, 'retry-same-payment');
    expect(find.text('PAID'), findsOneWidget);

    final keys = be.calls('POST /orders/12/pay').map((r) => r.idempotencyKey).toSet();
    expect(be.calls('POST /orders/12/pay'), hasLength(4));
    expect(keys, hasLength(1), reason: 'every retry of one payment must carry the same Idempotency-Key');
    expect(state.store.unresolvedPayments, isEmpty);
  });

  testWidgets('bank result unknown (202 PENDING): never offers to pay again, polls until PAID', (tester) async {
    await startSignedIn(tester);
    await reachOtpScreen(tester);

    be.json('POST /orders/12/pay', paymentJson(result: 'PENDING'), status: 202);
    be.json('GET /orders/12', orderJson(status: 'PENDING_RECONCILIATION'));
    be.json('GET /orders/12', orderJson(status: 'PAID', transaction: txnJson()));

    await tester.enterText(find.byKey(const Key('otp-field')), '483920');
    await tapKey(tester, 'confirm-payment');

    expect(find.byKey(const Key('status-pending')), findsOneWidget);
    expect(find.textContaining('Do NOT pay again'), findsOneWidget);
    expect(find.byKey(const Key('confirm-payment')), findsNothing);

    await tester.pump(const Duration(seconds: 6));
    await tester.pumpAndSettle();
    expect(find.text('PAID'), findsOneWidget);
    expect(be.calls('POST /orders/12/pay'), hasLength(1));
  });

  testWidgets('out-of-stock order is rejected with the reason and the rule trace', (tester) async {
    await startSignedIn(tester);
    be.error(
      'POST /orders',
      422,
      'OUT_OF_STOCK',
      'Karim Krishi Bitan does not have enough stock: Mancozeb 80 WP need 1 have 0',
      {
        ...rejectionExtra(check: 6, checkName: 'DEALER_HAS_STOCK', code: 'OUT_OF_STOCK'),
        'out_of_stock': [
          {'product_id': 12, 'need': 1, 'have': 0}
        ],
      },
    );
    await openOrderFor(tester, '01911000002');
    await tapKey(tester, 'farmer-2');
    await tapKey(tester, 'plus-12');
    // The app warns but does not block: the backend decides and logs.
    expect(find.textContaining('Only 0 in stock'), findsOneWidget);
    await tapKey(tester, 'place-order');

    expect(find.text('Order rejected'), findsOneWidget);
    expect(find.text('Karim Krishi Bitan does not have enough stock: Mancozeb 80 WP need 1 have 0'), findsOneWidget);
    expect(find.text('6. DEALER HAS STOCK'), findsOneWidget);
    expect(find.text('FAIL'), findsOneWidget);
    expect(find.text('PASS'), findsNWidgets(5));
    expect(find.textContaining('restock alert has been sent'), findsOneWidget);
    expect(find.textContaining('No money was taken'), findsOneWidget);
    // No OTP was ever requested.
    expect(be.calls('POST /orders/12/otp'), isEmpty);
  });

  testWidgets('farmer from another zone: flagged red, and the backend rejection is shown', (tester) async {
    await startSignedIn(tester);
    be.clear('GET /dealer/farmers/lookup');
    be.json('GET /dealer/farmers/lookup', [farmerMatchJson(id: 6, inZone: false)]);
    be.error('GET /dealer/farmers/6/catalogue', 403, 'DEALER_OUT_OF_ZONE', 'This farmer is registered in another zone');
    be.json('GET /dealer/stock', stockJson());
    be.error(
      'POST /orders',
      422,
      'DEALER_OUT_OF_ZONE',
      "Dealer is in zone Savar; farmer is registered in zone Dhamrai. Purchases are allowed only from dealers in the farmer's own zone.",
      rejectionExtra(check: 3, checkName: 'DEALER_IN_FARMER_ZONE', code: 'DEALER_OUT_OF_ZONE'),
    );

    await openOrderFor(tester, '01911000006');
    expect(find.textContaining('Registered in another zone'), findsOneWidget);
    await tapKey(tester, 'farmer-6');
    expect(find.byKey(const Key('other-zone-banner')), findsOneWidget);
    await tapKey(tester, 'plus-1');
    await tapKey(tester, 'place-order');

    expect(find.text('Order rejected'), findsOneWidget);
    expect(find.textContaining('Purchases are allowed only from dealers in the farmer\'s own zone'), findsOneWidget);
    expect(find.text('3. DEALER IN FARMER ZONE'), findsOneWidget);
  });

  testWidgets('demo shortcut: long-press the OTP card fills the code from the debug outbox', (tester) async {
    await startSignedIn(tester);
    await reachOtpScreen(tester);
    be.json('GET /debug/sms', [
      {
        'id': 88, 'recipient_type': 'FARMER', 'recipient_id': 2, 'phone': '01911000002', 'channel': 'SMS',
        'kind': 'OTP', 'message': 'Smart Krishok OTP 483920. Pay BDT 2700.00 to Karim Krishi Bitan',
        'status': 'SENT', 'is_read': false, 'related_order_id': 12, 'created_at': '2026-12-08T12:54:00Z',
      },
    ]);
    expect(find.byKey(const Key('demo-otp')), findsNothing); // demo mode is off by default
    await tester.longPress(find.byKey(const Key('otp-sent-card')));
    await tester.pumpAndSettle();
    expect(tester.widget<TextField>(find.byKey(const Key('otp-field'))).controller!.text, '483920');
  });

  testWidgets('cannot leave the OTP screen with the back button while a payment is unresolved', (tester) async {
    await startSignedIn(tester);
    await reachOtpScreen(tester);
    be.networkFailure('POST /orders/12/pay');
    await tester.enterText(find.byKey(const Key('otp-field')), '483920');
    await tapKey(tester, 'confirm-payment');
    expect(find.byKey(const Key('payment-unknown')), findsOneWidget);

    final popped = await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    expect(popped, isTrue); // handled (blocked) by the screen, not by the system
    expect(find.byKey(const Key('payment-unknown')), findsOneWidget);
  });

  testWidgets('lookup with too few characters is refused before any request', (tester) async {
    await startSignedIn(tester);
    await openOrderFor(tester, '019');
    expect(find.textContaining('at least 4 characters'), findsOneWidget);
    expect(be.calls('GET /dealer/farmers/lookup'), isEmpty);
  });

  testWidgets('OTP field accepts digits only', (tester) async {
    await startSignedIn(tester);
    await reachOtpScreen(tester);
    await tester.enterText(find.byKey(const Key('otp-field')), '48a39-20');
    await tester.pump();
    expect(tester.widget<TextField>(find.byKey(const Key('otp-field'))).controller!.text, '483920');
    expect(
      tester.widget<TextField>(find.byKey(const Key('otp-field'))).inputFormatters,
      contains(isA<FilteringTextInputFormatter>()),
    );
  });
}
