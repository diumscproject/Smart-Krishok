import 'package:flutter/foundation.dart';

import '../api/api_client.dart';
import '../api/models.dart';
import 'settings_store.dart';

/// App-wide session: which server, who is signed in.
class AppState extends ChangeNotifier {
  AppState({required this.store, required this.api}) {
    api.onUnauthorized = _onUnauthorized;
    final saved = store.baseUrl;
    if (saved != null && saved.isNotEmpty) api.baseUrl = saved;
    api.token = store.token;
  }

  final SettingsStore store;
  final ApiClient api;

  Dealer? dealer;

  /// Shown on the login screen after the server ends the session.
  String? signedOutReason;

  bool get hasServer => (store.baseUrl ?? '').isNotEmpty;
  bool get isSignedIn => api.token != null && dealer != null;
  bool get demoMode => store.demoMode;

  Future<void> setServer(String url) async {
    api.baseUrl = url;
    await store.setBaseUrl(api.baseUrl);
    notifyListeners();
  }

  Future<void> setDemoMode(bool v) async {
    await store.setDemoMode(v);
    notifyListeners();
  }

  Future<void> login(String phone, String password) async {
    signedOutReason = null;
    await api.login(phone, password);
    try {
      dealer = await api.me();
    } catch (_) {
      api.token = null;
      rethrow;
    }
    await store.setToken(api.token);
    await store.setLastPhone(phone.trim());
    notifyListeners();
  }

  /// Restores a saved session at start-up. Returns false if the user must sign in.
  Future<bool> restore() async {
    if (api.token == null || !hasServer) return false;
    try {
      dealer = await api.me();
      notifyListeners();
      return true;
    } on ApiException {
      await logout();
      return false;
    } on NetworkException {
      // Keep the token: the shop's Wi-Fi may come back. The home screen shows offline state.
      return false;
    }
  }

  Future<void> refreshDealer() async {
    dealer = await api.me();
    notifyListeners();
  }

  Future<void> logout({String? reason}) async {
    api.token = null;
    dealer = null;
    signedOutReason = reason;
    await store.setToken(null);
    notifyListeners();
  }

  void _onUnauthorized() {
    if (api.token == null) return;
    logout(reason: 'Your session has ended. Please sign in again.');
  }
}
