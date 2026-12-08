import 'package:farmer_app/api/api_client.dart';
import 'package:farmer_app/state/payment_controller.dart';
import 'package:flutter_test/flutter_test.dart';

import 'support/fake_backend.dart';

void main() {
  late FakeBackend be;
  late ApiClient api;
  late MemoryPaymentKeyStore keys;
  late PaymentController pc;
  var n = 0;

  setUp(() async {
    be = FakeBackend();
    api = ApiClient(baseUrl: '10.0.0.5', httpClient: be.client, retryDelays: const [Duration.zero, Duration.zero]);
    await api.login('01811000001', 'farmer123');
    keys = MemoryPaymentKeyStore();
    pc = PaymentController(api, keys, newKey: () => 'key-${++n}-abcdefgh');
  });

  Future<int> newOrder() async => (await api.createOrder(dealerId: 1, items: {1: 1}, idempotencyKey: 'ok-${++n}-xyz')).id;

  test('a successful payment is PAID and forgets its key', () async {
    final id = await newOrder();
    final o = await pc.pay(id, '123456');
    expect(o.status, PayStatus.paid);
    expect(o.transaction!.txnRef, startsWith('TXN-'));
    expect(keys.keyFor(id), isNull);
  });

  test('a wrong code leaves the order payable and the next try reuses the same key', () async {
    final id = await newOrder();
    final first = await pc.pay(id, '000000');
    expect(first.status, PayStatus.retryOtp);
    expect(first.attemptsRemaining, 2);
    expect(first.message, 'The one-time password is wrong');
    final second = await pc.pay(id, '123456');
    expect(second.status, PayStatus.paid);
    expect(be.payKeys.toSet(), hasLength(1));
  });

  test('three wrong codes lock and reject the order', () async {
    final id = await newOrder();
    await pc.pay(id, '000000');
    await pc.pay(id, '000000');
    final third = await pc.pay(id, '000000');
    expect(third.status, PayStatus.rejected);
    expect(third.error!.code, 'OTP_LOCKED');
    expect(keys.keyFor(id), isNull);
  });

  test('network loss gives UNKNOWN, keeps the key, and a check resolves it without paying twice', () async {
    final id = await newOrder();
    be.failNext['POST /orders/$id/pay'] = 3; // every attempt (1 + 2 retries) is lost on the way
    final o = await pc.pay(id, '123456');
    expect(o.status, PayStatus.unknown);
    expect(o.message, contains('never be charged twice'));
    expect(keys.keyFor(id), isNotNull);

    // Nothing reached the bank, so the check says "not paid, pay now".
    final check = await pc.checkStatus(id);
    expect(check.status, PayStatus.retryOtp);
    expect(be.balance.toApiString(), '5000.00');

    // Paying again uses the very same key.
    final keyBefore = keys.keyFor(id);
    final again = await pc.pay(id, '123456');
    expect(again.status, PayStatus.paid);
    expect(be.payKeys, [keyBefore]); // the only request that arrived carried the stored key
    expect(be.balance.toApiString(), '3650.00');
  });

  test('a lost reply is replayed with the same key and the card is debited once', () async {
    final id = await newOrder();
    be.dropNextPayResponse = true;
    final o = await pc.pay(id, '123456');
    expect(o.status, PayStatus.paid);
    expect(be.payKeys, hasLength(2));
    expect(be.payKeys.toSet(), hasLength(1));
    expect(be.balance.toApiString(), '3650.00');
  });

  test('bank result unknown gives PENDING and keeps the key; check shows pending', () async {
    final id = await newOrder();
    be.bankUnknown = true;
    final o = await pc.pay(id, '123456');
    expect(o.status, PayStatus.pending);
    expect(keys.keyFor(id), isNotNull);
    expect(keys.unresolvedOrders(), [id]);
    final c = await pc.checkStatus(id);
    expect(c.status, PayStatus.pending);
  });

  test('ORDER_ALREADY_PAID from another device resolves to PAID by reading the order', () async {
    final id = await newOrder();
    final other = PaymentController(api, MemoryPaymentKeyStore(), newKey: () => 'other-device-key');
    expect((await other.pay(id, '123456')).status, PayStatus.paid);
    final mine = await pc.pay(id, '123456');
    expect(mine.status, PayStatus.paid);
    expect(mine.order!.status, 'PAID');
  });
}
