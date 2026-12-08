import 'package:material_ui/material_ui.dart';

import '../api/models.dart';
import '../app.dart';
import '../ui/common.dart';
import 'sell/otp_screen.dart';
import 'sell/payment_check_screen.dart';

/// Orders at this shop: from smartphone farmers (farmer app) and from this counter.
class OrdersScreen extends StatefulWidget {
  const OrdersScreen({super.key});

  @override
  State<OrdersScreen> createState() => _OrdersScreenState();
}

class _OrdersScreenState extends State<OrdersScreen> {
  static const _filters = <String?, String>{
    'PAID': 'To hand over',
    'PENDING_PAYMENT': 'Awaiting payment',
    'FULFILLED': 'Handed over',
    'REJECTED': 'Rejected',
    null: 'All',
  };

  String? _status = 'PAID';
  int _reloadToken = 0;

  @override
  Widget build(BuildContext context) {
    final api = AppScope.of(context).api;
    return Scaffold(
      appBar: AppBar(title: const Text('Orders')),
      body: Column(children: [
        SizedBox(
          height: 60,
          child: ListView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 10),
            children: [
              for (final e in _filters.entries)
                Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 4),
                  child: ChoiceChip(
                    label: Text(e.value, style: const TextStyle(fontSize: 16)),
                    selected: _status == e.key,
                    onSelected: (_) => setState(() => _status = e.key),
                  ),
                ),
            ],
          ),
        ),
        Expanded(
          child: AsyncView<List<Order>>(
            key: ValueKey('$_status-$_reloadToken'),
            load: () => api.dealerOrders(status: _status),
            builder: (context, orders, reload) => RefreshIndicator(
              onRefresh: reload,
              child: orders.isEmpty
                  ? ListView(children: const [
                      Padding(
                        padding: EdgeInsets.all(32),
                        child: Text('No orders here.', textAlign: TextAlign.center, style: TextStyle(fontSize: 18)),
                      ),
                    ])
                  : ListView.separated(
                      itemCount: orders.length,
                      separatorBuilder: (_, _) => const Divider(height: 1),
                      itemBuilder: (context, i) => _OrderTile(
                        order: orders[i],
                        onChanged: () => setState(() => _reloadToken++),
                      ),
                    ),
            ),
          ),
        ),
      ]),
    );
  }
}

class _OrderTile extends StatelessWidget {
  const _OrderTile({required this.order, required this.onChanged});

  final Order order;
  final VoidCallback onChanged;

  @override
  Widget build(BuildContext context) {
    final o = order;
    return ListTile(
      contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6),
      leading: Icon(o.isFarmerApp ? Icons.smartphone : Icons.storefront, size: 32, color: kGreen),
      title: Text('${o.farmerName ?? 'Farmer'} · ${o.totalAmount.format()}',
          style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w600)),
      subtitle: Text(
          '${o.orderNo} · ${o.isFarmerApp ? 'Farmer app' : 'At counter'} · ${formatTime(o.createdAt)}\n'
          '${o.items.map((i) => '${i.quantity}× ${i.productName}').join(', ')}'),
      isThreeLine: true,
      trailing: StatusChip(o.status),
      onTap: () async {
        await Navigator.of(context).push(MaterialPageRoute(builder: (_) => OrderDetailScreen(order: o)));
        onChanged();
      },
    );
  }
}

class OrderDetailScreen extends StatefulWidget {
  const OrderDetailScreen({super.key, required this.order});

  final Order order;

  @override
  State<OrderDetailScreen> createState() => _OrderDetailScreenState();
}

class _OrderDetailScreenState extends State<OrderDetailScreen> {
  late Order _o = widget.order;
  bool _busy = false;

  Future<void> _act(Future<Order> Function() f, String done) async {
    setState(() => _busy = true);
    try {
      final o = await f();
      if (!mounted) return;
      setState(() => _o = o);
      showSnack(context, done);
    } catch (e) {
      if (mounted) showSnack(context, describeError(e), error: true);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final api = AppScope.of(context).api;
    final o = _o;
    return Scaffold(
      appBar: AppBar(title: Text(o.orderNo)),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Row(children: [
            Expanded(child: Text(o.farmerName ?? '', style: const TextStyle(fontSize: 22, fontWeight: FontWeight.bold))),
            StatusChip(o.status),
          ]),
          Text('${o.farmerPhoneMasked ?? ''} · ${o.isFarmerApp ? 'Ordered in the farmer app' : 'Ordered at this counter'}'),
          Text('Created ${formatTime(o.createdAt)}'),
          if (o.paidAt != null) Text('Paid ${formatTime(o.paidAt)}'),
          if (o.fulfilledAt != null) Text('Handed over ${formatTime(o.fulfilledAt)}'),
          const Divider(height: 24),
          for (final it in o.items)
            ListTile(
              dense: true,
              title: Text('${it.quantity} × ${it.productName}', style: const TextStyle(fontSize: 17)),
              subtitle: Text('${it.unitPrice.format()} per ${it.unit}'),
              trailing: Text(it.lineTotal.format(), style: const TextStyle(fontSize: 17)),
            ),
          const Divider(),
          Row(children: [
            const Expanded(child: Text('Total', style: TextStyle(fontSize: 20))),
            Text(o.totalAmount.format(), style: const TextStyle(fontSize: 22, fontWeight: FontWeight.bold)),
          ]),
          if (o.transaction != null) Text('Transaction ${o.transaction!.txnRef} · ${o.transaction!.status}'),
          if (o.isRejected) ...[
            const SizedBox(height: 16),
            Card(
              color: const Color(0xFFFFEBEE),
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Text('${o.rejectionReason ?? 'Rejected'}\nCode: ${o.rejectionCode ?? '—'}',
                    style: const TextStyle(fontSize: 17)),
              ),
            ),
          ],
          const SizedBox(height: 24),
          if (o.isPaid)
            FilledButton.icon(
              key: const Key('detail-fulfil'),
              onPressed: _busy ? null : () => _act(() => api.fulfilOrder(o.id), 'Marked as handed over'),
              icon: const Icon(Icons.local_shipping),
              label: const Text('Goods handed over'),
            ),
          if (o.isPendingPayment && !o.isFarmerApp) ...[
            FilledButton.icon(
              onPressed: () => Navigator.of(context).pushReplacement(
                MaterialPageRoute(builder: (_) => OtpScreen(order: o, sendOnOpen: false)),
              ),
              icon: const Icon(Icons.password),
              label: const Text('Take payment with farmer\'s OTP'),
            ),
            const SizedBox(height: 8),
          ],
          if (o.isPendingPayment && o.isFarmerApp)
            const Text('Waiting for the farmer to pay in the farmer app. Do not hand over goods yet.',
                style: TextStyle(fontSize: 16, color: kAmber, fontWeight: FontWeight.w600)),
          if (o.isPaymentUnresolved)
            FilledButton.icon(
              onPressed: () => Navigator.of(context).pushReplacement(
                MaterialPageRoute(builder: (_) => PaymentCheckScreen(orderId: o.id)),
              ),
              icon: const Icon(Icons.hourglass_top),
              label: const Text('Check payment status'),
            ),
          if (o.isPendingPayment && !o.isFarmerApp)
            OutlinedButton(
              onPressed: _busy ? null : () => _act(() => api.cancelOrder(o.id), 'Order cancelled'),
              child: const Text('Cancel order'),
            ),
        ],
      ),
    );
  }
}
