import 'package:material_ui/material_ui.dart';

import '../api/models.dart';
import '../app.dart';
import '../ui/common.dart';
import 'orders_screen.dart';
import 'restock_screen.dart';
import 'sell/lookup_screen.dart';
import 'sell/payment_check_screen.dart';
import 'server_screen.dart';
import 'stock_screen.dart';
import 'summary_screen.dart';

class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  int _restockCount = 0;
  int _readyCount = 0;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _refreshBadges());
  }

  Future<void> _refreshBadges() async {
    final api = AppScope.read(context).api;
    try {
      final alerts = await api.restockAlerts();
      final ready = await api.dealerOrders(status: 'PAID');
      if (!mounted) return;
      setState(() {
        _restockCount = alerts.where((a) => !a.isRead).length;
        _readyCount = ready.length;
      });
    } catch (_) {
      // Badges are a convenience; the screens themselves show errors.
    }
  }

  Future<void> _open(Widget screen) async {
    await Navigator.of(context).push(MaterialPageRoute(builder: (_) => screen));
    if (mounted) _refreshBadges();
  }

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final Dealer d = app.dealer!;
    final unresolved = app.store.unresolvedPayments;
    return Scaffold(
      appBar: AppBar(
        title: Text(d.shopName),
        actions: [
          IconButton(
            tooltip: 'Settings',
            icon: const Icon(Icons.settings),
            onPressed: () => _open(const ServerScreen()),
          ),
          IconButton(
            tooltip: 'Sign out',
            icon: const Icon(Icons.logout),
            onPressed: () => app.logout(),
          ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: () async {
          await _refreshBadges();
          try {
            await app.refreshDealer();
          } catch (_) {}
        },
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Card(
              child: ListTile(
                leading: const Icon(Icons.location_on, color: kGreen, size: 32),
                title: Text('${d.name} · Zone: ${d.zone.name}', style: const TextStyle(fontSize: 18)),
                subtitle: Text('Licence ${d.licenseNo}'),
                trailing: StatusChip(d.authorizationStatus),
              ),
            ),
            if (!d.isAuthorized)
              const Padding(
                padding: EdgeInsets.symmetric(vertical: 8),
                child: Text(
                  'This shop is not authorized. Every sale will be rejected until the administrator authorizes it.',
                  style: TextStyle(color: kRed, fontSize: 16),
                ),
              ),
            for (final p in unresolved)
              Card(
                color: const Color(0xFFFFF3E0),
                child: ListTile(
                  leading: const Icon(Icons.hourglass_top, color: kAmber),
                  title: Text('Payment not confirmed: ${p.orderNo}'),
                  subtitle: const Text('Tap to check the result before doing anything else with this order.'),
                  onTap: () => _open(PaymentCheckScreen(orderId: p.orderId)),
                ),
              ),
            const SizedBox(height: 8),
            _BigTile(
              key: const Key('tile-sell'),
              icon: Icons.point_of_sale,
              title: 'Sell to a farmer',
              subtitle: 'Farmer at the counter. Paid with an OTP sent to the farmer\'s phone.',
              primary: true,
              onTap: () => _open(const LookupScreen()),
            ),
            _BigTile(
              key: const Key('tile-orders'),
              icon: Icons.inbox,
              title: 'Orders',
              subtitle: 'From the farmer app and from this counter',
              badge: _readyCount,
              badgeLabel: 'to hand over',
              onTap: () => _open(const OrdersScreen()),
            ),
            _BigTile(
              key: const Key('tile-stock'),
              icon: Icons.inventory_2,
              title: 'Stock',
              subtitle: 'Update quantities in the shop',
              onTap: () => _open(const StockScreen()),
            ),
            _BigTile(
              key: const Key('tile-restock'),
              icon: Icons.notification_important,
              title: 'Restock alerts',
              subtitle: 'Orders rejected because an item was out of stock',
              badge: _restockCount,
              badgeLabel: 'new',
              onTap: () => _open(const RestockScreen()),
            ),
            _BigTile(
              key: const Key('tile-summary'),
              icon: Icons.summarize,
              title: 'Today\'s settlement',
              subtitle: 'Sales and money received today',
              onTap: () => _open(const SummaryScreen()),
            ),
          ],
        ),
      ),
    );
  }
}

class _BigTile extends StatelessWidget {
  const _BigTile({
    super.key,
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.onTap,
    this.badge = 0,
    this.badgeLabel = '',
    this.primary = false,
  });

  final IconData icon;
  final String title;
  final String subtitle;
  final VoidCallback onTap;
  final int badge;
  final String badgeLabel;
  final bool primary;

  @override
  Widget build(BuildContext context) {
    return Card(
      color: primary ? kGreen : null,
      child: InkWell(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 18),
          child: Row(children: [
            Icon(icon, size: 40, color: primary ? Colors.white : kGreen),
            const SizedBox(width: 16),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(title,
                    style: TextStyle(
                        fontSize: 21, fontWeight: FontWeight.bold, color: primary ? Colors.white : null)),
                const SizedBox(height: 2),
                Text(subtitle, style: TextStyle(fontSize: 15, color: primary ? Colors.white70 : Colors.black54)),
              ]),
            ),
            if (badge > 0)
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                decoration: BoxDecoration(color: kRed, borderRadius: BorderRadius.circular(12)),
                child: Text('$badge $badgeLabel', style: const TextStyle(color: Colors.white, fontWeight: FontWeight.bold)),
              ),
            Icon(Icons.chevron_right, color: primary ? Colors.white : Colors.black38),
          ]),
        ),
      ),
    );
  }
}
