import 'package:material_ui/material_ui.dart';

import '../api/models.dart';
import '../api/money.dart';
import '../app.dart';
import '../ui/common.dart';

/// Today's numbers for this shop, worked out from the backend's own records.
class DailySummary {
  DailySummary({
    required this.sales,
    required this.received,
    required this.settling,
    required this.failedOrPending,
    required this.counterSales,
    required this.appSales,
    required this.rejectedOrders,
    required this.toHandOver,
  });

  /// [day] is a local calendar day.
  factory DailySummary.compute(DateTime day, List<Txn> txns, List<Order> orders) {
    bool sameDay(DateTime t) {
      final l = t.toLocal();
      return l.year == day.year && l.month == day.month && l.day == day.day;
    }

    final today = txns.where((t) => t.type == 'PURCHASE' && sameDay(t.createdAt)).toList();
    var received = Money.zero;
    var settling = Money.zero;
    var completed = 0;
    var other = 0;
    for (final t in today) {
      if (t.status == 'COMPLETED') {
        received += t.amount;
        completed++;
      } else if (t.status == 'DEBITED') {
        settling += t.amount;
        completed++;
      } else {
        other++;
      }
    }
    final todayOrders = orders.where((o) => sameDay(o.createdAt)).toList();
    final paidToday = todayOrders.where((o) => o.isPaid || o.isFulfilled);
    return DailySummary(
      sales: completed,
      received: received,
      settling: settling,
      failedOrPending: other,
      counterSales: paidToday.where((o) => !o.isFarmerApp).length,
      appSales: paidToday.where((o) => o.isFarmerApp).length,
      rejectedOrders: todayOrders.where((o) => o.isRejected).length,
      toHandOver: orders.where((o) => o.isPaid).length,
    );
  }

  final int sales;
  final Money received;
  final Money settling;
  final int failedOrPending;
  final int counterSales;
  final int appSales;
  final int rejectedOrders;
  final int toHandOver;

  Money get total => received + settling;
}

class SummaryScreen extends StatelessWidget {
  const SummaryScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final api = AppScope.of(context).api;
    return Scaffold(
      appBar: AppBar(title: const Text('Today\'s settlement')),
      body: AsyncView<(DailySummary, List<Txn>)>(
        load: () async {
          final txns = await api.dealerTransactions();
          final orders = await api.dealerOrders(limit: 200);
          final now = DateTime.now();
          final s = DailySummary.compute(now, txns, orders);
          final todays = txns
              .where((t) {
                final l = t.createdAt.toLocal();
                return t.type == 'PURCHASE' && l.year == now.year && l.month == now.month && l.day == now.day;
              })
              .toList();
          return (s, todays);
        },
        builder: (context, data, reload) {
          final (s, txns) = data;
          return RefreshIndicator(
            onRefresh: reload,
            child: ListView(
              padding: const EdgeInsets.all(16),
              children: [
                Text(formatTime(DateTime.now()).substring(0, 10), style: const TextStyle(fontSize: 18, color: Colors.black54)),
                const SizedBox(height: 8),
                Card(
                  color: const Color(0xFFE8F5E9),
                  child: Padding(
                    padding: const EdgeInsets.all(20),
                    child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      const Text('Subsidy received today', style: TextStyle(fontSize: 18)),
                      Text(s.total.format(),
                          key: const Key('summary-total'),
                          style: const TextStyle(fontSize: 36, fontWeight: FontWeight.bold, color: kGreen)),
                      if (!s.settling.isZero)
                        Text('of which ${s.settling.format()} is still settling to your account',
                            style: const TextStyle(color: kAmber)),
                    ]),
                  ),
                ),
                const SizedBox(height: 8),
                _stat('Paid sales', '${s.sales}', key: const Key('summary-sales')),
                _stat('  at the counter (OTP)', '${s.counterSales}'),
                _stat('  from the farmer app', '${s.appSales}'),
                _stat('Rejected orders', '${s.rejectedOrders}'),
                _stat('Payments not completed', '${s.failedOrPending}'),
                _stat('Paid, still to hand over (all days)', '${s.toHandOver}'),
                const Divider(height: 32),
                const Text('Today\'s transactions', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w600)),
                if (txns.isEmpty) const Padding(padding: EdgeInsets.all(16), child: Text('None yet today.')),
                for (final t in txns)
                  ListTile(
                    dense: true,
                    title: Text(t.txnRef),
                    subtitle: Text(formatTime(t.createdAt)),
                    trailing: Column(mainAxisAlignment: MainAxisAlignment.center, crossAxisAlignment: CrossAxisAlignment.end, children: [
                      Text(t.amount.format(), style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600)),
                      Text(t.status, style: TextStyle(color: t.isSettledForDealer ? kGreen : kAmber)),
                    ]),
                  ),
              ],
            ),
          );
        },
      ),
    );
  }

  Widget _stat(String label, String value, {Key? key}) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 6, horizontal: 4),
        child: Row(children: [
          Expanded(child: Text(label, style: const TextStyle(fontSize: 18))),
          Text(value, key: key, style: const TextStyle(fontSize: 22, fontWeight: FontWeight.bold)),
        ]),
      );
}
