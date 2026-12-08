import 'dart:async';
import 'dart:convert';
import 'dart:io' show SocketException, HttpException;

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import 'models.dart';

/// An error from the backend (its `{"error": {code, message, ...}}` envelope) or from the
/// network. [message] is what the farmer should see: for rule-engine rejections it is the
/// backend's own reason, which is the heart of the project.
class ApiException implements Exception {
  /// HTTP status, or null when the server could not be reached at all.
  final int? statusCode;
  final String code;
  final String message;

  /// Every other field of the error envelope (`check`, `check_name`, `checks`, `order_id`,
  /// `order_status`, `attempts_remaining`, `out_of_stock`, ...).
  final Json details;

  ApiException(this.statusCode, this.code, this.message, [this.details = const {}]);

  factory ApiException.network([Object? cause]) => ApiException(null, 'NETWORK_ERROR',
      'Could not reach the Smart Krishok server. Check Wi-Fi and the server address in Settings.',
      {if (cause != null) 'cause': '$cause'});

  bool get isNetwork => statusCode == null;
  bool get isRuleRejection => statusCode == 422 && details.containsKey('check');
  int? get failedCheck => details['check'] is int ? details['check'] as int : null;
  String? get failedCheckName => details['check_name']?.toString();
  String? get orderStatus => details['order_status']?.toString();
  int? get orderId => details['order_id'] is int ? details['order_id'] as int : null;
  int? get attemptsRemaining => details['attempts_remaining'] is int ? details['attempts_remaining'] as int : null;

  /// The rule-engine trace: one entry per check with result PASS / FAIL / SKIPPED.
  List<Json> get checks => details['checks'] is List
      ? (details['checks'] as List).whereType<Map>().map((e) => e.cast<String, dynamic>()).toList()
      : const [];

  /// Parses any HTTP error response into an [ApiException].
  factory ApiException.fromResponse(int status, String body) {
    Object? decoded;
    try {
      decoded = body.isEmpty ? null : jsonDecode(body);
    } on FormatException {
      decoded = null;
    }
    if (decoded is Map && decoded['error'] is Map) {
      final e = (decoded['error'] as Map).cast<String, dynamic>();
      final details = Map<String, dynamic>.from(e)
        ..remove('code')
        ..remove('message');
      return ApiException(status, '${e['code'] ?? 'HTTP_$status'}', '${e['message'] ?? 'Request failed ($status)'}',
          details);
    }
    if (decoded is Map && decoded['detail'] != null) {
      // Plain FastAPI error (e.g. from the AI service).
      final d = decoded['detail'];
      final msg = d is String ? d : (d is List && d.isNotEmpty && d.first is Map ? '${d.first['msg']}' : '$d');
      return ApiException(status, 'HTTP_$status', msg);
    }
    return ApiException(status, 'HTTP_$status', _defaultMessage(status));
  }

  static String _defaultMessage(int status) => switch (status) {
        401 => 'Please log in again.',
        403 => 'Not allowed.',
        404 => 'Not found.',
        413 => 'The photo is too large.',
        503 => 'The service is not available right now. Please try again.',
        _ => 'Request failed ($status).',
      };

  @override
  String toString() => 'ApiException($statusCode, $code, $message)';
}

/// Thin client for the Smart Krishok backend (all business rules live there).
///
/// Weak-connection handling: requests that are safe to repeat (GETs, and POSTs that carry an
/// `Idempotency-Key`) are retried automatically with backoff on network errors and timeouts.
/// [connectionStatus] carries a human message while retrying so screens can show it.
class ApiClient {
  ApiClient({
    required String baseUrl,
    String? aiBaseUrl,
    http.Client? httpClient,
    this.timeout = const Duration(seconds: 20),
    this.retryDelays = const [Duration(seconds: 1), Duration(seconds: 3), Duration(seconds: 6)],
  })  : _http = httpClient ?? http.Client(),
        _baseUrl = normaliseBaseUrl(baseUrl),
        _aiBaseUrl = aiBaseUrl == null || aiBaseUrl.trim().isEmpty ? null : normaliseBaseUrl(aiBaseUrl);

  final http.Client _http;
  final Duration timeout;
  final List<Duration> retryDelays;
  String _baseUrl;
  String? _aiBaseUrl;
  String? token;

  /// Called on HTTP 401 for an authenticated request (token expired) so the app can log out.
  VoidCallback? onUnauthorized;

  /// Non-null while a request is being retried, e.g. "Weak connection, retrying (2 of 4)…".
  final ValueNotifier<String?> connectionStatus = ValueNotifier(null);

  String get baseUrl => _baseUrl;
  set baseUrl(String v) => _baseUrl = normaliseBaseUrl(v);

  /// The AI service: explicit address, or the backend host on port 8002.
  String get aiBaseUrl => _aiBaseUrl ?? deriveAiBaseUrl(_baseUrl);
  set aiBaseUrl(String? v) => _aiBaseUrl = v == null || v.trim().isEmpty ? null : normaliseBaseUrl(v);

  /// Accepts "192.168.0.10", "192.168.0.10:8000" or "http://192.168.0.10:8000/".
  static String normaliseBaseUrl(String input) {
    var s = input.trim();
    while (s.endsWith('/')) {
      s = s.substring(0, s.length - 1);
    }
    if (s.isEmpty) return s;
    if (!s.startsWith('http://') && !s.startsWith('https://')) s = 'http://$s';
    final uri = Uri.tryParse(s);
    if (uri != null && uri.host.isNotEmpty && !uri.hasPort) {
      s = '${uri.scheme}://${uri.host}:8000${uri.path}';
    }
    return s;
  }

  static String deriveAiBaseUrl(String backend) {
    final uri = Uri.tryParse(backend);
    if (uri == null || uri.host.isEmpty) return backend;
    return '${uri.scheme}://${uri.host}:8002';
  }

  // ------------------------------------------------------------------ core
  Map<String, String> _headers({bool json = true, Map<String, String>? extra}) => {
        'Accept': 'application/json',
        if (json) 'Content-Type': 'application/json',
        if (token != null) 'Authorization': 'Bearer $token',
        ...?extra,
      };

  Future<http.Response> _send(String method, String url,
      {Object? body, Map<String, String>? headers, required bool retryable}) async {
    final uri = Uri.parse(url);
    final attempts = retryable ? retryDelays.length + 1 : 1;
    Object? lastError;
    for (var attempt = 1; attempt <= attempts; attempt++) {
      try {
        final req = http.Request(method, uri)..headers.addAll(headers ?? _headers());
        if (body != null) req.body = jsonEncode(body);
        final streamed = await _http.send(req).timeout(timeout);
        final resp = await http.Response.fromStream(streamed).timeout(timeout);
        connectionStatus.value = null;
        return resp;
      } on TimeoutException catch (e) {
        lastError = e;
      } on SocketException catch (e) {
        lastError = e;
      } on HttpException catch (e) {
        lastError = e;
      } on http.ClientException catch (e) {
        lastError = e;
      }
      if (attempt < attempts) {
        connectionStatus.value = 'Weak connection, retrying (${attempt + 1} of $attempts)…';
        await Future<void>.delayed(retryDelays[attempt - 1]);
      }
    }
    connectionStatus.value = null;
    throw ApiException.network(lastError);
  }

  Object? _decode(http.Response r) {
    if (r.statusCode >= 400) {
      if (r.statusCode == 401 && token != null) onUnauthorized?.call();
      throw ApiException.fromResponse(r.statusCode, utf8.decode(r.bodyBytes));
    }
    if (r.bodyBytes.isEmpty) return null;
    try {
      return jsonDecode(utf8.decode(r.bodyBytes));
    } on FormatException {
      throw ApiException(r.statusCode, 'BAD_RESPONSE', 'The server sent an unreadable response.');
    }
  }

  Future<Object?> _get(String path, [Map<String, String>? query]) async {
    var url = '$_baseUrl$path';
    if (query != null && query.isNotEmpty) url += '?${Uri(queryParameters: query).query}';
    return _decode(await _send('GET', url, retryable: true));
  }

  Future<Object?> _post(String path, {Object? body, String? idempotencyKey}) async {
    final r = await _send('POST', '$_baseUrl$path',
        body: body,
        headers: _headers(extra: idempotencyKey == null ? null : {'Idempotency-Key': idempotencyKey}),
        retryable: idempotencyKey != null);
    return _decode(r);
  }

  Json _obj(Object? v) => (v as Map).cast<String, dynamic>();
  List<Json> _arr(Object? v) => (v as List).whereType<Map>().map((e) => e.cast<String, dynamic>()).toList();

  // ------------------------------------------------------------------ auth
  /// Farmers log in with their phone number. Refuses non-farmer accounts.
  Future<LoginResult> login(String phone, String password) async {
    final r = await _send('POST', '$_baseUrl/auth/login',
        body: {'username': phone.trim(), 'password': password}, headers: _headers(), retryable: false);
    final res = LoginResult.fromJson(_obj(_decode(r)));
    if (res.role != 'farmer') {
      throw ApiException(403, 'NOT_A_FARMER', 'This app is for farmers. Dealers should use the dealer app.');
    }
    token = res.token;
    return res;
  }

  /// `GET /health` — used by the Settings screen to test the server address.
  Future<Json> health() async => _obj(await _get('/health'));

  // ------------------------------------------------------------------ farmer
  Future<Farmer> me() async => Farmer.fromJson(_obj(await _get('/farmer/me')));
  Future<CardInfo> card() async => CardInfo.fromJson(_obj(await _get('/farmer/card')));
  Future<List<Scheme>> schemes() async => _arr(await _get('/schemes')).map(Scheme.fromJson).toList();
  Future<List<Dealer>> dealers() async => _arr(await _get('/farmer/dealers')).map(Dealer.fromJson).toList();
  Future<List<CatalogueItem>> catalogue(int dealerId) async =>
      _arr(await _get('/farmer/dealers/$dealerId/catalogue')).map(CatalogueItem.fromJson).toList();
  Future<List<Order>> orders() async => _arr(await _get('/farmer/orders')).map(Order.fromJson).toList();
  Future<List<Transaction>> transactions() async =>
      _arr(await _get('/farmer/transactions')).map(Transaction.fromJson).toList();
  Future<List<AppNotification>> notifications() async =>
      _arr(await _get('/farmer/notifications')).map(AppNotification.fromJson).toList();
  Future<void> markNotificationRead(int id) async => _post('/farmer/notifications/$id/read');

  // ------------------------------------------------------------------ orders & payment
  /// Places an order (rule checks 1–7). [idempotencyKey] lets a retry return the same order.
  Future<Order> createOrder({required int dealerId, required Map<int, int> items, required String idempotencyKey}) async {
    final body = {
      'dealer_id': dealerId,
      'items': [
        for (final e in items.entries)
          if (e.value > 0) {'product_id': e.key, 'quantity': e.value}
      ],
    };
    return Order.fromJson(_obj(await _post('/orders', body: body, idempotencyKey: idempotencyKey)));
  }

  Future<Order> getOrder(int id) async => Order.fromJson(_obj(await _get('/orders/$id')));
  Future<Transaction> getTransaction(String ref) async => Transaction.fromJson(_obj(await _get('/transactions/$ref')));
  Future<Order> cancelOrder(int id) async => Order.fromJson(_obj(await _post('/orders/$id/cancel')));

  /// Sends a fresh OTP to the farmer's own phone. Not retried automatically: every call
  /// issues a new code and the backend allows only five per order.
  Future<OtpIssued> requestOtp(int orderId) async => OtpIssued.fromJson(_obj(await _post('/orders/$orderId/otp')));

  /// Pays an order. The same [idempotencyKey] must be reused for every retry of this payment,
  /// so a retry after a dropped connection can never debit twice. Returns on HTTP 200
  /// (COMPLETED) and 202 (PENDING); throws [ApiException] otherwise.
  Future<PaymentResult> pay(int orderId, String otp, {required String idempotencyKey}) async {
    final r = await _send('POST', '$_baseUrl/orders/$orderId/pay',
        body: {'otp': otp.trim()},
        headers: _headers(extra: {'Idempotency-Key': idempotencyKey}),
        retryable: true);
    return PaymentResult.fromJson(_obj(_decode(r)));
  }

  /// DEMO ONLY: reads the latest OTP "sent" to a phone from the backend SMS outbox.
  Future<String> debugLatestOtp(String phone) async {
    final j = _obj(await _get('/debug/otp/latest', {'phone': phone}));
    return '${j['otp']}';
  }

  // ------------------------------------------------------------------ AI service
  /// Uploads a leaf photo to the AI service. The farmer's token is forwarded so the result
  /// includes approved, in-zone, in-stock products for the remedy.
  Future<Diagnosis> diagnoseLeaf(List<int> imageBytes, {String filename = 'leaf.jpg', int? farmerId}) async {
    final req = http.MultipartRequest('POST', Uri.parse('$aiBaseUrl/disease/predict'))
      ..headers.addAll({'Accept': 'application/json', if (token != null) 'Authorization': 'Bearer $token'})
      ..files.add(http.MultipartFile.fromBytes('image', imageBytes, filename: filename));
    if (farmerId != null) req.fields['farmer_id'] = '$farmerId';
    http.Response r;
    try {
      // Generous timeout: model inference plus a weak uplink.
      r = await http.Response.fromStream(await _http.send(req).timeout(timeout * 3)).timeout(timeout * 3);
    } on TimeoutException catch (e) {
      throw ApiException.network(e);
    } on SocketException catch (e) {
      throw ApiException.network(e);
    } on http.ClientException catch (e) {
      throw ApiException.network(e);
    }
    if (r.statusCode >= 400) throw ApiException.fromResponse(r.statusCode, utf8.decode(r.bodyBytes));
    return Diagnosis.fromJson(_obj(jsonDecode(utf8.decode(r.bodyBytes))));
  }

  /// Weather alerts for the farmer's zone from the AI service (rules over a forecast API).
  Future<WeatherReport> weather({double? lat, double? lon, String? zone, String? demoScenario}) async {
    final q = {
      if (lat != null) 'lat': '$lat',
      if (lon != null) 'lon': '$lon',
      'zone': ?zone,
      'demo_scenario': ?demoScenario,
    };
    final url = '$aiBaseUrl/weather/alerts${q.isEmpty ? '' : '?${Uri(queryParameters: q).query}'}';
    final r = await _send('GET', url, headers: {'Accept': 'application/json'}, retryable: true);
    if (r.statusCode == 503) {
      // The service answers 503 with status "unavailable" when the forecast API is down.
      try {
        return WeatherReport.fromJson(_obj(jsonDecode(utf8.decode(r.bodyBytes))));
      } catch (_) {
        throw ApiException.fromResponse(503, utf8.decode(r.bodyBytes));
      }
    }
    if (r.statusCode >= 400) throw ApiException.fromResponse(r.statusCode, utf8.decode(r.bodyBytes));
    return WeatherReport.fromJson(_obj(jsonDecode(utf8.decode(r.bodyBytes))));
  }
}
