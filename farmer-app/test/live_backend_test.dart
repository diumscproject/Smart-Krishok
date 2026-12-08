// Contract test against a REAL running backend (FastAPI + mock CBS, seeded).
// Skipped unless LIVE_BACKEND is set, e.g.:
//
//   LIVE_BACKEND=http://localhost:8000 flutter test test/live_backend_test.dart
//
// It drives the exact client code the app uses through Flow A and the main rejections, so a
// mismatch between the app and backend/API.md shows up here, not on stage.
import 'dart:io';

import 'package:farmer_app/api/api_client.dart';
import 'package:farmer_app/api/money.dart';
import 'package:farmer_app/state/payment_controller.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:uuid/uuid.dart';

void main() {
  final base = Platform.environment['LIVE_BACKEND'];
  final skip = base == null ? 'set LIVE_BACKEND=http://host:8000 to run' : null;
  const farmerPhone = '01811000001';

  late ApiClient api;

  setUp(() async {
    api = ApiClient(baseUrl: base ?? '', retryDelays: const [Duration(milliseconds: 200)]);
    await api.login(farmerPhone, 'farmer123');
  });

  test('health, profile, card, scheme', () async {
    expect((await api.health())['status'], 'ok');
    final me = await api.me();
    expect(me.phone, farmerPhone);
    expect(me.zone.name, isNotEmpty);
    final card = await api.card();
    expect(card.balance.paisa, greaterThan(0));
    final schemes = await api.schemes();
    expect(schemes.any((s) => s.id == card.schemeId), isTrue);
  }, skip: skip);

  test('dealers are authorized and all in my zone', () async {
    final me = await api.me();
    final dealers = await api.dealers();
    expect(dealers, isNotEmpty);
    for (final d in dealers) {
      expect(d.authorizationStatus, 'AUTHORIZED');
      expect(d.zone.id, me.zone.id);
    }
  }, skip: skip);

  test('Flow A end to end: order, OTP, pay (same key replays), balance drops by the exact total', () async {
    final before = (await api.card()).available;
    final dealer = (await api.dealers()).first;
    final cat = await api.catalogue(dealer.id);
    final item = cat.firstWhere((c) => c.inStock > 0 && c.remainingLimit > 0);
    final order = await api.createOrder(dealerId: dealer.id, items: {item.productId: 1}, idempotencyKey: const Uuid().v4());
    expect(order.status, 'PENDING_PAYMENT');
    expect(order.totalAmount, item.unitPrice);

    final otp = await api.requestOtp(order.id);
    expect(otp.sentTo, contains('*'));
    final code = await api.debugLatestOtp(farmerPhone);

    final pc = PaymentController(api, MemoryPaymentKeyStore());
    final key = await pc.keyFor(order.id);
    final paid = await pc.pay(order.id, code);
    expect(paid.status, PayStatus.paid, reason: paid.message);
    expect(paid.transaction!.amount, item.unitPrice);

    // Retrying with the same key is a replay, never a second debit.
    final replay = await api.pay(order.id, code, idempotencyKey: key);
    expect(replay.idempotentReplay, isTrue);
    final after = (await api.card()).available;
    expect(before - after, item.unitPrice);

    final history = await api.orders();
    expect(history.first.id, order.id);
    expect(history.first.isPaid, isTrue);
  }, skip: skip);

  test('wrong OTP: backend reason, attempts left, order still payable', () async {
    final dealer = (await api.dealers()).first;
    final item = (await api.catalogue(dealer.id)).firstWhere((c) => c.inStock > 0 && c.remainingLimit > 0);
    final order = await api.createOrder(dealerId: dealer.id, items: {item.productId: 1}, idempotencyKey: const Uuid().v4());
    await api.requestOtp(order.id);
    final real = await api.debugLatestOtp(farmerPhone);
    final wrong = real == '000000' ? '111111' : '000000';
    final pc = PaymentController(api, MemoryPaymentKeyStore());
    final o = await pc.pay(order.id, wrong);
    expect(o.status, PayStatus.retryOtp);
    expect(o.error!.code, 'OTP_INVALID');
    expect(o.attemptsRemaining, 2);
    expect(o.error!.failedCheck, 8);
    await api.cancelOrder(order.id);
  }, skip: skip);

  test('season limit exceeded is refused with check 5 and the trace', () async {
    final dealer = (await api.dealers()).first;
    final item = (await api.catalogue(dealer.id)).firstWhere((c) => c.inStock > c.remainingLimit);
    await expectLater(
      api.createOrder(dealerId: dealer.id, items: {item.productId: item.remainingLimit + 1}, idempotencyKey: const Uuid().v4()),
      throwsA(isA<ApiException>()
          .having((e) => e.code, 'code', 'SEASON_LIMIT_EXCEEDED')
          .having((e) => e.failedCheck, 'check', 5)
          .having((e) => e.checks, 'trace', isNotEmpty)),
    );
  }, skip: skip);

  test('out-of-zone dealer is refused (403 DEALER_OUT_OF_ZONE or not available)', () async {
    // Dealer 4 is Dhamrai Krishi Seba in the seed: another zone.
    await expectLater(
      api.catalogue(4),
      throwsA(isA<ApiException>().having((e) => e.code, 'code', anyOf('DEALER_OUT_OF_ZONE', 'DEALER_NOT_AVAILABLE'))),
    );
    // And placing an order there directly is rejected by the rule engine.
    await expectLater(
      api.createOrder(dealerId: 4, items: {1: 1}, idempotencyKey: const Uuid().v4()),
      throwsA(isA<ApiException>().having((e) => e.statusCode, 'status', anyOf(403, 422))),
    );
  }, skip: skip);

  test('money stays exact strings end to end', () async {
    final card = await api.card();
    expect(Money.parse(card.balance.toApiString()), card.balance);
  }, skip: skip);
}
