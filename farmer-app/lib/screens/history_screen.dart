import 'package:material_ui/material_ui.dart';

import '../api/models.dart';
import '../state/app_state.dart';
import '../ui/common.dart';
import 'otp_screen.dart';
import 'payment_result_screen.dart';

class HistoryScreen extends StatelessWidget {
  const HistoryScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final api = AppScope.of(context).api;
    return DefaultTabController(
      length: 2,
      child: Scaffold(
        appBar: AppBar(
          title: const Text('My orders & payments'),
          bottom: const TabBar(
            labelColor: Colors.white,
            unselectedLabelColor: Colors.white70,
            indicatorColor: Colors.white,
            labelStyle: TextStyle(fontSize: 18, fontWeight: FontWeight.w600),
            tabs: [Tab(text: 'Orders'), Tab(text: 'Card history')],
          ),
        ),
        body: TabBarView(children: [
          Loader<List<Order>>(
            load: api.orders,
            empty: 'No orders yet.',
            builder: (context, orders, reload) => ListView.builder(
              padding: const EdgeInsets.all(12),
              itemCount: orders.length,
              itemBuilder: (context, i) {
                final o = orders[i];
                return Card(
                  child: ListTile(
                    title: Text(o.dealerShopName ?? 'Order', style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w600)),
                    subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      Text('${o.orderNo} · ${formatDateTime(o.createdAt)}'),
                      if (o.rejectionReason != null)
                        Text(o.rejectionReason!, style: const TextStyle(color: rejectRed)),
                      const SizedBox(height: 4),
                      StatusChip(o.status),
                    ]),
                    trailing: Text(o.totalAmount.format(), style: const TextStyle(fontSize: 17, fontWeight: FontWeight.bold)),
                    onTap: () => Navigator.of(context)
                        .push(MaterialPageRoute(builder: (_) => OrderDetailScreen(orderId: o.id)))
                        .then((_) => reload()),
                  ),
                );
              },
            ),
          ),
          Loader<List<Transaction>>(
            load: api.transactions,
            empty: 'No card transactions yet.',
            builder: (context, txns, _) => ListView.builder(
              padding: const EdgeInsets.all(12),
              itemCount: txns.length,
              itemBuilder: (context, i) {
                final t = txns[i];
                final credit = t.type.toUpperCase().contains('DISBURSE') || t.type.toUpperCase().contains('CREDIT');
                return Card(
                  child: ListTile(
                    leading: Icon(credit ? Icons.south_west : Icons.north_east,
                        color: credit ? krishokGreen : rejectRed, size: 32),
                    title: Text(credit ? 'Subsidy received' : 'Purchase', style: const TextStyle(fontSize: 18)),
                    subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      Text('${t.txnRef}\n${formatDateTime(t.createdAt)}'),
                      if (t.failureReason != null) Text(t.failureReason!, style: const TextStyle(color: rejectRed)),
                      const SizedBox(height: 4),
                      StatusChip(t.status),
                    ]),
                    trailing: Column(mainAxisAlignment: MainAxisAlignment.center, crossAxisAlignment: CrossAxisAlignment.end, children: [
                      Text('${credit ? '+' : '-'} ${t.amount.format()}',
                          style: TextStyle(fontSize: 17, fontWeight: FontWeight.bold, color: credit ? krishokGreen : Colors.black87)),
                      if (t.balanceAfter != null) Text('Bal ${t.balanceAfter!.format()}', style: const TextStyle(fontSize: 13)),
                    ]),
                  ),
                );
              },
            ),
          ),
        ]),
      ),
    );
  }
}

class OrderDetailScreen extends StatelessWidget {
  const OrderDetailScreen({super.key, required this.orderId});
  final int orderId;

  @override
  Widget build(BuildContext context) {
    final api = AppScope.of(context).api;
    return Scaffold(
      appBar: AppBar(title: const Text('Order')),
      body: Loader<Order>(
        load: () => api.getOrder(orderId),
        builder: (context, o, _) => ListView(padding: const EdgeInsets.all(16), children: [
          Align(alignment: Alignment.centerLeft, child: StatusChip(o.status)),
          if (o.rejectionReason != null) ...[
            const SizedBox(height: 8),
            Text('Refused: ${o.rejectionReason}', style: const TextStyle(fontSize: 18, color: rejectRed)),
            if (o.rejectionCode != null) Text('Reason code: ${o.rejectionCode}', style: const TextStyle(color: Colors.black54)),
          ],
          const SizedBox(height: 8),
          Receipt(order: o),
          const SizedBox(height: 12),
          if (o.isPayable)
            ElevatedButton(
              onPressed: () =>
                  Navigator.of(context).pushReplacement(MaterialPageRoute(builder: (_) => OtpScreen(order: o))),
              child: const Text('Pay this order'),
            ),
          if (o.isAwaitingBank)
            ElevatedButton(
              onPressed: () => Navigator.of(context)
                  .pushReplacement(MaterialPageRoute(builder: (_) => PaymentResultScreen.checking(orderId: o.id))),
              child: const Text('Check payment status'),
            ),
        ]),
      ),
    );
  }
}
