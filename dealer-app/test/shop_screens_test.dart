// Widget tests for the dealer's shop screens and the first-run setup.

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:smart_krishok_dealer/api/api_client.dart';
import 'package:smart_krishok_dealer/api/models.dart';
import 'package:smart_krishok_dealer/app.dart';
import 'package:smart_krishok_dealer/screens/summary_screen.dart';
import 'package:smart_krishok_dealer/state/app_state.dart';
import 'package:smart_krishok_dealer/state/settings_store.dart';

import 'support/fake_backend.dart';

late FakeBackend be;
late AppState state;

Future<void> start(WidgetTester tester, Map<String, Object> prefs, {Dealer? dealer}) async {
  tester.view.physicalSize = const Size(1200, 2600);
  tester.view.devicePixelRatio = 2.0;
  addTearDown(tester.view.reset);
  SharedPreferences.setMockInitialValues(prefs);
  final store = await SettingsStore.load();
  final api = ApiClient(baseUrl: store.baseUrl ?? '', httpClient: be.client, retryDelays: const [Duration.zero]);
  state = AppState(store: store, api: api)..dealer = dealer;
  await tester.pumpWidget(DealerApp(state: state, restoreOnStart: false));
  await tester.pumpAndSettle();
}

Future<void> tapKey(WidgetTester tester, String key) async {
  final f = find.byKey(Key(key));
  await tester.ensureVisible(f);
  await tester.pumpAndSettle();
  await tester.tap(f);
  await tester.pumpAndSettle();
}

void main() {
  setUp(() {
    be = FakeBackend();
    be.json('GET /dealer/restock-alerts', []);
    be.json('GET /dealer/orders', []);
  });

  testWidgets('first run asks for the laptop address, then sign-in works', (tester) async {
    await start(tester, {});
    expect(find.byKey(const Key('server-field')), findsOneWidget);

    be.json('GET /health', {'status': 'ok', 'database': true, 'cbs': true});
    await tester.enterText(find.byKey(const Key('server-field')), '192.168.0.105');
    await tapKey(tester, 'server-save');
    expect(state.store.baseUrl, 'http://192.168.0.105:8000');
    expect(be.requests.single.path, '/health');

    // Now the login screen.
    expect(find.text('Dealer sign in'), findsOneWidget);
    expect(find.text('Server: http://192.168.0.105:8000'), findsOneWidget);
    be.json('POST /auth/login', {
      'access_token': 'abc', 'token_type': 'bearer', 'role': 'dealer', 'user_id': 5, 'dealer_id': 1,
      'full_name': 'Abdul Karim',
    });
    be.json('GET /dealer/me', dealerJson());
    await tester.enterText(find.byKey(const Key('login-phone')), '01711000001');
    await tester.enterText(find.byKey(const Key('login-password')), 'dealer123');
    await tapKey(tester, 'login-submit');

    expect(find.text('Karim Krishi Bitan'), findsOneWidget);
    expect(find.textContaining('Zone: Savar'), findsOneWidget);
    expect(state.store.token, 'abc');
  });

  testWidgets('wrong password shows the backend message', (tester) async {
    await start(tester, {'base_url': 'http://192.168.0.10:8000'});
    be.error('POST /auth/login', 401, 'INVALID_CREDENTIALS', 'Wrong phone number or password');
    await tester.enterText(find.byKey(const Key('login-phone')), '01711000001');
    await tester.enterText(find.byKey(const Key('login-password')), 'nope');
    await tapKey(tester, 'login-submit');
    expect(find.text('Wrong phone number or password'), findsOneWidget);
    expect(find.text('Dealer sign in'), findsOneWidget);
  });

  testWidgets('unreachable server is reported plainly and can be saved anyway', (tester) async {
    await start(tester, {});
    be.networkFailure('GET /health');
    await tester.enterText(find.byKey(const Key('server-field')), '10.0.0.9');
    await tapKey(tester, 'server-save');
    expect(find.text('No connection'), findsOneWidget);
    expect(state.store.baseUrl, isNull);
    await tester.tap(find.text('Save this address anyway'));
    await tester.pumpAndSettle();
    expect(state.store.baseUrl, 'http://10.0.0.9:8000');
  });

  testWidgets('an expired session returns to the sign-in screen', (tester) async {
    await start(tester, {'base_url': 'http://192.168.0.10:8000', 'token': 'old'},
        dealer: Dealer.fromJson(dealerJson()));
    state.api.token = 'old';
    be.error('GET /dealer/stock', 401, 'TOKEN_EXPIRED', 'Token expired');
    await tapKey(tester, 'tile-stock');
    await tester.pumpAndSettle();
    expect(find.text('Dealer sign in'), findsOneWidget);
    expect(find.text('Your session has ended. Please sign in again.'), findsOneWidget);
  });

  testWidgets('stock: shows quantities, OUT in red, and saves an absolute quantity', (tester) async {
    await start(tester, {'base_url': 'http://192.168.0.10:8000', 'token': 't'}, dealer: Dealer.fromJson(dealerJson()));
    state.api.token = 't';
    be.json('GET /dealer/stock', stockJson());
    be.json('PUT /dealer/stock/3', {...stockJson()[1], 'quantity': 25});
    await tapKey(tester, 'tile-stock');
    expect(find.text('MoP (Muriate of Potash)'), findsOneWidget);
    expect(find.text('OUT'), findsOneWidget);

    await tapKey(tester, 'stock-3');
    await tester.enterText(find.byKey(const Key('stock-qty-field')), '25');
    await tapKey(tester, 'stock-save');
    expect(be.calls('PUT /dealer/stock/3').single.json, {'quantity': 25});
    expect(find.textContaining('stock set to 25'), findsOneWidget);
  });

  testWidgets('incoming orders: a paid farmer-app order can be marked handed over', (tester) async {
    be.clear('GET /dealer/orders');
    be.json('GET /dealer/orders', [orderJson(status: 'PAID', channel: 'FARMER_APP', transaction: txnJson())]);
    await start(tester, {'base_url': 'http://192.168.0.10:8000', 'token': 't'}, dealer: Dealer.fromJson(dealerJson()));
    state.api.token = 't';
    expect(find.text('1 to hand over'), findsOneWidget); // badge on the home screen

    await tapKey(tester, 'tile-orders');
    expect(find.text('Morium Akter · Tk 2,700.00'), findsOneWidget);
    expect(find.textContaining('Farmer app'), findsOneWidget);
    await tester.tap(find.text('Morium Akter · Tk 2,700.00'));
    await tester.pumpAndSettle();

    be.json('POST /orders/12/fulfil', orderJson(status: 'FULFILLED', channel: 'FARMER_APP', transaction: txnJson()));
    await tapKey(tester, 'detail-fulfil');
    expect(be.calls('POST /orders/12/fulfil'), hasLength(1));
    expect(find.text('Marked as handed over'), findsOneWidget);
    expect(find.text('FULFILLED'), findsOneWidget);
  });

  testWidgets('restock alerts are listed with the backend message', (tester) async {
    be.clear('GET /dealer/restock-alerts');
    be.json('GET /dealer/restock-alerts', [
      {
        'id': 51, 'recipient_type': 'DEALER', 'recipient_id': 1, 'phone': '01711000001', 'channel': 'SMS',
        'kind': 'RESTOCK',
        'message': 'Smart Krishok RESTOCK: order ORD-261208-CF209D rejected, out of stock: MoP need 1 have 0.',
        'status': 'SENT', 'is_read': false, 'related_order_id': 10, 'created_at': '2026-12-08T13:00:23Z',
      }
    ]);
    await start(tester, {'base_url': 'http://192.168.0.10:8000', 'token': 't'}, dealer: Dealer.fromJson(dealerJson()));
    state.api.token = 't';
    expect(find.text('1 new'), findsOneWidget);
    await tapKey(tester, 'tile-restock');
    expect(find.textContaining('out of stock: MoP need 1 have 0'), findsOneWidget);
  });

  testWidgets('an unauthorized shop is warned on the home screen', (tester) async {
    await start(tester, {'base_url': 'http://192.168.0.10:8000', 'token': 't'},
        dealer: Dealer.fromJson(dealerJson(status: 'PENDING')));
    expect(find.textContaining('This shop is not authorized'), findsOneWidget);
  });

  group('daily settlement', () {
    test('sums today\'s purchases exactly and ignores other days and failures', () {
      final day = DateTime(2026, 12, 8);
      final local = DateTime(2026, 12, 8, 11, 0).toUtc().toIso8601String();
      final yesterday = DateTime(2026, 12, 7, 11, 0).toUtc().toIso8601String();
      Txn t(String amount, String status, String at, {String type = 'PURCHASE'}) =>
          Txn.fromJson({...txnJson(status: status, amount: amount), 'created_at': at, 'type': type});
      final txns = [
        t('1350.00', 'COMPLETED', local),
        t('260.50', 'COMPLETED', local),
        t('0.10', 'DEBITED', local),
        t('999.00', 'FAILED', local),
        t('5000.00', 'COMPLETED', yesterday),
        t('5000.00', 'COMPLETED', local, type: 'DISBURSEMENT'),
      ];
      Order o(String status, String channel) =>
          Order.fromJson({...orderJson(status: status, channel: channel), 'created_at': local});
      final orders = [
        o('PAID', 'DEALER_ASSISTED'),
        o('FULFILLED', 'FARMER_APP'),
        o('REJECTED', 'DEALER_ASSISTED'),
      ];
      final s = DailySummary.compute(day, txns, orders);
      expect(s.received.toApiString(), '1610.50');
      expect(s.settling.toApiString(), '0.10');
      expect(s.total.toApiString(), '1610.60');
      expect(s.sales, 3);
      expect(s.failedOrPending, 1);
      expect(s.counterSales, 1);
      expect(s.appSales, 1);
      expect(s.rejectedOrders, 1);
      expect(s.toHandOver, 1);
    });
  });
}
