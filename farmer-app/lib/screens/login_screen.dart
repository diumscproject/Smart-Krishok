import 'package:material_ui/material_ui.dart';

import '../api/api_client.dart';
import '../state/app_state.dart';
import '../ui/common.dart';
import 'settings_screen.dart';

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key});

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _phone = TextEditingController();
  final _password = TextEditingController();
  bool _busy = false;
  Object? _error;

  @override
  void dispose() {
    _phone.dispose();
    _password.dispose();
    super.dispose();
  }

  Future<void> _login() async {
    if (_phone.text.trim().isEmpty || _password.text.isEmpty) {
      setState(() => _error = ApiException(null, 'MISSING', 'Enter your phone number and password.'));
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await AppScope.read(context).login(_phone.text, _password.text);
    } catch (e) {
      if (mounted) setState(() => _error = e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    return Scaffold(
      appBar: AppBar(title: const Text('Smart Krishok'), actions: [
        IconButton(
          tooltip: 'Settings',
          icon: const Icon(Icons.settings),
          onPressed: () => Navigator.of(context).push(MaterialPageRoute(builder: (_) => const SettingsScreen())),
        ),
      ]),
      body: ListView(padding: const EdgeInsets.all(20), children: [
        const Icon(Icons.agriculture, size: 72, color: krishokGreen),
        const SizedBox(height: 8),
        const Text('Krishok login', textAlign: TextAlign.center, style: TextStyle(fontSize: 26, fontWeight: FontWeight.bold)),
        const Text('কৃষক লগইন', textAlign: TextAlign.center, style: TextStyle(fontSize: 20)),
        const SizedBox(height: 24),
        if (app.sessionMessage != null)
          Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: Text(app.sessionMessage!, style: const TextStyle(color: warnOrange, fontSize: 16)),
          ),
        TextField(
          key: const Key('phoneField'),
          controller: _phone,
          keyboardType: TextInputType.phone,
          style: const TextStyle(fontSize: 22),
          decoration: const InputDecoration(labelText: 'Phone number', prefixIcon: Icon(Icons.phone)),
        ),
        const SizedBox(height: 16),
        TextField(
          key: const Key('passwordField'),
          controller: _password,
          obscureText: true,
          style: const TextStyle(fontSize: 22),
          decoration: const InputDecoration(labelText: 'Password', prefixIcon: Icon(Icons.lock)),
          onSubmitted: (_) => _login(),
        ),
        const SizedBox(height: 20),
        ElevatedButton(
          key: const Key('loginButton'),
          onPressed: _busy ? null : _login,
          child: _busy
              ? const SizedBox(width: 24, height: 24, child: CircularProgressIndicator(color: Colors.white))
              : const Text('Log in'),
        ),
        if (_error != null) ...[const SizedBox(height: 16), ErrorPanel(error: _error!)],
        const SizedBox(height: 24),
        Text('Server: ${app.serverUrl}', textAlign: TextAlign.center, style: const TextStyle(color: Colors.black54)),
      ]),
    );
  }
}
