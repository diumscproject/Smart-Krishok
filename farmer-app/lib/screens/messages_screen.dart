import 'package:material_ui/material_ui.dart';

import '../api/models.dart';
import '../state/app_state.dart';
import '../ui/common.dart';

/// The SMS and in-app messages the farmer received: receipts, rejections, alerts.
class MessagesScreen extends StatelessWidget {
  const MessagesScreen({super.key, this.weatherOnly = false});
  final bool weatherOnly;

  static IconData iconFor(String kind) => switch (kind) {
        'RECEIPT' => Icons.receipt,
        'REJECTION' => Icons.block,
        'WEATHER' => Icons.thunderstorm,
        'DISEASE' => Icons.eco,
        'DISBURSEMENT' => Icons.account_balance_wallet,
        'PAYMENT_PENDING' => Icons.hourglass_top,
        _ => Icons.sms,
      };

  @override
  Widget build(BuildContext context) {
    final api = AppScope.of(context).api;
    return Scaffold(
      appBar: AppBar(title: const Text('Messages')),
      body: Loader<List<AppNotification>>(
        load: api.notifications,
        empty: 'No messages yet.',
        builder: (context, items, _) => ListView.builder(
          padding: const EdgeInsets.all(12),
          itemCount: items.length,
          itemBuilder: (context, i) => NotificationTile(items[i]),
        ),
      ),
    );
  }
}

class NotificationTile extends StatelessWidget {
  const NotificationTile(this.n, {super.key});
  final AppNotification n;

  @override
  Widget build(BuildContext context) => Card(
        color: n.kind == 'REJECTION' ? const Color(0xFFFFEBEE) : null,
        child: ListTile(
          leading: Icon(MessagesScreen.iconFor(n.kind),
              size: 32, color: n.kind == 'REJECTION' ? rejectRed : krishokGreen),
          title: Text(n.message, style: const TextStyle(fontSize: 16)),
          subtitle: Text('${n.kind} · ${n.channel} · ${formatDateTime(n.createdAt)}'),
        ),
      );
}
