import 'package:material_ui/material_ui.dart';

import '../api/models.dart';
import '../state/app_state.dart';
import '../ui/common.dart';
import 'dealers_screen.dart';
import 'diagnose_screen.dart';
import 'history_screen.dart';
import 'messages_screen.dart';
import 'payment_result_screen.dart';
import 'settings_screen.dart';
import 'weather_screen.dart';

class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  Object? _error;
  bool _loading = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _refresh());
  }

  Future<void> _refresh() async {
    final app = AppScope.read(context);
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      await app.refresh();
    } catch (e) {
      if (mounted) setState(() => _error = e);
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  void _open(Widget screen) =>
      Navigator.of(context).push(MaterialPageRoute(builder: (_) => screen)).then((_) => _refresh());

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final f = app.farmer;
    final card = f?.card;
    final unresolved = app.payments.keys.unresolvedOrders();
    return Scaffold(
      appBar: AppBar(title: const Text('Smart Krishok'), actions: [
        IconButton(tooltip: 'Settings', icon: const Icon(Icons.settings), onPressed: () => _open(const SettingsScreen())),
      ]),
      body: RefreshIndicator(
        onRefresh: _refresh,
        child: ListView(padding: const EdgeInsets.all(16), children: [
          if (_loading && f == null) const LinearProgressIndicator(),
          if (_error != null) ErrorPanel(error: _error!, onRetry: _refresh),
          Text('Hello, ${app.displayName}', style: const TextStyle(fontSize: 24, fontWeight: FontWeight.bold)),
          if (f != null)
            Padding(
              padding: const EdgeInsets.only(top: 4),
              child: Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
                Chip(avatar: const Icon(Icons.place, size: 20), label: Text('Zone: ${f.zone.name}', style: const TextStyle(fontSize: 16))),
                if (f.village != null) Text(f.village!, style: const TextStyle(fontSize: 16)),
              ]),
            ),
          const SizedBox(height: 12),
          _BalanceCard(card: card, scheme: app.scheme?.name, loading: _loading),
          for (final orderId in unresolved)
            Card(
              color: const Color(0xFFFFF3E0),
              child: ListTile(
                leading: const Icon(Icons.hourglass_top, color: warnOrange, size: 32),
                title: const Text('A payment is waiting for confirmation'),
                subtitle: const Text('Tap to check. Do not pay again.'),
                trailing: const Icon(Icons.chevron_right),
                onTap: () => _open(PaymentResultScreen.checking(orderId: orderId)),
              ),
            ),
          const SizedBox(height: 8),
          _Tile(
              key: const Key('buyTile'),
              icon: Icons.storefront,
              title: 'Buy farm inputs',
              subtitle: 'Fertiliser, seed, pesticide from dealers in your zone',
              onTap: () => _open(const DealersScreen())),
          _Tile(icon: Icons.receipt_long, title: 'My orders & payments', subtitle: 'History and receipts',
              onTap: () => _open(const HistoryScreen())),
          _Tile(icon: Icons.eco, title: 'Leaf doctor', subtitle: 'Photo of a sick leaf: disease and remedy',
              onTap: () => _open(const DiagnoseScreen())),
          _Tile(icon: Icons.thunderstorm, title: 'Weather alerts', subtitle: 'Rain, heat and storm warnings',
              onTap: () => _open(const WeatherScreen())),
          _Tile(icon: Icons.sms, title: 'Messages', subtitle: 'SMS receipts and notices',
              onTap: () => _open(const MessagesScreen())),
          if (app.scheme != null) _SchemeCard(app: app),
        ]),
      ),
    );
  }
}

class _BalanceCard extends StatelessWidget {
  const _BalanceCard({required this.card, required this.scheme, required this.loading});
  final CardInfo? card;
  final String? scheme;
  final bool loading;

  @override
  Widget build(BuildContext context) {
    return Card(
      color: krishokGreen,
      child: Padding(
        padding: const EdgeInsets.all(20),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Text('Subsidy card balance', style: TextStyle(color: Colors.white70, fontSize: 16)),
          const SizedBox(height: 4),
          Text(card == null ? (loading ? '…' : '-') : card!.available.format(),
              key: const Key('balanceText'),
              style: const TextStyle(color: Colors.white, fontSize: 36, fontWeight: FontWeight.bold)),
          if (card != null && card!.held.paisa > 0)
            Text('${card!.held.format()} on hold for a payment in progress',
                style: const TextStyle(color: Colors.white, fontSize: 15)),
          const SizedBox(height: 8),
          if (card != null)
            Text('Card ${card!.cardNumber} · ${card!.status}', style: const TextStyle(color: Colors.white70, fontSize: 15)),
          if (scheme != null) Text(scheme!, style: const TextStyle(color: Colors.white, fontSize: 16)),
          const SizedBox(height: 4),
          const Text('Scheme-only card: approved products only, no cash withdrawal.',
              style: TextStyle(color: Colors.white70, fontSize: 13)),
        ]),
      ),
    );
  }
}

class _SchemeCard extends StatelessWidget {
  const _SchemeCard({required this.app});
  final AppState app;

  @override
  Widget build(BuildContext context) {
    final s = app.scheme!;
    return Card(
      child: ExpansionTile(
        leading: const Icon(Icons.verified, color: krishokGreen),
        title: Text(s.name, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w600)),
        subtitle: Text('${s.season} · ${s.startDate} to ${s.endDate}\nFixed subsidy ${s.subsidyAmount.format()} per farmer'),
        children: [
          const Padding(
            padding: EdgeInsets.symmetric(horizontal: 16),
            child: Align(
                alignment: Alignment.centerLeft,
                child: Text('Approved products (season limit):', style: TextStyle(fontWeight: FontWeight.w600))),
          ),
          for (final p in s.products)
            ListTile(dense: true, title: Text(p.name.isEmpty ? 'Product ${p.productId}' : p.name), trailing: Text('max ${p.maxQtyPerSeason}')),
        ],
      ),
    );
  }
}

class _Tile extends StatelessWidget {
  const _Tile({super.key, required this.icon, required this.title, required this.subtitle, required this.onTap});
  final IconData icon;
  final String title, subtitle;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Card(
        child: ListTile(
          contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
          leading: Icon(icon, size: 40, color: krishokGreen),
          title: Text(title, style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w600)),
          subtitle: Text(subtitle, style: const TextStyle(fontSize: 15)),
          trailing: const Icon(Icons.chevron_right),
          onTap: onTap,
        ),
      );
}
