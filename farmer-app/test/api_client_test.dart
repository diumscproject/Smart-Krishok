import 'dart:convert';

import 'package:farmer_app/api/api_client.dart';
import 'package:farmer_app/api/money.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'support/fake_backend.dart';

ApiClient clientFor(http.Client c, {int retries = 3}) => ApiClient(
      baseUrl: 'http://10.0.0.5:8000',
      httpClient: c,
      retryDelays: List.filled(retries, Duration.zero),
    );

void main() {
  group('server address', () {
    test('accepts a bare IP, adds http:// and port 8000', () {
      expect(ApiClient.normaliseBaseUrl('192.168.0.105'), 'http://192.168.0.105:8000');
      expect(ApiClient.normaliseBaseUrl(' 192.168.0.105:9000/ '), 'http://192.168.0.105:9000');
      expect(ApiClient.normaliseBaseUrl('http://10.0.0.5:8000/'), 'http://10.0.0.5:8000');
      expect(ApiClient.normaliseBaseUrl(''), '');
    });

    test('AI service defaults to the same host on port 8002 and can be overridden', () {
      final c = ApiClient(baseUrl: '192.168.0.105');
      expect(c.aiBaseUrl, 'http://192.168.0.105:8002');
      c.aiBaseUrl = '192.168.0.200:9002';
      expect(c.aiBaseUrl, 'http://192.168.0.200:9002');
      c.baseUrl = '10.1.1.1';
      expect(c.baseUrl, 'http://10.1.1.1:8000');
    });
  });

  group('error envelope', () {
    test('rule-engine rejection keeps code, message, check and trace', () {
      final body = jsonEncode({
        'error': {
          'code': 'DEALER_OUT_OF_ZONE',
          'message': 'Dealer is not in your zone',
          'check': 3,
          'check_name': 'DEALER_IN_FARMER_ZONE',
          'order_id': 7,
          'order_status': 'REJECTED',
          'checks': [
            {'check': 1, 'name': 'FARMER_ELIGIBLE', 'result': 'PASS'},
            {'check': 3, 'name': 'DEALER_IN_FARMER_ZONE', 'result': 'FAIL'},
          ],
        }
      });
      final e = ApiException.fromResponse(422, body);
      expect(e.statusCode, 422);
      expect(e.code, 'DEALER_OUT_OF_ZONE');
      expect(e.message, 'Dealer is not in your zone');
      expect(e.isRuleRejection, isTrue);
      expect(e.failedCheck, 3);
      expect(e.failedCheckName, 'DEALER_IN_FARMER_ZONE');
      expect(e.orderId, 7);
      expect(e.orderStatus, 'REJECTED');
      expect(e.checks, hasLength(2));
      expect(e.details.containsKey('code'), isFalse);
    });

    test('OTP_INVALID exposes attempts remaining', () {
      final e = ApiException.fromResponse(
          422, '{"error":{"code":"OTP_INVALID","message":"Wrong code","check":8,"attempts_remaining":2}}');
      expect(e.attemptsRemaining, 2);
    });

    test('plain FastAPI detail errors (string and validation list)', () {
      expect(ApiException.fromResponse(400, '{"detail":"Not an image"}').message, 'Not an image');
      final v = ApiException.fromResponse(422, '{"detail":[{"loc":["body","image"],"msg":"Field required"}]}');
      expect(v.message, 'Field required');
      expect(v.code, 'HTTP_422');
    });

    test('non-JSON bodies still give a readable message', () {
      final e = ApiException.fromResponse(502, '<html>Bad Gateway</html>');
      expect(e.code, 'HTTP_502');
      expect(e.message, contains('502'));
      expect(ApiException.fromResponse(503, '').message, contains('not available'));
    });

    test('a network failure is marked as such', () {
      final e = ApiException.network('boom');
      expect(e.isNetwork, isTrue);
      expect(e.statusCode, isNull);
      expect(e.code, 'NETWORK_ERROR');
    });
  });

  group('requests against the fake backend', () {
    late FakeBackend be;
    late ApiClient api;

    setUp(() async {
      be = FakeBackend();
      api = clientFor(be.client);
    });

    test('login stores the token and sends it afterwards', () async {
      final r = await api.login('01811000001', 'farmer123');
      expect(r.role, 'farmer');
      expect(api.token, FakeBackend.token);
      final me = await api.me();
      expect(me.name, 'Rafiqul Islam');
      expect(me.zone.name, 'Savar');
      expect(me.card!.available, Money.parse('5000.00'));
    });

    test('wrong password surfaces the backend message', () async {
      await expectLater(
        api.login('01811000001', 'nope'),
        throwsA(isA<ApiException>()
            .having((e) => e.code, 'code', 'INVALID_CREDENTIALS')
            .having((e) => e.message, 'message', 'Wrong phone number or password')),
      );
    });

    test('a dealer account cannot use the farmer app', () async {
      await expectLater(api.login('01711000001', 'dealer123'),
          throwsA(isA<ApiException>().having((e) => e.code, 'code', 'NOT_A_FARMER')));
      expect(api.token, isNull);
    });

    test('401 on an authenticated call triggers onUnauthorized', () async {
      api.token = 'expired';
      var called = false;
      api.onUnauthorized = () => called = true;
      await expectLater(api.me(), throwsA(isA<ApiException>().having((e) => e.statusCode, 'status', 401)));
      expect(called, isTrue);
    });

    test('catalogue prices stay exact strings and out-of-zone is a 403 with the reason', () async {
      await api.login('01811000001', 'farmer123');
      final items = await api.catalogue(1);
      expect(items.first.unitPrice.toApiString(), '1350.00');
      expect(items[1].inStock, 0);
      await expectLater(
          api.catalogue(4),
          throwsA(isA<ApiException>()
              .having((e) => e.statusCode, 'status', 403)
              .having((e) => e.code, 'code', 'DEALER_OUT_OF_ZONE')));
    });

    test('GET retries a dropped connection and then succeeds', () async {
      await api.login('01811000001', 'farmer123');
      be.failNext['GET /farmer/dealers'] = 2;
      final statuses = <String?>[];
      api.connectionStatus.addListener(() => statuses.add(api.connectionStatus.value));
      final dealers = await api.dealers();
      expect(dealers.single.shopName, 'Karim Krishi Bitan');
      expect(be.calls.where((c) => c == 'GET /farmer/dealers'), hasLength(3));
      expect(statuses.whereType<String>().first, contains('retrying'));
      expect(api.connectionStatus.value, isNull);
    });

    test('gives up after the retries with a NETWORK_ERROR', () async {
      await api.login('01811000001', 'farmer123');
      be.failNext['GET /farmer/orders'] = 10;
      await expectLater(api.orders(), throwsA(isA<ApiException>().having((e) => e.isNetwork, 'network', isTrue)));
      expect(be.calls.where((c) => c == 'GET /farmer/orders'), hasLength(4));
    });

    test('POST /otp is never retried automatically (each call sends a new code)', () async {
      await api.login('01811000001', 'farmer123');
      final o = await api.createOrder(dealerId: 1, items: {1: 1}, idempotencyKey: 'order-key-1');
      be.failNext['POST /orders/${o.id}/otp'] = 1;
      await expectLater(api.requestOtp(o.id), throwsA(isA<ApiException>()));
      expect(be.calls.where((c) => c == 'POST /orders/${o.id}/otp'), hasLength(1));
    });

    test('createOrder sends dealer_id + items and an Idempotency-Key; a retry returns the same order', () async {
      await api.login('01811000001', 'farmer123');
      be.failNext['POST /orders'] = 1;
      final o = await api.createOrder(dealerId: 1, items: {1: 2, 12: 0}, idempotencyKey: 'order-key-abc');
      expect(be.orderKeys, ['order-key-abc']); // first attempt threw before reaching the handler body
      expect(o.totalAmount.toApiString(), '2700.00');
      expect(o.items.single.quantity, 2);
      final again = await api.createOrder(dealerId: 1, items: {1: 2}, idempotencyKey: 'order-key-abc');
      expect(again.id, o.id);
      expect(be.orders, hasLength(1));
    });

    test('order rejected by the rule engine throws with the trace', () async {
      await api.login('01811000001', 'farmer123');
      await expectLater(
          api.createOrder(dealerId: 1, items: {12: 1}, idempotencyKey: 'order-key-2'),
          throwsA(isA<ApiException>()
              .having((e) => e.code, 'code', 'OUT_OF_STOCK')
              .having((e) => e.failedCheck, 'check', 6)
              .having((e) => e.checks.length, 'trace', 8)));
    });

    test('pay sends the Idempotency-Key and retries a lost reply with the SAME key, debiting once', () async {
      await api.login('01811000001', 'farmer123');
      final o = await api.createOrder(dealerId: 1, items: {1: 1}, idempotencyKey: 'order-key-3');
      await api.requestOtp(o.id);
      be.dropNextPayResponse = true;
      final res = await api.pay(o.id, '123456', idempotencyKey: 'pay-key-123');
      expect(be.payKeys, ['pay-key-123', 'pay-key-123']);
      expect(res.isCompleted, isTrue);
      expect(res.idempotentReplay, isTrue);
      expect(res.transaction!.balanceAfter!.toApiString(), '3650.00');
      expect(be.balance.toApiString(), '3650.00'); // debited exactly once
    });

    test('pay returns PENDING on HTTP 202', () async {
      await api.login('01811000001', 'farmer123');
      final o = await api.createOrder(dealerId: 1, items: {1: 1}, idempotencyKey: 'order-key-4');
      be.bankUnknown = true;
      final res = await api.pay(o.id, '123456', idempotencyKey: 'pay-key-456');
      expect(res.isPending, isTrue);
      expect(res.transaction!.isPending, isTrue);
    });

    test('pay without a key is refused by the server shape', () async {
      final mock = MockClient((req) async {
        expect(req.headers['Idempotency-Key'], 'k-12345678');
        return http.Response('{"error":{"code":"ORDER_ALREADY_PAID","message":"This order is already paid"}}', 409);
      });
      final c = clientFor(mock)..token = 't';
      await expectLater(c.pay(1, '1', idempotencyKey: 'k-12345678'),
          throwsA(isA<ApiException>().having((e) => e.code, 'code', 'ORDER_ALREADY_PAID')));
    });

    test('debug OTP shortcut reads the latest code', () async {
      expect(await api.debugLatestOtp('01811000001'), '123456');
    });
  });

  group('AI service', () {
    test('uploads the leaf as multipart field "image" with the token and parses the linked products', () async {
      late http.BaseRequest seen;
      final mock = MockClient.streaming((req, body) async {
        seen = req;
        final bytes = await body.toBytes();
        expect(utf8.decode(bytes, allowMalformed: true), contains('name="image"'));
        expect(utf8.decode(bytes, allowMalformed: true), contains('name="farmer_id"'));
        final resp = {
          'label': 'potato_late_blight',
          'disease_code': 'Potato___Late_blight',
          'crop': 'potato',
          'disease': 'Late blight',
          'is_healthy': false,
          'confidence': 0.93,
          'low_confidence': false,
          'remedy': {'advice_en': 'Spray mancozeb', 'advice_bn': null},
          'message': null,
          'backend': {
            'diagnosis_id': 4,
            'disease_code': 'Potato___Late_blight',
            'display_name': 'Potato late blight',
            'crop': 'potato',
            'is_healthy': false,
            'confidence': 0.93,
            'remedy': 'Remove infected leaves. Spray Mancozeb 80 WP.',
            'recommended_products': [
              {
                'product_id': 12, 'sku': 'PST-MANC', 'name': 'Mancozeb 80 WP', 'unit': 'packet (500 g)',
                'unit_price': '260.00', 'remaining_limit': 3,
                'dealers': [{'dealer_id': 1, 'shop_name': 'Karim Krishi Bitan', 'phone': '01711000001', 'in_stock': 41}],
              }
            ],
          },
          'backend_error': null,
        };
        return http.StreamedResponse(Stream.value(utf8.encode(jsonEncode(resp))), 200);
      });
      final c = ApiClient(baseUrl: '10.0.0.5', httpClient: mock)..token = 'tok';
      final d = await c.diagnoseLeaf([1, 2, 3], farmerId: 1);
      expect(seen.url.toString(), 'http://10.0.0.5:8002/disease/predict');
      expect(seen.headers['Authorization'], 'Bearer tok');
      expect(d.displayName, 'Potato late blight');
      expect(d.confidence, closeTo(0.93, 1e-9));
      expect(d.remedy, contains('Mancozeb'));
      expect(d.products.single.dealers.single.shopName, 'Karim Krishi Bitan');
      expect(d.products.single.unitPrice.toApiString(), '260.00');
    });

    test('low-confidence result without backend falls back to AI advice and message', () async {
      final mock = MockClient((req) async => http.Response(
          jsonEncode({
            'disease_code': 'Rice___Brown_spot',
            'disease': 'Brown spot',
            'confidence': 0.41,
            'low_confidence': true,
            'is_healthy': false,
            'remedy': {'advice_en': 'Balanced fertiliser'},
            'message': 'Not sure. Please retake the photo in daylight.',
            'backend': null,
          }),
          200));
      final d = await ApiClient(baseUrl: 'x.y', httpClient: mock).diagnoseLeaf([1]);
      expect(d.lowConfidence, isTrue);
      expect(d.displayName, 'Brown spot');
      expect(d.remedy, 'Balanced fertiliser');
      expect(d.message, contains('retake'));
      expect(d.products, isEmpty);
    });

    test('AI errors (400 not an image) surface the detail', () async {
      final mock = MockClient((req) async => http.Response('{"detail":"File is not an image"}', 400));
      await expectLater(ApiClient(baseUrl: 'x.y', httpClient: mock).diagnoseLeaf([1]),
          throwsA(isA<ApiException>().having((e) => e.message, 'message', 'File is not an image')));
    });

    test('weather 503 with status unavailable is a report, not a crash', () async {
      final mock = MockClient((req) async {
        expect(req.url.path, '/weather/alerts');
        expect(req.url.queryParameters['demo_scenario'], 'storm');
        return http.Response('{"status":"unavailable","alerts":[]}', 503);
      });
      final r = await ApiClient(baseUrl: 'x.y', httpClient: mock, retryDelays: const [])
          .weather(lat: 23.8, lon: 90.2, zone: 'Savar', demoScenario: 'storm');
      expect(r.status, 'unavailable');
    });
  });
}
