import 'package:material_ui/material_ui.dart';

import '../app.dart';
import '../ui/common.dart';
import 'server_screen.dart';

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
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_phone.text.isEmpty) _phone.text = AppScope.read(context).store.lastPhone ?? '';
  }

  @override
  void dispose() {
    _phone.dispose();
    _password.dispose();
    super.dispose();
  }

  Future<void> _login() async {
    if (_phone.text.trim().isEmpty || _password.text.isEmpty) {
      setState(() => _error = 'Enter your phone number and password.');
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
      appBar: AppBar(
        title: const Text('Smart Krishok — Dealer'),
        actions: [
          IconButton(
            key: const Key('open-settings'),
            tooltip: 'Server address',
            icon: const Icon(Icons.settings),
            onPressed: () => Navigator.of(context).push(MaterialPageRoute(builder: (_) => const ServerScreen())),
          ),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.all(20),
        children: [
          const Icon(Icons.storefront, size: 72, color: kGreen),
          const SizedBox(height: 8),
          const Text('Dealer sign in', textAlign: TextAlign.center, style: TextStyle(fontSize: 24)),
          const SizedBox(height: 4),
          Text('Server: ${app.api.baseUrl}', textAlign: TextAlign.center, style: const TextStyle(color: Colors.black54)),
          const SizedBox(height: 24),
          if (app.signedOutReason != null) ...[
            Text(app.signedOutReason!, style: const TextStyle(color: kAmber, fontSize: 16)),
            const SizedBox(height: 12),
          ],
          TextField(
            key: const Key('login-phone'),
            controller: _phone,
            keyboardType: TextInputType.phone,
            style: const TextStyle(fontSize: 20),
            decoration: const InputDecoration(labelText: 'Phone number', prefixIcon: Icon(Icons.phone)),
          ),
          const SizedBox(height: 16),
          TextField(
            key: const Key('login-password'),
            controller: _password,
            obscureText: true,
            style: const TextStyle(fontSize: 20),
            decoration: const InputDecoration(labelText: 'Password', prefixIcon: Icon(Icons.lock)),
            onSubmitted: (_) => _login(),
          ),
          const SizedBox(height: 24),
          FilledButton(
            key: const Key('login-submit'),
            onPressed: _busy ? null : _login,
            child: _busy
                ? const SizedBox(width: 24, height: 24, child: CircularProgressIndicator(strokeWidth: 2))
                : const Text('Sign in'),
          ),
          if (_error != null) ...[
            const SizedBox(height: 16),
            if (_error is String)
              Text(_error as String, style: const TextStyle(color: kRed, fontSize: 16))
            else
              ErrorPanel(error: _error!),
          ],
        ],
      ),
    );
  }
}
