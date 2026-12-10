import 'package:flutter/widgets.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../api/api_client.dart';
import '../api/models.dart';
import 'payment_controller.dart';

/// Idempotency keys persisted on the phone, so a payment interrupted by a dropped
/// connection or a closed app is retried with the same key.
class PrefsPaymentKeyStore implements PaymentKeyStore {
  PrefsPaymentKeyStore(this.prefs);
  final SharedPreferences prefs;
  static const _prefix = 'paykey.';

  @override
  String? keyFor(int orderId) => prefs.getString('$_prefix$orderId');
  @override
  Future<void> save(int orderId, String key) => prefs.setString('$_prefix$orderId', key);
  @override
  Future<void> remove(int orderId) => prefs.remove('$_prefix$orderId');
  @override
  List<int> unresolvedOrders() => prefs
      .getKeys()
      .where((k) => k.startsWith(_prefix))
      .map((k) => int.tryParse(k.substring(_prefix.length)))
      .whereType<int>()
      .toList();
}

class AppState extends ChangeNotifier {
  AppState({required this.prefs, required this.api}) : payments = PaymentController(api, PrefsPaymentKeyStore(prefs)) {
    api.onUnauthorized = () {
      if (isLoggedIn) logout(expired: true);
    };
  }

  final SharedPreferences prefs;
  final ApiClient api;
  final PaymentController payments;

  Farmer? farmer;
  Scheme? scheme;
  String? sessionMessage;

  static const _kServer = 'server_url', _kAi = 'ai_url', _kToken = 'token', _kDemo = 'demo_mode', _kName = 'name';

  static Future<AppState> load({ApiClient? api}) async {
    final prefs = await SharedPreferences.getInstance();
    final client = api ??
        ApiClient(baseUrl: prefs.getString(_kServer) ?? '', aiBaseUrl: prefs.getString(_kAi));
    client.token = prefs.getString(_kToken);
    return AppState(prefs: prefs, api: client);
  }

  bool get hasServer => api.baseUrl.isNotEmpty;
  bool get isLoggedIn => api.token != null;
  String get displayName => farmer?.name ?? prefs.getString(_kName) ?? '';
  String get serverUrl => api.baseUrl;
  String get aiUrlOverride => prefs.getString(_kAi) ?? '';

  /// Demo mode shows the "Fill code from server" shortcut on the OTP screen, because the
  /// demo has no real SMS gateway. On by default for the defence demo.
  bool get demoMode => prefs.getBool(_kDemo) ?? true;
  Future<void> setDemoMode(bool v) async {
    await prefs.setBool(_kDemo, v);
    notifyListeners();
  }

  Future<void> saveServer(String backend, String ai) async {
    api.baseUrl = backend;
    api.aiBaseUrl = ai;
    await prefs.setString(_kServer, api.baseUrl);
    if (ai.trim().isEmpty) {
      await prefs.remove(_kAi);
    } else {
      await prefs.setString(_kAi, api.aiBaseUrl);
    }
    notifyListeners();
  }

  Future<void> login(String phone, String password) async {
    final res = await api.login(phone, password);
    await prefs.setString(_kToken, res.token);
    await prefs.setString(_kName, res.fullName);
    sessionMessage = null;
    notifyListeners();
    await refresh();
  }

  /// Reloads the farmer profile (zone, card balance) and his scheme.
  Future<void> refresh() async {
    farmer = await api.me();
    try {
      final card = await api.card(); // balance refreshed from the bank
      farmer = Farmer(
          id: farmer!.id,
          name: farmer!.name,
          nameBn: farmer!.nameBn,
          phone: farmer!.phone,
          status: farmer!.status,
          village: farmer!.village,
          hasSmartphone: farmer!.hasSmartphone,
          zone: farmer!.zone,
          crops: farmer!.crops,
          card: card);
    } on ApiException {
      // Keep the balance from /farmer/me if the bank is slow.
    }
    final schemeId = farmer!.card?.schemeId;
    if (schemeId != null) {
      try {
        final all = await api.schemes();
        scheme = all.where((s) => s.id == schemeId).firstOrNull;
      } on ApiException {
        scheme = null;
      }
    }
    notifyListeners();
  }

  Future<void> logout({bool expired = false}) async {
    api.token = null;
    farmer = null;
    scheme = null;
    sessionMessage = expired ? 'Your session expired. Please log in again.' : null;
    await prefs.remove(_kToken);
    notifyListeners();
  }
}

class AppScope extends InheritedNotifier<AppState> {
  const AppScope({super.key, required AppState state, required super.child}) : super(notifier: state);

  static AppState of(BuildContext context) => context.dependOnInheritedWidgetOfExactType<AppScope>()!.notifier!;
  static AppState read(BuildContext context) => context.getInheritedWidgetOfExactType<AppScope>()!.notifier!;
}
