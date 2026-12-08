import 'dart:async';
import 'dart:convert';
import 'dart:io' show SocketException, HttpException;
import 'dart:math';

import 'package:http/http.dart' as http;

import 'models.dart';

/// The backend refused the request and said why.
///
/// Every backend error uses one envelope: `{"error": {"code", "message", ...}}`.
/// [message] is written for people and is shown as-is: the rejection reasons
/// are the point of the system. Code branches on [code].
class ApiException implements Exception {
  ApiException({
    required this.statusCode,
    required this.code,
    required this.message,
    this.details = const {},
  });

  /// Builds an exception from any error response, including ones that are not
  /// in the envelope (a proxy page, an empty body).
  factory ApiException.fromResponse(int statusCode, String body) {
    Object? decoded;
    try {
      decoded = body.isEmpty ? null : jsonDecode(body);
    } on FormatException {
      decoded = null;
    }
    if (decoded is Map && decoded['error'] is Map) {
      final e = (decoded['error'] as Map).cast<String, dynamic>();
      return ApiException(
        statusCode: statusCode,
        code: (e['code'] ?? 'HTTP_$statusCode').toString(),
        message: (e['message'] ?? 'The server refused the request (HTTP $statusCode).').toString(),
        details: e,
      );
    }
    // FastAPI's default shape, in case anything slips past the envelope.
    if (decoded is Map && decoded['detail'] != null) {
      return ApiException(
        statusCode: statusCode,
        code: 'HTTP_$statusCode',
        message: decoded['detail'].toString(),
        details: decoded.cast<String, dynamic>(),
      );
    }
    return ApiException(
      statusCode: statusCode,
      code: 'HTTP_$statusCode',
      message: 'The server returned an unexpected response (HTTP $statusCode).',
    );
  }

  final int statusCode;
  final String code;
  final String message;

  /// The whole `error` object, including rule-engine extras.
  final Map<String, dynamic> details;

  /// 1–8 when the rule engine rejected the request.
  int? get check => details['check'] is int ? details['check'] as int : null;
  String? get checkName => details['check_name']?.toString();
  int? get orderId => details['order_id'] is int ? details['order_id'] as int : null;
  String? get orderStatus => details['order_status']?.toString();
  int? get attemptsRemaining =>
      details['attempts_remaining'] is int ? details['attempts_remaining'] as int : null;

  List<RuleCheck> get checks => details['checks'] is List
      ? (details['checks'] as List)
          .whereType<Map>()
          .map((m) => RuleCheck.fromJson(m.cast<String, dynamic>()))
          .toList()
      : const [];

  bool get isRuleRejection => statusCode == 422 && check != null;
  bool get isAuthError => statusCode == 401;

  /// The order is finished as REJECTED and a new one must be started.
  bool get orderRejected => orderStatus == 'REJECTED' || code == 'OTP_LOCKED';

  @override
  String toString() => 'ApiException($statusCode $code: $message)';
}

/// The request may not have reached the server, or the answer did not reach us.
///
/// For a payment this means the outcome is UNKNOWN, not failed. The caller must
/// retry with the same idempotency key or check the order status, never start
/// a fresh payment.
class NetworkException implements Exception {
  NetworkException(this.message, {this.cause});

  final String message;
  final Object? cause;

  @override
  String toString() => 'NetworkException($message)';
}

/// A random UUID v4, used as the `Idempotency-Key`.
String newIdempotencyKey([Random? random]) {
  final r = random ?? Random.secure();
  final b = List<int>.generate(16, (_) => r.nextInt(256));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  String hex(int from, int to) =>
      b.sublist(from, to).map((x) => x.toRadixString(16).padLeft(2, '0')).join();
  return '${hex(0, 4)}-${hex(4, 6)}-${hex(6, 8)}-${hex(8, 10)}-${hex(10, 16)}';
}

/// Normalises what a person types into a base URL: `192.168.0.10` becomes
/// `http://192.168.0.10:8000`.
String normaliseBaseUrl(String input) {
  var s = input.trim();
  if (s.isEmpty) return s;
  if (!s.startsWith('http://') && !s.startsWith('https://')) s = 'http://$s';
  while (s.endsWith('/')) {
    s = s.substring(0, s.length - 1);
  }
  final uri = Uri.tryParse(s);
  if (uri != null && uri.host.isNotEmpty && !uri.hasPort) {
    s = '${uri.scheme}://${uri.host}:8000${uri.path}';
  }
  return s;
}

/// Thin client for the Smart Krishok backend. It holds no business rules.
///
/// Reads are retried on network failure. Writes are retried only when the
/// backend can recognise a repeat: order creation and payment carry an
/// `Idempotency-Key` that stays the same across retries, so a retry can never
/// create a second order or debit the farmer twice.
class ApiClient {
  ApiClient({
    required String baseUrl,
    http.Client? httpClient,
    this.timeout = const Duration(seconds: 15),
    this.retryDelays = const [Duration(seconds: 1), Duration(seconds: 3)],
  })  : _baseUrl = normaliseBaseUrl(baseUrl),
        _http = httpClient ?? http.Client();

  String _baseUrl;
  final http.Client _http;
  final Duration timeout;

  /// Waits between retries of a retry-safe request. Its length is the number
  /// of retries.
  final List<Duration> retryDelays;

  String? token;

  /// Called when the backend says the session is no longer valid.
  void Function()? onUnauthorized;

  String get baseUrl => _baseUrl;
  set baseUrl(String value) => _baseUrl = normaliseBaseUrl(value);

  Uri _uri(String path, [Map<String, String?>? query]) {
    final q = <String, String>{
      for (final e in (query ?? const <String, String?>{}).entries)
        if (e.value != null && e.value!.isNotEmpty) e.key: e.value!,
    };
    return Uri.parse('$_baseUrl$path').replace(queryParameters: q.isEmpty ? null : q);
  }

  Map<String, String> _headers({String? idempotencyKey, bool json = false}) => {
        'Accept': 'application/json',
        if (json) 'Content-Type': 'application/json',
        if (token != null) 'Authorization': 'Bearer $token',
        'Idempotency-Key': ?idempotencyKey,
      };

  Future<http.Response> _send(
    String method,
    String path, {
    Map<String, String?>? query,
    Object? body,
    String? idempotencyKey,
    bool retrySafe = false,
  }) async {
    final attempts = retrySafe ? retryDelays.length + 1 : 1;
    NetworkException? last;
    for (var i = 0; i < attempts; i++) {
      if (i > 0) await Future<void>.delayed(retryDelays[i - 1]);
      try {
        final req = http.Request(method, _uri(path, query))
          ..headers.addAll(_headers(idempotencyKey: idempotencyKey, json: body != null));
        if (body != null) req.body = jsonEncode(body);
        final streamed = await _http.send(req).timeout(timeout);
        final res = await http.Response.fromStream(streamed).timeout(timeout);
        if (res.statusCode == 401) onUnauthorized?.call();
        return res;
      } on TimeoutException catch (e) {
        last = NetworkException('The server did not answer in time. The connection may be weak.', cause: e);
      } on SocketException catch (e) {
        last = NetworkException('Cannot reach the server at $_baseUrl. Check Wi-Fi and the server address.',
            cause: e);
      } on http.ClientException catch (e) {
        last = NetworkException('Connection to the server failed: ${e.message}', cause: e);
      } on HttpException catch (e) {
        last = NetworkException('Connection to the server failed: ${e.message}', cause: e);
      }
    }
    throw last!;
  }

  dynamic _decode(http.Response res) {
    if (res.statusCode >= 200 && res.statusCode < 300) {
      if (res.body.isEmpty) return null;
      try {
        return jsonDecode(utf8.decode(res.bodyBytes));
      } on FormatException {
        throw ApiException(
          statusCode: res.statusCode,
          code: 'BAD_RESPONSE',
          message: 'The server sent a response this app cannot read. Is the address pointing at the Smart Krishok API?',
        );
      }
    }
    throw ApiException.fromResponse(res.statusCode, utf8.decode(res.bodyBytes, allowMalformed: true));
  }

  Future<Map<String, dynamic>> _getMap(String path, [Map<String, String?>? query]) async =>
      (_decode(await _send('GET', path, query: query, retrySafe: true)) as Map).cast<String, dynamic>();

  Future<List<Map<String, dynamic>>> _getList(String path, [Map<String, String?>? query]) async =>
      (_decode(await _send('GET', path, query: query, retrySafe: true)) as List)
          .whereType<Map>()
          .map((m) => m.cast<String, dynamic>())
          .toList();

  // ---------------------------------------------------------------- system

  /// `GET /health`. Used by the server-address screen.
  Future<Map<String, dynamic>> health() async =>
      (_decode(await _send('GET', '/health')) as Map).cast<String, dynamic>();

  /// Checks a candidate server address without switching to it.
  Future<Map<String, dynamic>> probeHealth(String candidateBaseUrl,
      {Duration timeout = const Duration(seconds: 6)}) async {
    final url = '${normaliseBaseUrl(candidateBaseUrl)}/health';
    try {
      final res = await _http.get(Uri.parse(url), headers: const {'Accept': 'application/json'}).timeout(timeout);
      return (_decode(res) as Map).cast<String, dynamic>();
    } on TimeoutException catch (e) {
      throw NetworkException('No answer from $candidateBaseUrl. Check the address and that the phone is on the same Wi-Fi.', cause: e);
    } on SocketException catch (e) {
      throw NetworkException('Cannot reach $candidateBaseUrl. Check the address and that the phone is on the same Wi-Fi.', cause: e);
    } on http.ClientException catch (e) {
      throw NetworkException('Cannot reach $candidateBaseUrl: ${e.message}', cause: e);
    }
  }

  // ------------------------------------------------------------------ auth

  Future<LoginResult> login(String phone, String password) async {
    final res = await _send('POST', '/auth/login', body: {'username': phone.trim(), 'password': password});
    final r = LoginResult.fromJson((_decode(res) as Map).cast<String, dynamic>());
    if (r.role != 'dealer') {
      throw ApiException(
        statusCode: 403,
        code: 'NOT_A_DEALER',
        message: 'This account is a ${r.role} account. Please sign in with a dealer account.',
      );
    }
    token = r.accessToken;
    return r;
  }

  Future<Dealer> me() async => Dealer.fromJson(await _getMap('/dealer/me'));

  // --------------------------------------------------- Flow B: at the counter

  Future<List<FarmerMatch>> lookupFarmer(String q) async =>
      (await _getList('/dealer/farmers/lookup', {'q': q.trim()})).map(FarmerMatch.fromJson).toList();

  Future<List<CatalogueItem>> farmerCatalogue(int farmerId) async =>
      (await _getList('/dealer/farmers/$farmerId/catalogue')).map(CatalogueItem.fromJson).toList();

  /// `POST /orders` on the farmer's behalf. Runs rule checks 1–7 on the server.
  /// Pass the same [idempotencyKey] when retrying the same order.
  Future<Order> createOrder({
    required int farmerId,
    required Map<int, int> quantities,
    required String idempotencyKey,
  }) async {
    final res = await _send(
      'POST',
      '/orders',
      body: {
        'farmer_id': farmerId,
        'items': [
          for (final e in quantities.entries)
            if (e.value > 0) {'product_id': e.key, 'quantity': e.value},
        ],
      },
      idempotencyKey: idempotencyKey,
      retrySafe: true,
    );
    return Order.fromJson((_decode(res) as Map).cast<String, dynamic>());
  }

  Future<Order> getOrder(int orderId) async => Order.fromJson(await _getMap('/orders/$orderId'));

  /// Sends a one-time password to the FARMER's own phone. Not retried
  /// automatically: each call issues a new code and the backend caps them.
  Future<OtpIssued> requestOtp(int orderId) async =>
      OtpIssued.fromJson((_decode(await _send('POST', '/orders/$orderId/otp')) as Map).cast<String, dynamic>());

  /// `POST /orders/{id}/pay`. Runs rule checks 1–8 and settles.
  ///
  /// The same [idempotencyKey] must be used for every retry of one payment
  /// attempt; the backend then replays the original result instead of
  /// debiting again. Network failures are retried here with that same key; if
  /// they persist, [NetworkException] means the outcome is unknown.
  Future<PaymentResult> pay({
    required int orderId,
    required String otp,
    required String idempotencyKey,
  }) async {
    final res = await _send(
      'POST',
      '/orders/$orderId/pay',
      body: {'otp': otp.trim()},
      idempotencyKey: idempotencyKey,
      retrySafe: true,
    );
    final map = (_decode(res) as Map).cast<String, dynamic>();
    return PaymentResult.fromJson(map, replayHeader: res.headers['idempotent-replay'] == 'true');
  }

  Future<Order> cancelOrder(int orderId) async =>
      Order.fromJson((_decode(await _send('POST', '/orders/$orderId/cancel')) as Map).cast<String, dynamic>());

  /// Goods handed over. Safe to retry: fulfilling twice is refused, not repeated.
  Future<Order> fulfilOrder(int orderId) async =>
      Order.fromJson((_decode(await _send('POST', '/orders/$orderId/fulfil')) as Map).cast<String, dynamic>());

  Future<Txn> getTransaction(String txnRef) async => Txn.fromJson(await _getMap('/transactions/$txnRef'));

  // ------------------------------------------------------------ shop views

  Future<List<Order>> dealerOrders({String? status, int limit = 100}) async =>
      (await _getList('/dealer/orders', {'status': status, 'limit': '$limit'})).map(Order.fromJson).toList();

  Future<List<Txn>> dealerTransactions({int limit = 200}) async =>
      (await _getList('/dealer/transactions', {'limit': '$limit'})).map(Txn.fromJson).toList();

  Future<List<StockItem>> stock() async => (await _getList('/dealer/stock')).map(StockItem.fromJson).toList();

  /// Sets an absolute quantity. Idempotent by nature, so it is retried.
  Future<StockItem> setStock(int productId, int quantity) async {
    final res = await _send('PUT', '/dealer/stock/$productId', body: {'quantity': quantity}, retrySafe: true);
    return StockItem.fromJson((_decode(res) as Map).cast<String, dynamic>());
  }

  Future<List<AppNotification>> restockAlerts() async =>
      (await _getList('/dealer/restock-alerts')).map(AppNotification.fromJson).toList();

  Future<List<AppNotification>> notifications({String? kind, int limit = 50}) async =>
      (await _getList('/dealer/notifications', {'kind': kind, 'limit': '$limit'}))
          .map(AppNotification.fromJson)
          .toList();

  Future<void> markNotificationRead(int id) async {
    _decode(await _send('POST', '/dealer/notifications/$id/read'));
  }

  // ------------------------------------------------------------- demo only

  /// DEMO ONLY: reads the OTP the backend "sent" to the farmer for [orderId]
  /// from the SMS outbox, since the demo has no real SMS gateway.
  /// Returns null when there is none.
  Future<String?> debugOtpForOrder(int orderId) async {
    final rows = await _getList('/debug/sms', {'limit': '200'});
    for (final r in rows) {
      final n = AppNotification.fromJson(r);
      if (n.kind == 'OTP' && n.relatedOrderId == orderId) {
        final m = RegExp(r'\b(\d{4,8})\b').firstMatch(n.message);
        if (m != null) return m.group(1);
      }
    }
    return null;
  }

  void close() => _http.close();
}
