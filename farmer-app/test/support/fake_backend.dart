// An in-memory stand-in for the Smart Krishok FastAPI backend, speaking the same JSON shapes
// as backend/API.md, so the client and the screens can be tested without a server.
import 'dart:convert';

import 'package:farmer_app/api/money.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class FakeBackend {
  FakeBackend() {
    client = MockClient(_handle);
  }

  late final MockClient client;

  // ---- test controls
  /// Requests made, as "METHOD /path".
  final List<String> calls = [];

  /// Idempotency-Key header of every /pay request, in order.
  final List<String?> payKeys = [];

  /// Idempotency-Key header of every POST /orders request, in order.
  final List<String?> orderKeys = [];

  /// Throw a network error for the next N requests whose "METHOD /path" starts with the key.
  final Map<String, int> failNext = {};

  /// Process the next /pay fully, then drop the response (the classic lost-reply case).
  bool dropNextPayResponse = false;

  /// Make /pay return 202 PENDING (bank result unknown).
  bool bankUnknown = false;

  String currentOtp = '123456';
  Money balance = Money.parse('5000.00');
  int otpFailures = 0;

  final Map<String, Map<String, dynamic>> _ordersByKey = {};
  final Map<int, Map<String, dynamic>> orders = {};
  final Map<String, Map<String, dynamic>> _txnByPayKey = {};
  int _nextOrderId = 12;

  static const token = 'test-token';

  final zone = {'id': 1, 'code': 'SVR', 'name': 'Savar', 'district': 'Dhaka', 'division': 'Dhaka', 'latitude': 23.85, 'longitude': 90.26};

  List<Map<String, dynamic>> get catalogue => [
        {
          'product_id': 1, 'sku': 'FRT-UREA', 'name': 'Urea', 'name_bn': 'ইউরিয়া', 'category': 'FERTILISER',
          'unit': 'bag (50 kg)', 'unit_price': '1350.00', 'in_stock': 40, 'season_limit': 4,
          'already_bought': 0, 'remaining_limit': 4,
        },
        {
          'product_id': 12, 'sku': 'PST-MANC', 'name': 'Mancozeb 80 WP', 'name_bn': null, 'category': 'PESTICIDE',
          'unit': 'packet (500 g)', 'unit_price': '260.00', 'in_stock': 0, 'season_limit': 3,
          'already_bought': 0, 'remaining_limit': 3,
        },
      ];

  Map<String, dynamic> get card => {
        'id': 1, 'card_number': 'SK-0001-0001', 'scheme_id': 1, 'status': 'ACTIVE',
        'balance': balance.toApiString(), 'held_amount': '0.00', 'available_balance': balance.toApiString(),
      };

  Map<String, dynamic> get farmer => {
        'id': 1, 'nid': '1990123456789', 'name': 'Rafiqul Islam', 'name_bn': null, 'phone': '01811000001',
        'has_smartphone': true, 'zone_id': 1, 'zone': zone, 'village': 'Bhakurta', 'land_acres': '1.50',
        'crops': ['rice'], 'status': 'ACTIVE', 'card': card,
      };

  // ---- helpers
  http.Response _json(Object body, [int status = 200, Map<String, String> headers = const {}]) =>
      http.Response(jsonEncode(body), status, headers: {'content-type': 'application/json; charset=utf-8', ...headers});

  http.Response _error(int status, String code, String message, [Map<String, dynamic> extra = const {}]) =>
      _json({'error': {'code': code, 'message': message, ...extra}}, status);

  List<Map<String, dynamic>> _trace(int failAt, String code, String detail) {
    const names = ['FARMER_ELIGIBLE', 'DEALER_AUTHORIZED', 'DEALER_IN_FARMER_ZONE', 'PRODUCTS_APPROVED',
      'WITHIN_SEASON_LIMIT', 'DEALER_HAS_STOCK', 'BALANCE_SUFFICIENT', 'OTP_VALID'];
    return [
      for (var n = 1; n <= 8; n++)
        if (n < failAt)
          {'check': n, 'name': names[n - 1], 'result': 'PASS'}
        else if (n == failAt)
          {'check': n, 'name': names[n - 1], 'result': 'FAIL', 'code': code, 'detail': detail}
        else
          {'check': n, 'name': names[n - 1], 'result': 'SKIPPED'}
    ];
  }

  Future<http.Response> _handle(http.Request req) async {
    final path = req.url.path;
    final sig = '${req.method} $path';
    calls.add(sig);
    for (final k in failNext.keys.toList()) {
      if (sig.startsWith(k) && failNext[k]! > 0) {
        failNext[k] = failNext[k]! - 1;
        throw http.ClientException('Connection reset by peer', req.url);
      }
    }

    if (sig == 'GET /health') return _json({'status': 'ok'});
    if (sig == 'POST /auth/login') {
      final b = jsonDecode(req.body) as Map;
      if (b['username'] == '01811000001' && b['password'] == 'farmer123') {
        return _json({'access_token': token, 'token_type': 'bearer', 'role': 'farmer', 'user_id': 3,
          'farmer_id': 1, 'dealer_id': null, 'full_name': 'Rafiqul Islam'});
      }
      if (b['username'] == '01711000001') {
        return _json({'access_token': 'd', 'token_type': 'bearer', 'role': 'dealer', 'user_id': 9,
          'farmer_id': null, 'dealer_id': 1, 'full_name': 'Karim'});
      }
      return _error(401, 'INVALID_CREDENTIALS', 'Wrong phone number or password');
    }
    if (sig == 'GET /debug/otp/latest') return _json({'phone': req.url.queryParameters['phone'], 'otp': currentOtp});

    if (req.headers['Authorization'] != 'Bearer $token') {
      return _error(401, 'UNAUTHENTICATED', 'Not authenticated');
    }

    switch (sig) {
      case 'GET /farmer/me':
        return _json(farmer);
      case 'GET /farmer/card':
        return _json(card);
      case 'GET /schemes':
        return _json([
          {'id': 1, 'code': 'AMAN-26', 'name': 'Aman 2026 Input Subsidy', 'season': 'Aman 2026',
            'start_date': '2026-07-01', 'end_date': '2026-12-31', 'subsidy_amount': '5000.00', 'status': 'ACTIVE',
            'products': [
              {'product_id': 1, 'max_qty_per_season': 4, 'product': {'name': 'Urea', 'unit': 'bag (50 kg)'}},
            ]},
        ]);
      case 'GET /farmer/dealers':
        return _json([
          {'id': 1, 'name': 'Karim Uddin', 'shop_name': 'Karim Krishi Bitan', 'phone': '01711000001',
            'license_no': 'L-1', 'zone_id': 1, 'zone': zone, 'address': 'Savar Bazar', 'authorization_status': 'AUTHORIZED'},
        ]);
      case 'GET /farmer/dealers/1/catalogue':
        return _json(catalogue);
      case 'GET /farmer/dealers/4/catalogue':
        return _error(403, 'DEALER_OUT_OF_ZONE', 'You can only buy from dealers in your own zone');
      case 'GET /farmer/orders':
        return _json(orders.values.toList().reversed.toList());
      case 'GET /farmer/transactions':
        return _json([]);
      case 'GET /farmer/notifications':
        return _json([]);
      case 'POST /orders':
        return _createOrder(req);
    }

    final m = RegExp(r'^/orders/(\d+)(?:/(otp|pay|cancel))?$').firstMatch(path);
    if (m != null) {
      final order = orders[int.parse(m.group(1)!)];
      if (order == null) return _error(404, 'NOT_FOUND', 'Order not found');
      switch ((req.method, m.group(2))) {
        case ('GET', null):
          return _json(order);
        case ('POST', 'otp'):
          if (order['status'] != 'PENDING_PAYMENT') return _error(409, 'ORDER_NOT_PAYABLE', 'Order is ${order['status']}');
          return _json({'order_id': order['id'], 'sent_to': '018*****001', 'expires_at': '2026-12-08T13:00:00Z',
            'expires_in_seconds': 180, 'max_attempts': 3});
        case ('POST', 'pay'):
          return _pay(req, order);
        case ('POST', 'cancel'):
          order['status'] = 'CANCELLED';
          return _json(order);
      }
    }
    return _error(404, 'NOT_FOUND', 'No route $sig');
  }

  http.Response _createOrder(http.Request req) {
    final key = req.headers['Idempotency-Key'];
    orderKeys.add(key);
    if (key != null && _ordersByKey.containsKey(key)) return _json(_ordersByKey[key]!, 200);
    final body = jsonDecode(req.body) as Map;
    final items = (body['items'] as List).cast<Map>();
    final cat = {for (final c in catalogue) c['product_id']: c};
    var total = Money.zero;
    final lines = <Map<String, dynamic>>[];
    for (final it in items) {
      final c = cat[it['product_id']]!;
      final q = it['quantity'] as int;
      if (q > (c['remaining_limit'] as int)) {
        return _error(422, 'SEASON_LIMIT_EXCEEDED', 'Season limit for ${c['name']} exceeded',
            {'check': 5, 'check_name': 'WITHIN_SEASON_LIMIT', 'order_id': 99, 'order_status': 'REJECTED',
              'checks': _trace(5, 'SEASON_LIMIT_EXCEEDED', 'limit exceeded')});
      }
      if (q > (c['in_stock'] as int)) {
        return _error(422, 'OUT_OF_STOCK', 'Dealer does not have enough stock: ${c['name']}',
            {'check': 6, 'check_name': 'DEALER_HAS_STOCK', 'order_id': 99, 'order_status': 'REJECTED',
              'checks': _trace(6, 'OUT_OF_STOCK', 'not enough stock')});
      }
      final price = Money.parse(c['unit_price'] as String);
      total += price.times(q);
      lines.add({'product_id': c['product_id'], 'product_name': c['name'], 'unit': c['unit'], 'quantity': q,
        'unit_price': c['unit_price'], 'line_total': price.times(q).toApiString()});
    }
    final id = _nextOrderId++;
    final order = <String, dynamic>{
      'id': id, 'order_no': 'ORD-261208-$id', 'farmer_id': 1, 'farmer_name': 'Rafiqul Islam',
      'farmer_phone_masked': '018*****001', 'dealer_id': body['dealer_id'], 'dealer_shop_name': 'Karim Krishi Bitan',
      'scheme_id': 1, 'channel': 'FARMER_APP', 'status': 'PENDING_PAYMENT', 'total_amount': total.toApiString(),
      'rejection_code': null, 'rejection_reason': null, 'items': lines, 'created_at': '2026-12-08T12:58:00Z',
      'paid_at': null, 'fulfilled_at': null, 'transaction': null,
    };
    orders[id] = order;
    if (key != null) _ordersByKey[key] = order;
    return _json(order, 201);
  }

  http.Response _paymentBody(Map<String, dynamic> order, Map<String, dynamic> txn, {required bool replay}) {
    final pending = txn['status'] == 'PENDING_RECONCILIATION';
    return _json({
      'result': pending ? 'PENDING' : 'COMPLETED',
      'message': pending ? 'Bank confirmation pending. Do NOT pay again.' : 'Payment successful. Dealer may hand over the goods.',
      'idempotent_replay': replay,
      'order': order,
      'transaction': txn,
    }, pending ? 202 : 200, {'Idempotent-Replay': '$replay'});
  }

  http.Response _pay(http.Request req, Map<String, dynamic> order) {
    final key = req.headers['Idempotency-Key'];
    payKeys.add(key);
    if (key == null || key.length < 8) {
      return _error(400, 'IDEMPOTENCY_KEY_REQUIRED', 'Send a unique Idempotency-Key header');
    }
    if (_txnByPayKey.containsKey(key)) return _paymentBody(order, _txnByPayKey[key]!, replay: true);
    if (order['transaction'] != null) {
      return _error(409, 'ORDER_ALREADY_PAID', 'This order is already paid');
    }
    if (order['status'] != 'PENDING_PAYMENT') return _error(409, 'ORDER_NOT_PAYABLE', 'Order is ${order['status']}');
    final otp = (jsonDecode(req.body) as Map)['otp'];
    if (otp != currentOtp) {
      otpFailures++;
      if (otpFailures >= 3) {
        order['status'] = 'REJECTED';
        order['rejection_code'] = 'OTP_LOCKED';
        order['rejection_reason'] = 'Too many wrong codes. This order is locked.';
        return _error(422, 'OTP_LOCKED', 'Too many wrong codes. This order is locked.',
            {'check': 8, 'check_name': 'OTP_VALID', 'order_id': order['id'], 'order_status': 'REJECTED',
              'checks': _trace(8, 'OTP_LOCKED', 'locked')});
      }
      return _error(422, 'OTP_INVALID', 'The one-time password is wrong',
          {'check': 8, 'check_name': 'OTP_VALID', 'order_id': order['id'], 'order_status': 'PENDING_PAYMENT',
            'attempts_remaining': 3 - otpFailures, 'checks': _trace(8, 'OTP_INVALID', 'wrong code')});
    }
    final amount = Money.parse(order['total_amount'] as String);
    final txn = <String, dynamic>{
      'id': 29, 'txn_ref': 'TXN-261208125431-CFECAB', 'type': 'PURCHASE', 'order_id': order['id'], 'farmer_id': 1,
      'dealer_id': 1, 'amount': amount.toApiString(), 'failure_code': null, 'failure_reason': null,
      'created_at': '2026-12-08T12:59:00Z', 'completed_at': null,
    };
    if (bankUnknown) {
      txn['status'] = 'PENDING_RECONCILIATION';
      txn['balance_after'] = null;
      order['status'] = 'PENDING_RECONCILIATION';
    } else {
      balance -= amount;
      txn['status'] = 'COMPLETED';
      txn['balance_after'] = balance.toApiString();
      txn['completed_at'] = '2026-12-08T12:59:01Z';
      order['status'] = 'PAID';
      order['paid_at'] = '2026-12-08T12:59:01Z';
    }
    order['transaction'] = txn;
    _txnByPayKey[key] = txn;
    if (dropNextPayResponse) {
      dropNextPayResponse = false;
      throw http.ClientException('Connection closed before full header was received', req.url);
    }
    return _paymentBody(order, txn, replay: false);
  }
}
