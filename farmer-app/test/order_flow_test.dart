// Widget tests of the farmer's purchase path (Flow A) against the in-memory fake backend:
// login → balance → zone-restricted dealers → catalogue → order → OTP → pay → receipt,
// plus the rejection and weak-connection cases.
import 'package:farmer_app/api/api_client.dart';
import 'package:farmer_app/main.dart';
import 'package:farmer_app/state/app_state.dart';
import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'support/fake_backend.dart';

late FakeBackend be;

Future<AppState> makeState(WidgetTester tester, {bool withServer = true}) async {
  SharedPreferences.setMockInitialValues({if (withServer) 'server_url': 'http://10.0.0.5:8000'});
  be = FakeBackend();
  final prefs = await SharedPreferences.getInstance();
  final api = ApiClient(
    baseUrl: prefs.getString('server_url') ?? '',
    httpClient: be.client,
    retryDelays: const [Duration.zero, Duration.zero],
  );
  return AppState(prefs: prefs, api: api);
}

Future<void> settle(WidgetTester tester, [int frames = 15]) async {
  for (var i = 0; i < frames; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

/// Lists are built lazily: scroll (up first, then down) until [f] exists.
Future<void> reveal(WidgetTester tester, Finder f) async {
  if (f.evaluate().isNotEmpty) return;
  // The page's vertical list (a TextField has its own horizontal Scrollable).
  final list = find.byWidgetPredicate((w) => w is Scrollable && w.axisDirection == AxisDirection.down).last;
  for (final step in [-150.0, 150.0]) {
    try {
      await tester.scrollUntilVisible(f, step, scrollable: list, maxScrolls: 30);
      return;
    } on StateError {
      // Reached this end of the list without finding it: try the other direction.
    }
  }
}

Future<void> expectKey(WidgetTester tester, String key) async {
  final f = find.byKey(Key(key));
  await reveal(tester, f);
  expect(f, findsOneWidget);
}

Future<void> tapKey(WidgetTester tester, String key) async {
  final f = find.byKey(Key(key));
  await reveal(tester, f);
  await settle(tester, 5); // let any fling from the reveal drags come to rest
  await tester.ensureVisible(f);
  await settle(tester, 3);
  await tester.tap(f);
  await settle(tester);
}

Future<void> login(WidgetTester tester) async {
  await tester.enterText(find.byKey(const Key('phoneField')), '01811000001');
  await tester.enterText(find.byKey(const Key('passwordField')), 'farmer123');
  await tapKey(tester, 'loginButton');
}

/// Logs in, opens the dealer list and the dealer's catalogue, adds [adds] items.
Future<void> goToCatalogue(WidgetTester tester, Map<int, int> adds) async {
  await login(tester);
  await tapKey(tester, 'buyTile');
  await tester.tap(find.text('Karim Krishi Bitan'));
  await settle(tester);
  for (final e in adds.entries) {
    for (var i = 0; i < e.value; i++) {
      await tapKey(tester, 'add-${e.key}');
    }
  }
}

/// Unmount the app so no timer (OTP countdown, polling) outlives the test.
Future<void> tearDownApp(WidgetTester tester) async {
  await tester.pumpWidget(const SizedBox());
  await settle(tester, 2);
}

void main() {
  setUp(() {});

  testWidgets('first run asks for the server address, then shows login', (tester) async {
    tester.view.physicalSize = const Size(1080, 2400);
    tester.view.devicePixelRatio = 3.0; // 360 dp wide: a small Android phone
    addTearDown(tester.view.reset);
    final state = await makeState(tester, withServer: false);
    await tester.pumpWidget(FarmerApp(state: state));
    await settle(tester);

    expect(find.text('Connect to server'), findsOneWidget);
    await tester.enterText(find.byKey(const Key('serverField')), '192.168.0.105');
    await tapKey(tester, 'saveServer');

    expect(find.text('Krishok login'), findsOneWidget);
    expect(state.serverUrl, 'http://192.168.0.105:8000');
    expect(state.prefs.getString('server_url'), 'http://192.168.0.105:8000');
    await tearDownApp(tester);
  });

  testWidgets('Flow A: order, OTP, pay, receipt', (tester) async {
    tester.view.physicalSize = const Size(1080, 2400);
    tester.view.devicePixelRatio = 3.0; // 360 dp wide: a small Android phone
    addTearDown(tester.view.reset);
    final state = await makeState(tester);
    await tester.pumpWidget(FarmerApp(state: state));
    await settle(tester);

    await login(tester);
    expect(find.text('Hello, Rafiqul Islam'), findsOneWidget);
    expect(find.byKey(const Key('balanceText')), findsOneWidget);
    expect(find.text('৳ 5,000.00'), findsOneWidget);

    // Dealers: the zone restriction is stated, not silent.
    await tapKey(tester, 'buyTile');
    expect(find.byKey(const Key('zoneBanner')), findsOneWidget);
    expect(find.textContaining('only authorized dealers in your zone: Savar'), findsOneWidget);
    expect(find.text('AUTHORIZED'), findsOneWidget);

    // Catalogue with stock and season limit.
    await tester.tap(find.text('Karim Krishi Bitan'));
    await settle(tester);
    expect(find.text('In stock: 40'), findsOneWidget);
    expect(find.text('Out of stock'), findsOneWidget);
    expect(find.text('Your season limit left: 4 of 4'), findsOneWidget);
    await tapKey(tester, 'add-1');
    await tapKey(tester, 'add-1');
    expect(find.text('Review order (2) · ৳ 2,700.00'), findsOneWidget);

    // Review and place.
    await tapKey(tester, 'reviewOrder');
    expect(find.byKey(const Key('orderTotal')), findsOneWidget);
    expect(tester.widget<Text>(find.byKey(const Key('orderTotal'))).data, '৳ 2,700.00');
    await tapKey(tester, 'placeOrder');

    // OTP screen: code requested automatically and sent to the farmer's own phone.
    expect(be.calls, contains('POST /orders/12/otp'));
    expect(find.textContaining('sent by SMS to 018*****001'), findsOneWidget);
    expect(find.text('Pay ৳ 2,700.00'), findsOneWidget);

    // Demo shortcut fills the code from the server's SMS log.
    await tapKey(tester, 'fillOtp');
    expect(be.calls, contains('GET /debug/otp/latest'));
    final otpField = find.byKey(const Key('otpField'));
    await reveal(tester, otpField);
    expect(tester.widget<TextField>(otpField).controller!.text, '123456');
    await tapKey(tester, 'payButton');

    // Receipt.
    expect(find.byKey(const Key('paidTitle')), findsOneWidget);
    expect(find.byKey(const Key('receipt')), findsOneWidget);
    expect(find.text('ORD-261208-12'), findsOneWidget);
    expect(find.text('TXN-261208125431-CFECAB'), findsOneWidget);
    expect(find.text('৳ 2,300.00'), findsWidgets); // balance after
    expect(be.payKeys, hasLength(1));
    expect(be.payKeys.single!.length, greaterThanOrEqualTo(8));
    expect(be.balance.toApiString(), '2300.00');
    await tearDownApp(tester);
  });

  testWidgets('wrong OTP shows the backend reason and tries left; right code then pays', (tester) async {
    tester.view.physicalSize = const Size(1080, 2400);
    tester.view.devicePixelRatio = 3.0; // 360 dp wide: a small Android phone
    addTearDown(tester.view.reset);
    final state = await makeState(tester);
    await tester.pumpWidget(FarmerApp(state: state));
    await settle(tester);
    await goToCatalogue(tester, {1: 1});
    await tapKey(tester, 'reviewOrder');
    await tapKey(tester, 'placeOrder');

    await tester.enterText(find.byKey(const Key('otpField')), '000000');
    await tapKey(tester, 'payButton');
    expect(find.byKey(const Key('otpProblem')), findsOneWidget);
    expect(find.text('The one-time password is wrong (2 tries left)'), findsOneWidget);
    expect(find.byKey(const Key('paidTitle')), findsNothing);

    await tester.enterText(find.byKey(const Key('otpField')), '123456');
    await tapKey(tester, 'payButton');
    expect(find.byKey(const Key('paidTitle')), findsOneWidget);
    expect(be.payKeys.toSet(), hasLength(1), reason: 'same idempotency key for the whole payment');
    await tearDownApp(tester);
  });

  testWidgets('three wrong codes lock the order and show the rule trace', (tester) async {
    tester.view.physicalSize = const Size(1080, 2400);
    tester.view.devicePixelRatio = 3.0; // 360 dp wide: a small Android phone
    addTearDown(tester.view.reset);
    final state = await makeState(tester);
    await tester.pumpWidget(FarmerApp(state: state));
    await settle(tester);
    await goToCatalogue(tester, {1: 1});
    await tapKey(tester, 'reviewOrder');
    await tapKey(tester, 'placeOrder');
    for (var i = 0; i < 3; i++) {
      await tester.enterText(find.byKey(const Key('otpField')), '000000');
      await tapKey(tester, 'payButton');
    }
    expect(find.text('Payment refused'), findsOneWidget);
    expect(find.text('Too many wrong codes. This order is locked.'), findsOneWidget);
    expect(find.textContaining('Rule 8 of 8'), findsOneWidget);
    expect(be.balance.toApiString(), '5000.00');
    await tearDownApp(tester);
  });

  testWidgets('order refused by the rule engine shows the reason and which check failed', (tester) async {
    tester.view.physicalSize = const Size(1080, 2400);
    tester.view.devicePixelRatio = 3.0; // 360 dp wide: a small Android phone
    addTearDown(tester.view.reset);
    final state = await makeState(tester);
    await tester.pumpWidget(FarmerApp(state: state));
    await settle(tester);
    // Mancozeb is out of stock at this dealer: the business rule says the order is refused
    // and the dealer gets a restock alert.
    await goToCatalogue(tester, {12: 1});
    expect(find.textContaining('dealer asked to restock'), findsOneWidget);
    await tapKey(tester, 'reviewOrder');
    await tapKey(tester, 'placeOrder');

    expect(find.text('Order refused'), findsOneWidget);
    expect(tester.widget<Text>(find.byKey(const Key('rejectionMessage'))).data,
        'Dealer does not have enough stock: Mancozeb 80 WP');
    expect(find.textContaining('OUT_OF_STOCK'), findsOneWidget);
    expect(find.textContaining('Rule 6 of 8'), findsOneWidget);
    expect(find.text('6. Dealer has stock'), findsOneWidget);
    expect(find.text('FAIL'), findsOneWidget);
    expect(find.text('PASS'), findsNWidgets(5));
    expect(be.calls.where((c) => c.contains('/otp')), isEmpty, reason: 'no OTP for a refused order');
    await tearDownApp(tester);
  });

  testWidgets('connection lost during payment: clear "not confirmed" state, then a safe check', (tester) async {
    tester.view.physicalSize = const Size(1080, 2400);
    tester.view.devicePixelRatio = 3.0; // 360 dp wide: a small Android phone
    addTearDown(tester.view.reset);
    final state = await makeState(tester);
    await tester.pumpWidget(FarmerApp(state: state));
    await settle(tester);
    await goToCatalogue(tester, {1: 1});
    await tapKey(tester, 'reviewOrder');
    await tapKey(tester, 'placeOrder');

    be.failNext['POST /orders/12/pay'] = 3; // the request and both retries are lost
    await tester.enterText(find.byKey(const Key('otpField')), '123456');
    await tapKey(tester, 'payButton');
    expect(find.byKey(const Key('unknownTitle')), findsOneWidget);
    expect(find.textContaining('never be charged twice'), findsOneWidget);
    expect(state.payments.keys.unresolvedOrders(), [12], reason: 'key persisted for the retry');

    // The check reads the order: nothing reached the bank, so it offers to pay.
    await tapKey(tester, 'checkAgain');
    expect(find.text('Not paid'), findsOneWidget);
    expect(be.balance.toApiString(), '5000.00');
    await tearDownApp(tester);
  });

  testWidgets('bank result unknown: PENDING, do not pay again, then reconciled to PAID', (tester) async {
    tester.view.physicalSize = const Size(1080, 2400);
    tester.view.devicePixelRatio = 3.0; // 360 dp wide: a small Android phone
    addTearDown(tester.view.reset);
    final state = await makeState(tester);
    await tester.pumpWidget(FarmerApp(state: state));
    await settle(tester);
    await goToCatalogue(tester, {1: 1});
    await tapKey(tester, 'reviewOrder');
    await tapKey(tester, 'placeOrder');

    be.bankUnknown = true;
    await tester.enterText(find.byKey(const Key('otpField')), '123456');
    await tapKey(tester, 'payButton');
    expect(find.byKey(const Key('pendingTitle')), findsOneWidget);
    expect(find.text('Do NOT pay again. Money is on hold, not lost.'), findsOneWidget);

    // Backend reconciliation completes the payment.
    be.orders[12]!['status'] = 'PAID';
    (be.orders[12]!['transaction'] as Map)['status'] = 'COMPLETED';
    await tapKey(tester, 'checkAgain');
    await expectKey(tester, 'paidTitle');
    expect(state.payments.keys.unresolvedOrders(), isEmpty);
    await tearDownApp(tester);
  });
}
