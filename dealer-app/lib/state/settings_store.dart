import 'dart:convert';

import 'package:shared_preferences/shared_preferences.dart';

/// A payment that was sent but whose outcome this phone never saw (the app was
/// closed or the connection dropped). On the next start the app checks the
/// order on the server before letting anyone pay again.
class UnresolvedPayment {
  UnresolvedPayment({
    required this.orderId,
    required this.orderNo,
    required this.idempotencyKey,
    required this.startedAt,
  });

  factory UnresolvedPayment.fromJson(Map<String, dynamic> j) => UnresolvedPayment(
        orderId: j['order_id'] as int,
        orderNo: (j['order_no'] ?? '').toString(),
        idempotencyKey: j['idempotency_key'] as String,
        startedAt: DateTime.tryParse((j['started_at'] ?? '').toString()) ?? DateTime.now(),
      );

  final int orderId;
  final String orderNo;
  final String idempotencyKey;
  final DateTime startedAt;

  Map<String, dynamic> toJson() => {
        'order_id': orderId,
        'order_no': orderNo,
        'idempotency_key': idempotencyKey,
        'started_at': startedAt.toIso8601String(),
      };
}

/// Everything the app keeps on the phone between runs.
class SettingsStore {
  SettingsStore(this._prefs);

  static Future<SettingsStore> load() async => SettingsStore(await SharedPreferences.getInstance());

  final SharedPreferences _prefs;

  static const _kBaseUrl = 'base_url';
  static const _kToken = 'token';
  static const _kLastPhone = 'last_phone';
  static const _kDemoMode = 'demo_mode';
  static const _kUnresolved = 'unresolved_payments';

  String? get baseUrl => _prefs.getString(_kBaseUrl);
  Future<void> setBaseUrl(String v) => _prefs.setString(_kBaseUrl, v);

  String? get token => _prefs.getString(_kToken);
  Future<void> setToken(String? v) => v == null ? _prefs.remove(_kToken) : _prefs.setString(_kToken, v);

  String? get lastPhone => _prefs.getString(_kLastPhone);
  Future<void> setLastPhone(String v) => _prefs.setString(_kLastPhone, v);

  /// Shows the "Fetch demo OTP" button on the OTP screen. Off by default.
  bool get demoMode => _prefs.getBool(_kDemoMode) ?? false;
  Future<void> setDemoMode(bool v) => _prefs.setBool(_kDemoMode, v);

  List<UnresolvedPayment> get unresolvedPayments {
    final raw = _prefs.getString(_kUnresolved);
    if (raw == null) return [];
    try {
      return (jsonDecode(raw) as List)
          .whereType<Map>()
          .map((m) => UnresolvedPayment.fromJson(m.cast<String, dynamic>()))
          .toList();
    } on Object {
      return [];
    }
  }

  Future<void> _saveUnresolved(List<UnresolvedPayment> list) =>
      _prefs.setString(_kUnresolved, jsonEncode(list.map((p) => p.toJson()).toList()));

  Future<void> addUnresolved(UnresolvedPayment p) async {
    final list = unresolvedPayments.where((x) => x.orderId != p.orderId).toList()..add(p);
    await _saveUnresolved(list);
  }

  Future<void> removeUnresolved(int orderId) async {
    await _saveUnresolved(unresolvedPayments.where((x) => x.orderId != orderId).toList());
  }
}
