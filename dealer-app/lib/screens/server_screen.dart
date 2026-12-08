import 'package:material_ui/material_ui.dart';

import '../api/api_client.dart';
import '../app.dart';
import '../ui/common.dart';

/// Where the backend runs. In the demo that is the presenter's laptop on the
/// same Wi-Fi, so the address is typed here, never built into the app.
class ServerScreen extends StatefulWidget {
  const ServerScreen({super.key, this.firstRun = false});

  final bool firstRun;

  @override
  State<ServerScreen> createState() => _ServerScreenState();
}

class _ServerScreenState extends State<ServerScreen> {
  final _ctrl = TextEditingController();
  bool _busy = false;
  String? _ok;
  Object? _error;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_ctrl.text.isEmpty) {
      final saved = AppScope.read(context).store.baseUrl;
      _ctrl.text = saved ?? '';
    }
  }

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  Future<void> _testAndSave({bool saveAnyway = false}) async {
    final url = normaliseBaseUrl(_ctrl.text);
    if (url.isEmpty || Uri.tryParse(url)?.host.isEmpty != false) {
      setState(() => _error = 'Type the laptop\'s address, for example 192.168.0.105');
      return;
    }
    final app = AppScope.read(context);
    setState(() {
      _busy = true;
      _ok = null;
      _error = null;
    });
    final probe = ApiClient(baseUrl: url, timeout: const Duration(seconds: 6), retryDelays: const []);
    try {
      if (!saveAnyway) {
        final h = await probe.health();
        _ok = 'Connected. Server status: ${h['status'] ?? 'ok'}.';
      }
      _ctrl.text = url;
      await app.setServer(url);
      if (!mounted) return;
      if (!widget.firstRun) {
        showSnack(context, 'Server address saved');
        Navigator.of(context).pop();
      }
    } catch (e) {
      _error = e;
    } finally {
      probe.close();
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    return Scaffold(
      appBar: AppBar(title: const Text('Server address')),
      body: ListView(
        padding: const EdgeInsets.all(20),
        children: [
          const Text(
            'Enter the address of the computer running Smart Krishok. '
            'The phone and that computer must be on the same Wi-Fi.',
            style: TextStyle(fontSize: 17),
          ),
          const SizedBox(height: 8),
          const Text('Example: 192.168.0.105   (port 8000 is added for you)', style: TextStyle(color: Colors.black54)),
          const SizedBox(height: 20),
          TextField(
            key: const Key('server-field'),
            controller: _ctrl,
            keyboardType: TextInputType.url,
            autocorrect: false,
            style: const TextStyle(fontSize: 20),
            decoration: const InputDecoration(labelText: 'Server address', prefixIcon: Icon(Icons.dns)),
            onSubmitted: (_) => _testAndSave(),
          ),
          const SizedBox(height: 20),
          FilledButton.icon(
            key: const Key('server-save'),
            onPressed: _busy ? null : () => _testAndSave(),
            icon: _busy
                ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2))
                : const Icon(Icons.wifi_tethering),
            label: Text(_busy ? 'Connecting…' : 'Test connection and save'),
          ),
          if (_ok != null) ...[
            const SizedBox(height: 16),
            Text(_ok!, style: const TextStyle(color: kGreen, fontSize: 17, fontWeight: FontWeight.w600)),
          ],
          if (_error != null) ...[
            const SizedBox(height: 16),
            ErrorPanel(error: _error!),
            TextButton(
              onPressed: _busy ? null : () => _testAndSave(saveAnyway: true),
              child: const Text('Save this address anyway'),
            ),
          ],
          if (!widget.firstRun) ...[
            const Divider(height: 40),
            SwitchListTile(
              key: const Key('demo-mode-switch'),
              title: const Text('Demo mode'),
              subtitle: const Text(
                  'Shows a "Fetch demo OTP" button on the OTP screen. The demo has no real SMS gateway. '
                  'Turn off for real use.'),
              value: app.demoMode,
              onChanged: (v) => app.setDemoMode(v),
            ),
          ],
        ],
      ),
    );
  }
}
