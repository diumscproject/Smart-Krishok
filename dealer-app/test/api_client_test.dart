import 'package:flutter_test/flutter_test.dart';
import 'package:smart_krishok_dealer/api/api_client.dart';
import 'package:smart_krishok_dealer/api/money.dart';

import 'support/fake_backend.dart';

void main() {
  late FakeBackend be;
  late ApiClient api;

  setUp(() {
    be = FakeBackend();
    api = ApiClient(baseUrl: '192.168.0.10', httpClient: be.client, retryDelays: const [Duration.zero, Duration.zero])
      ..token = 'tok';
  });

  group('base URL', () {
    test('a bare IP becomes http://IP:8000', () {
      expect(normaliseBaseUrl('192.168.0.10'), 'http://192.168.0.10:8000');
      expect(normaliseBaseUrl(' 192.168.0.10:9000/ '), 'http://192.168.0.10:9000');
      expect(normaliseBaseUrl('http://10.0.0.5:8000/'), 'http://10.0.0.5:8000');
      expect(normaliseBaseUrl('https://demo.example.org'), 'https://demo.example.org:8000');
      expect(api.baseUrl, 'http://192.168.0.10:8000');
    });
  });

  group('error envelope', () {
    test('rule-engine rejection keeps code, message, check and trace', () async {
      be.error('POST /orders', 422, 'DEALER_OUT_OF_ZONE',
          'Dealer is in zone Savar; farmer is registered in zone Dhamrai.',
          rejectionExtra(check: 3, checkName: 'DEALER_IN_FARMER_ZONE', code: 'DEALER_OUT_OF_ZONE'));
      try {
        await api.createOrder(farmerId: 6, quantities: {1: 1}, idempotencyKey: 'k-12345678');
        fail('expected ApiException');
      } on ApiException catch (e) {
        expect(e.statusCode, 422);
        expect(e.code, 'DEALER_OUT_OF_ZONE');
        expect(e.message, 'Dealer is in zone Savar; farmer is registered in zone Dhamrai.');
        expect(e.isRuleRejection, isTrue);
        expect(e.check, 3);
        expect(e.checkName, 'DEALER_IN_FARMER_ZONE');
        expect(e.orderRejected, isTrue);
        expect(e.checks, hasLength(7));
        expect(e.checks.map((c) => c.result).toList(),
            ['PASS', 'PASS', 'FAIL', 'SKIPPED', 'SKIPPED', 'SKIPPED', 'SKIPPED']);
        expect(e.checks[2].code, 'DEALER_OUT_OF_ZONE');
      }
    });

    test('OTP_INVALID exposes attempts remaining and leaves the order payable', () async {
      be.error('POST /orders/12/pay', 422, 'OTP_INVALID', 'Wrong OTP', {
        'check': 8,
        'check_name': 'OTP_VALID',
        'attempts_remaining': 2,
        'order_status': 'PENDING_PAYMENT',
      });
      try {
        await api.pay(orderId: 12, otp: '000000', idempotencyKey: 'k-12345678');
        fail('expected ApiException');
      } on ApiException catch (e) {
        expect(e.code, 'OTP_INVALID');
        expect(e.attemptsRemaining, 2);
        expect(e.orderRejected, isFalse);
      }
    });

    test('OTP_LOCKED counts as a rejected order', () {
      final e = ApiException.fromResponse(
          422, '{"error":{"code":"OTP_LOCKED","message":"OTP locked","check":8,"order_status":"REJECTED"}}');
      expect(e.orderRejected, isTrue);
    });

    test('non-JSON and unexpected bodies still give a readable message', () {
      final e = ApiException.fromResponse(502, '<html>Bad gateway</html>');
      expect(e.code, 'HTTP_502');
      expect(e.message, contains('502'));
      final f = ApiException.fromResponse(404, '{"detail":"Not Found"}');
      expect(f.message, 'Not Found');
      final g = ApiException.fromResponse(500, '');
      expect(g.code, 'HTTP_500');
    });

    test('validation errors come through with the backend message', () async {
      be.error('GET /dealer/farmers/lookup', 422, 'VALIDATION_ERROR', 'Request body or parameters are invalid',
          {'fields': []});
      await expectLater(
        api.lookupFarmer('01'),
        throwsA(isA<ApiException>().having((e) => e.code, 'code', 'VALIDATION_ERROR')),
      );
    });

    test('401 calls onUnauthorized', () async {
      var called = 0;
      api.onUnauthorized = () => called++;
      be.error('GET /dealer/me', 401, 'TOKEN_EXPIRED', 'Token expired');
      await expectLater(api.me(), throwsA(isA<ApiException>().having((e) => e.isAuthError, 'auth', true)));
      expect(called, 1);
    });
  });

  group('auth', () {
    test('login sends phone as username and keeps the token', () async {
      api.token = null;
      be.json('POST /auth/login', {
        'access_token': 'abc',
        'token_type': 'bearer',
        'role': 'dealer',
        'user_id': 5,
        'farmer_id': null,
        'dealer_id': 1,
        'full_name': 'Abdul Karim',
      });
      final r = await api.login(' 01711000001 ', 'dealer123');
      expect(r.dealerId, 1);
      expect(api.token, 'abc');
      expect(be.requests.single.json, {'username': '01711000001', 'password': 'dealer123'});
    });

    test('a farmer account cannot sign in to the dealer app', () async {
      api.token = null;
      be.json('POST /auth/login',
          {'access_token': 'f', 'token_type': 'bearer', 'role': 'farmer', 'user_id': 9, 'full_name': 'R'});
      await expectLater(api.login('01811000001', 'farmer123'),
          throwsA(isA<ApiException>().having((e) => e.code, 'code', 'NOT_A_DEALER')));
      expect(api.token, isNull);
    });

    test('bearer token is sent on every call', () async {
      be.json('GET /dealer/me', dealerJson());
      final d = await api.me();
      expect(d.zone.name, 'Savar');
      expect(be.requests.single.headers['Authorization'], 'Bearer tok');
    });
  });

  group('Flow B calls', () {
    test('lookup and catalogue parse money as exact paisa', () async {
      be.json('GET /dealer/farmers/lookup', [farmerMatchJson()]);
      be.json('GET /dealer/farmers/2/catalogue', catalogueJson());
      final m = await api.lookupFarmer('01911000002');
      expect(m.single.inMyZone, isTrue);
      expect(be.requests.first.path, '/dealer/farmers/lookup');
      final c = await api.farmerCatalogue(2);
      expect(c[1].unitPrice, Money.parse('260.50'));
      expect(c[0].remainingLimit, 2);
    });

    test('createOrder sends farmer_id, items and the Idempotency-Key', () async {
      be.json('POST /orders', orderJson(), status: 201);
      final o = await api.createOrder(farmerId: 2, quantities: {1: 2, 12: 0}, idempotencyKey: 'order-key-1');
      expect(o.status, 'PENDING_PAYMENT');
      expect(o.totalAmount.toApiString(), '2700.00');
      final r = be.requests.single;
      expect(r.idempotencyKey, 'order-key-1');
      expect(r.json, {
        'farmer_id': 2,
        'items': [
          {'product_id': 1, 'quantity': 2}
        ],
      });
    });

    test('pay sends the OTP and the Idempotency-Key, and parses COMPLETED', () async {
      be.json('POST /orders/12/pay', paymentJson());
      final p = await api.pay(orderId: 12, otp: ' 483920 ', idempotencyKey: 'pay-key-1');
      expect(p.isCompleted, isTrue);
      expect(p.order.isPaid, isTrue);
      expect(p.transaction!.txnRef, 'TXN-261208125431-CFECAB');
      expect(p.transaction!.balanceAfter!.toApiString(), '2300.00');
      final r = be.requests.single;
      expect(r.idempotencyKey, 'pay-key-1');
      expect(r.json, {'otp': '483920'});
    });

    test('pay 202 PENDING is not an error and says the bank result is unknown', () async {
      be.json('POST /orders/12/pay', paymentJson(result: 'PENDING'), status: 202);
      final p = await api.pay(orderId: 12, otp: '483920', idempotencyKey: 'pay-key-1');
      expect(p.isPending, isTrue);
      expect(p.order.isPaymentUnresolved, isTrue);
    });

    test('Idempotent-Replay header is surfaced', () async {
      be.json('POST /orders/12/pay', paymentJson(), headers: {'idempotent-replay': 'true'});
      final p = await api.pay(orderId: 12, otp: '483920', idempotencyKey: 'pay-key-1');
      expect(p.idempotentReplay, isTrue);
    });

    test('a dropped connection on pay is retried with the SAME key, never a new one', () async {
      be.networkFailure('POST /orders/12/pay');
      be.networkFailure('POST /orders/12/pay');
      be.json('POST /orders/12/pay', paymentJson());
      final p = await api.pay(orderId: 12, otp: '483920', idempotencyKey: 'pay-key-same');
      expect(p.isCompleted, isTrue);
      final calls = be.calls('POST /orders/12/pay');
      expect(calls, hasLength(3));
      expect(calls.map((c) => c.idempotencyKey).toSet(), {'pay-key-same'});
    });

    test('if the connection never comes back, pay throws NetworkException (outcome unknown)', () async {
      be.networkFailure('POST /orders/12/pay');
      await expectLater(api.pay(orderId: 12, otp: '483920', idempotencyKey: 'pay-key-x'),
          throwsA(isA<NetworkException>()));
      expect(be.calls('POST /orders/12/pay'), hasLength(3));
    });

    test('requesting an OTP is never retried automatically (each call sends a new SMS)', () async {
      be.networkFailure('POST /orders/12/otp');
      await expectLater(api.requestOtp(12), throwsA(isA<NetworkException>()));
      expect(be.calls('POST /orders/12/otp'), hasLength(1));
    });

    test('reads are retried after a dropped connection', () async {
      be.networkFailure('GET /dealer/stock');
      be.json('GET /dealer/stock', stockJson());
      final s = await api.stock();
      expect(s, hasLength(2));
      expect(s[1].quantity, 0);
      expect(be.calls('GET /dealer/stock'), hasLength(2));
    });

    test('setStock sends an absolute quantity', () async {
      be.json('PUT /dealer/stock/3', {...stockJson()[1], 'quantity': 25});
      final s = await api.setStock(3, 25);
      expect(s.quantity, 25);
      expect(be.requests.single.json, {'quantity': 25});
    });
  });

  group('demo OTP shortcut', () {
    test('reads the newest OTP SMS for this order from the debug outbox', () async {
      be.json('GET /debug/sms', [
        {
          'id': 90, 'recipient_type': 'FARMER', 'recipient_id': 2, 'phone': '01911000002', 'channel': 'SMS',
          'kind': 'RECEIPT', 'message': 'Paid', 'status': 'SENT', 'is_read': false, 'related_order_id': 12,
          'created_at': '2026-12-08T12:55:00Z',
        },
        {
          'id': 88, 'recipient_type': 'FARMER', 'recipient_id': 2, 'phone': '01911000002', 'channel': 'SMS',
          'kind': 'OTP', 'message': 'Smart Krishok OTP 483920. Pay BDT 2700.00 to Karim Krishi Bitan',
          'status': 'SENT', 'is_read': false, 'related_order_id': 12, 'created_at': '2026-12-08T12:54:00Z',
        },
        {
          'id': 80, 'recipient_type': 'FARMER', 'recipient_id': 2, 'phone': '01911000002', 'channel': 'SMS',
          'kind': 'OTP', 'message': 'Smart Krishok OTP 111111. Pay BDT 5.00', 'status': 'SENT',
          'is_read': false, 'related_order_id': 11, 'created_at': '2026-12-08T12:00:00Z',
        },
      ]);
      expect(await api.debugOtpForOrder(12), '483920');
      expect(await api.debugOtpForOrder(99), isNull);
    });
  });

  test('idempotency keys are UUID v4 and unique', () {
    final keys = {for (var i = 0; i < 500; i++) newIdempotencyKey()};
    expect(keys, hasLength(500));
    for (final k in keys) {
      expect(k, matches(RegExp(r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$')));
    }
  });
}
