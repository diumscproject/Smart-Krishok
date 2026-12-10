import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

/// A recorded request, for assertions.
class Recorded {
  Recorded(this.method, this.path, this.headers, this.body);
  final String method;
  final String path;
  final Map<String, String> headers;
  final String body;

  Map<String, dynamic> get json => jsonDecode(body) as Map<String, dynamic>;
  String? get idempotencyKey => headers['idempotency-key'] ?? headers['Idempotency-Key'];
}

typedef Handler = Future<http.Response> Function(http.Request req);

/// Routes requests by "METHOD /path" to handlers. A handler list is consumed
/// in order (last one repeats), so a test can script "fail, fail, succeed".
class FakeBackend {
  final Map<String, List<Handler>> _routes = {};
  final List<Recorded> requests = [];

  void on(String route, Handler h) => (_routes[route] ??= []).add(h);

  /// Drops the handlers scripted so far for [route].
  void clear(String route) => _routes.remove(route);

  void json(String route, Object body, {int status = 200, Map<String, String> headers = const {}}) =>
      on(route, (_) async => jsonResponse(body, status: status, headers: headers));

  void error(String route, int status, String code, String message, [Map<String, dynamic> extra = const {}]) =>
      json(route, {'error': {'code': code, 'message': message, ...extra}}, status: status);

  void networkFailure(String route) => on(route, (_) async => throw http.ClientException('Connection reset'));

  List<Recorded> calls(String route) =>
      requests.where((r) => '${r.method} ${r.path}' == route).toList();

  late final MockClient client = MockClient((req) async {
    requests.add(Recorded(req.method, req.url.path, req.headers, req.body));
    final key = '${req.method} ${req.url.path}';
    final handlers = _routes[key];
    if (handlers == null || handlers.isEmpty) {
      return jsonResponse({'error': {'code': 'NOT_FOUND', 'message': 'No fake for $key'}}, status: 404);
    }
    final h = handlers.length > 1 ? handlers.removeAt(0) : handlers.first;
    return h(req);
  });
}

http.Response jsonResponse(Object body, {int status = 200, Map<String, String> headers = const {}}) =>
    http.Response.bytes(utf8.encode(jsonEncode(body)), status,
        headers: {'content-type': 'application/json', ...headers});

// ------------------------------------------------------------------ fixtures
// Shapes copied from the real backend's responses (backend/API.md, openapi.json).

Map<String, dynamic> dealerJson({String status = 'AUTHORIZED'}) => {
      'id': 1,
      'name': 'Abdul Karim',
      'shop_name': 'Karim Krishi Bitan',
      'phone': '01711000001',
      'license_no': 'DAE-SAV-0001',
      'zone_id': 1,
      'zone': {'id': 1, 'code': 'DHK-SAV', 'name': 'Savar', 'district': 'Dhaka', 'division': 'Dhaka'},
      'address': 'Savar Bazar, Dhaka',
      'authorization_status': status,
    };

Map<String, dynamic> farmerMatchJson({int id = 2, bool inZone = true, String status = 'ACTIVE'}) => {
      'farmer_id': id,
      'name': inZone ? 'Morium Akter' : 'Nasima Begum',
      'name_bn': 'মরিয়ম আক্তার',
      'phone_masked': '019*****00$id',
      'has_smartphone': false,
      'zone_id': inZone ? 1 : 2,
      'zone_name': inZone ? 'Savar' : 'Dhamrai',
      'in_my_zone': inZone,
      'status': status,
      'card_number': '88010000000$id',
    };

List<Map<String, dynamic>> catalogueJson() => [
      {
        'product_id': 1,
        'sku': 'FRT-UREA',
        'name': 'Urea',
        'name_bn': 'ইউরিয়া',
        'category': 'FERTILISER',
        'unit': 'bag (50 kg)',
        'unit_price': '1350.00',
        'in_stock': 41,
        'season_limit': 3,
        'already_bought': 1,
        'remaining_limit': 2,
      },
      {
        'product_id': 12,
        'sku': 'PST-MANC',
        'name': 'Mancozeb 80 WP',
        'category': 'PESTICIDE',
        'unit': 'packet (500 g)',
        'unit_price': '260.50',
        'in_stock': 0,
        'season_limit': 4,
        'already_bought': 0,
        'remaining_limit': 4,
      },
    ];

List<Map<String, dynamic>> stockJson() => [
      {
        'product_id': 1,
        'sku': 'FRT-UREA',
        'name': 'Urea',
        'category': 'FERTILISER',
        'unit': 'bag (50 kg)',
        'unit_price': '1350.00',
        'quantity': 41,
        'updated_at': '2026-12-08T10:00:00Z',
      },
      {
        'product_id': 3,
        'sku': 'FRT-MOP',
        'name': 'MoP (Muriate of Potash)',
        'category': 'FERTILISER',
        'unit': 'bag (50 kg)',
        'unit_price': '1000.00',
        'quantity': 0,
        'updated_at': null,
      },
    ];

Map<String, dynamic> txnJson({String status = 'COMPLETED', String amount = '2700.00'}) => {
      'id': 29,
      'txn_ref': 'TXN-261208125431-CFECAB',
      'type': 'PURCHASE',
      'order_id': 12,
      'farmer_id': 2,
      'dealer_id': 1,
      'amount': amount,
      'status': status,
      'failure_code': null,
      'failure_reason': null,
      'balance_after': '2300.00',
      'created_at': '2026-12-08T12:54:31Z',
      'completed_at': status == 'COMPLETED' ? '2026-12-08T12:54:32Z' : null,
    };

Map<String, dynamic> orderJson({
  String status = 'PENDING_PAYMENT',
  int qty = 2,
  Map<String, dynamic>? transaction,
  String channel = 'DEALER_ASSISTED',
}) =>
    {
      'id': 12,
      'order_no': 'ORD-261208-84D522',
      'farmer_id': 2,
      'farmer_name': 'Morium Akter',
      'farmer_phone_masked': '019*****002',
      'dealer_id': 1,
      'dealer_shop_name': 'Karim Krishi Bitan',
      'scheme_id': 1,
      'channel': channel,
      'status': status,
      'total_amount': '${1350 * qty}.00',
      'rejection_code': null,
      'rejection_reason': null,
      'items': [
        {
          'product_id': 1,
          'product_name': 'Urea',
          'unit': 'bag (50 kg)',
          'quantity': qty,
          'unit_price': '1350.00',
          'line_total': '${1350 * qty}.00',
        }
      ],
      'created_at': '2026-12-08T12:50:00Z',
      'paid_at': status == 'PAID' ? '2026-12-08T12:54:32Z' : null,
      'fulfilled_at': null,
      'transaction': transaction,
    };

Map<String, dynamic> otpIssuedJson() => {
      'order_id': 12,
      'sent_to': '019*****002',
      'expires_at': '2026-12-08T12:58:00Z',
      'expires_in_seconds': 180,
      'max_attempts': 3,
    };

Map<String, dynamic> paymentJson({String result = 'COMPLETED'}) => {
      'result': result,
      'message': result == 'COMPLETED'
          ? 'Payment successful. Dealer may hand over the goods.'
          : 'Bank result unknown. Do not pay again.',
      'idempotent_replay': false,
      'order': orderJson(
          status: result == 'COMPLETED' ? 'PAID' : 'PENDING_RECONCILIATION',
          transaction: txnJson(status: result == 'COMPLETED' ? 'COMPLETED' : 'PENDING_RECONCILIATION')),
      'transaction': txnJson(status: result == 'COMPLETED' ? 'COMPLETED' : 'PENDING_RECONCILIATION'),
    };

/// A rule-engine rejection exactly as the backend sends it (HTTP 422).
Map<String, dynamic> rejectionExtra({
  required int check,
  required String checkName,
  required String code,
  String detail = 'failed',
}) {
  const names = [
    'FARMER_ELIGIBLE',
    'DEALER_AUTHORIZED',
    'DEALER_IN_FARMER_ZONE',
    'PRODUCTS_APPROVED',
    'WITHIN_SEASON_LIMIT',
    'DEALER_HAS_STOCK',
    'BALANCE_SUFFICIENT',
  ];
  return {
    'check': check,
    'check_name': checkName,
    'order_id': 12,
    'order_status': 'REJECTED',
    'checks': [
      for (var i = 1; i <= names.length; i++)
        {
          'check': i,
          'name': names[i - 1],
          'result': i < check ? 'PASS' : (i == check ? 'FAIL' : 'SKIPPED'),
          if (i == check) 'code': code,
          if (i <= check) 'detail': i == check ? detail : 'ok',
        }
    ],
  };
}
