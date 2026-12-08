import 'package:material_ui/material_ui.dart';

import '../api/api_client.dart';
import '../state/app_state.dart';
import '../ui/common.dart';

/// Server address (the demo laptop's Wi-Fi IP) and demo options. Shown on first run.
class SettingsScreen extends StatefulWidget {
  const SettingsScreen({super.key, this.firstRun = false});
  final bool firstRun;

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  late final TextEditingController _server;
  late final TextEditingController _ai;
  String? _testResult;
  bool _testOk = false;
  bool _testing = false;

  @override
  void initState() {
    super.initState();
    final app = AppScope.read(context);
    _server = TextEditingController(text: app.serverUrl);
    _ai = TextEditingController(text: app.aiUrlOverride);
  }

  @override
  void dispose() {
    _server.dispose();
    _ai.dispose();
    super.dispose();
  }

  Future<void> _test() async {
    final url = ApiClient.normaliseBaseUrl(_server.text);
    if (url.isEmpty) return;
    setState(() {
      _testing = true;
      _testResult = null;
    });
    final probe = ApiClient(baseUrl: url, retryDelays: const [], timeout: const Duration(seconds: 6));
    try {
      await probe.health();
      _testOk = true;
      _testResult = 'Connected to $url';
    } on ApiException catch (e) {
      _testOk = false;
      _testResult = e.isNetwork
          ? 'Cannot reach $url. Is the phone on the same Wi-Fi, and is the server running?'
          : 'Something answered at $url, but not the Smart Krishok server (${e.code}).';
    }
    if (mounted) setState(() => _testing = false);
  }

  Future<void> _save() async {
    final app = AppScope.read(context);
    if (ApiClient.normaliseBaseUrl(_server.text).isEmpty) {
      showSnack(context, 'Type the server address first');
      return;
    }
    await app.saveServer(_server.text, _ai.text);
    if (!mounted) return;
    if (!widget.firstRun) {
      showSnack(context, 'Saved');
      Navigator.of(context).pop();
    }
  }

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    return Scaffold(
      appBar: AppBar(title: Text(widget.firstRun ? 'Connect to server' : 'Settings')),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        const Text('Server address', style: TextStyle(fontSize: 20, fontWeight: FontWeight.w600)),
        const SizedBox(height: 4),
        const Text('Type the laptop\'s Wi-Fi IP address, for example 192.168.0.105. '
            'Port 8000 is added automatically.'),
        const SizedBox(height: 12),
        TextField(
          key: const Key('serverField'),
          controller: _server,
          keyboardType: TextInputType.url,
          style: const TextStyle(fontSize: 20),
          decoration: const InputDecoration(labelText: 'Backend address', hintText: '192.168.0.105:8000'),
        ),
        const SizedBox(height: 12),
        TextField(
          controller: _ai,
          keyboardType: TextInputType.url,
          decoration: const InputDecoration(
              labelText: 'AI service address (optional)', hintText: 'Leave empty to use the same IP, port 8002'),
        ),
        const SizedBox(height: 16),
        OutlinedButton.icon(
          onPressed: _testing ? null : _test,
          icon: _testing
              ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
              : const Icon(Icons.wifi_tethering),
          label: const Text('Test connection'),
        ),
        if (_testResult != null)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Text(_testResult!,
                style: TextStyle(fontSize: 16, color: _testOk ? krishokGreen : rejectRed, fontWeight: FontWeight.w600)),
          ),
        const SizedBox(height: 16),
        ElevatedButton(key: const Key('saveServer'), onPressed: _save, child: const Text('Save')),
        const Divider(height: 40),
        SwitchListTile(
          value: app.demoMode,
          onChanged: app.setDemoMode,
          title: const Text('Demo mode'),
          subtitle: const Text('Shows a "Fill code from server" button on the code screen, '
              'because the demo has no real SMS gateway.'),
        ),
        if (app.isLoggedIn) ...[
          const Divider(height: 40),
          OutlinedButton.icon(
            onPressed: () => app.logout(),
            icon: const Icon(Icons.logout),
            label: const Text('Log out'),
          ),
        ],
      ]),
    );
  }
}
