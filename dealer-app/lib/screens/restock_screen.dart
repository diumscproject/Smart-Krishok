import 'package:material_ui/material_ui.dart';

import '../api/models.dart';
import '../app.dart';
import '../ui/common.dart';
import 'stock_screen.dart';

/// Orders that were rejected because this shop was out of an item. No money
/// was held for them; the farmer orders again once the shop has restocked.
class RestockScreen extends StatelessWidget {
  const RestockScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final api = AppScope.of(context).api;
    return Scaffold(
      appBar: AppBar(title: const Text('Restock alerts')),
      body: AsyncView<List<AppNotification>>(
        load: api.restockAlerts,
        builder: (context, alerts, reload) => RefreshIndicator(
          onRefresh: reload,
          child: ListView(
            padding: const EdgeInsets.all(12),
            children: [
              const Padding(
                padding: EdgeInsets.all(4),
                child: Text(
                  'Each alert is an order that was rejected because an item was out of stock. '
                  'No money was taken. Restock, update the quantity, and the farmer can order again.',
                  style: TextStyle(fontSize: 16),
                ),
              ),
              if (alerts.isEmpty)
                const Padding(
                  padding: EdgeInsets.all(24),
                  child: Text('No restock alerts.', textAlign: TextAlign.center, style: TextStyle(fontSize: 18)),
                ),
              for (final a in alerts)
                Card(
                  color: a.isRead ? null : const Color(0xFFFFF8E1),
                  child: ListTile(
                    leading: Icon(Icons.inventory, color: a.isRead ? Colors.black38 : kAmber, size: 32),
                    title: Text(a.message, style: const TextStyle(fontSize: 16)),
                    subtitle: Text(formatTime(a.createdAt)),
                    onTap: () async {
                      if (!a.isRead) {
                        try {
                          await api.markNotificationRead(a.id);
                        } catch (_) {}
                      }
                      if (!context.mounted) return;
                      await Navigator.of(context).push(MaterialPageRoute(builder: (_) => const StockScreen()));
                      await reload();
                    },
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }
}
