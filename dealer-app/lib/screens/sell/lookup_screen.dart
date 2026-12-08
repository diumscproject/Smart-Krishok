import 'package:material_ui/material_ui.dart';

import '../../api/models.dart';
import '../../app.dart';
import '../../ui/common.dart';
import 'order_builder_screen.dart';
import 'qr_scan_screen.dart';

/// Step 1 of a counter sale: find the farmer standing at the counter.
class LookupScreen extends StatefulWidget {
  const LookupScreen({super.key});

  @override
  State<LookupScreen> createState() => _LookupScreenState();
}

class _LookupScreenState extends State<LookupScreen> {
  final _q = TextEditingController();
  bool _busy = false;
  Object? _error;
  List<FarmerMatch>? _results;

  @override
  void dispose() {
    _q.dispose();
    super.dispose();
  }

  Future<void> _search([String? value]) async {
    final q = (value ?? _q.text).trim();
    if (q.length < 4) {
      setState(() => _error = 'Type at least 4 characters: phone, NID or card number.');
      return;
    }
    _q.text = q;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final r = await AppScope.read(context).api.lookupFarmer(q);
      if (mounted) setState(() => _results = r);
    } catch (e) {
      if (mounted) setState(() => _error = e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _scan() async {
    final value = await Navigator.of(context).push<String>(MaterialPageRoute(builder: (_) => const QrScanScreen()));
    if (value != null && value.trim().isNotEmpty && mounted) await _search(value);
  }

  void _select(FarmerMatch f) {
    Navigator.of(context).push(MaterialPageRoute(builder: (_) => OrderBuilderScreen(farmer: f)));
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Sell — find the farmer')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          const Text('Ask the farmer for their phone number, NID or card number, or scan the card.',
              style: TextStyle(fontSize: 17)),
          const SizedBox(height: 16),
          TextField(
            key: const Key('lookup-field'),
            controller: _q,
            keyboardType: TextInputType.number,
            style: const TextStyle(fontSize: 22),
            decoration: const InputDecoration(labelText: 'Phone, NID or card number', prefixIcon: Icon(Icons.search)),
            onSubmitted: (_) => _search(),
          ),
          const SizedBox(height: 12),
          Row(children: [
            Expanded(
              child: FilledButton.icon(
                key: const Key('lookup-search'),
                onPressed: _busy ? null : () => _search(),
                icon: const Icon(Icons.search),
                label: Text(_busy ? 'Searching…' : 'Find'),
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: OutlinedButton.icon(
                key: const Key('lookup-scan'),
                onPressed: _busy ? null : _scan,
                icon: const Icon(Icons.qr_code_scanner),
                label: const Text('Scan card'),
              ),
            ),
          ]),
          if (_busy) const Padding(padding: EdgeInsets.only(top: 12), child: LinearProgressIndicator()),
          if (_error != null) ...[const SizedBox(height: 16), ErrorPanel(error: _error!)],
          if (_results != null && _results!.isEmpty) ...[
            const SizedBox(height: 24),
            const Text('No registered farmer matches. Check the number with the farmer.',
                key: Key('lookup-none'), style: TextStyle(fontSize: 17)),
          ],
          for (final f in _results ?? const <FarmerMatch>[]) ...[
            const SizedBox(height: 12),
            _FarmerCard(farmer: f, onSelect: () => _select(f)),
          ],
        ],
      ),
    );
  }
}

class _FarmerCard extends StatelessWidget {
  const _FarmerCard({required this.farmer, required this.onSelect});

  final FarmerMatch farmer;
  final VoidCallback onSelect;

  @override
  Widget build(BuildContext context) {
    final f = farmer;
    final ok = f.inMyZone && f.isActive;
    return Card(
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(color: ok ? kGreen : kRed, width: 2),
      ),
      child: InkWell(
        key: Key('farmer-${f.farmerId}'),
        onTap: onSelect,
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(children: [
              Expanded(
                child: Text(f.name, style: const TextStyle(fontSize: 22, fontWeight: FontWeight.bold)),
              ),
              Icon(f.hasSmartphone ? Icons.smartphone : Icons.phone_android, color: Colors.black54),
              const SizedBox(width: 4),
              Text(f.hasSmartphone ? 'Smartphone' : 'Feature phone', style: const TextStyle(color: Colors.black54)),
            ]),
            if (f.nameBn != null) Text(f.nameBn!, style: const TextStyle(fontSize: 18)),
            const SizedBox(height: 6),
            Text('Phone ${f.phoneMasked}   ·   Card ${f.cardNumber ?? '—'}', style: const TextStyle(fontSize: 16)),
            Text('Zone: ${f.zoneName}   ·   Status: ${f.status}', style: const TextStyle(fontSize: 16)),
            const SizedBox(height: 8),
            if (!f.inMyZone)
              const Text('Registered in another zone. The system will reject any sale to this farmer here.',
                  style: TextStyle(color: kRed, fontWeight: FontWeight.w600)),
            if (!f.isActive)
              const Text('Farmer is not active. The system will reject the sale.',
                  style: TextStyle(color: kRed, fontWeight: FontWeight.w600)),
            if (ok)
              const Text('In your zone. Tap to start the order.',
                  style: TextStyle(color: kGreen, fontWeight: FontWeight.w600)),
          ]),
        ),
      ),
    );
  }
}
