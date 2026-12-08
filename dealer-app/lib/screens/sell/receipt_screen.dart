import 'package:material_ui/material_ui.dart';

import '../../api/models.dart';
import '../../app.dart';
import '../../ui/common.dart';

/// The sale went through. Shown to the farmer across the counter; the farmer
/// also receives an SMS receipt from the backend.
class ReceiptScreen extends StatefulWidget {
  const ReceiptScreen({super.key, required this.order, this.transaction, this.message});

  final Order order;
  final Txn? transaction;
  final String? message;

  @override
  State<ReceiptScreen> createState() => _ReceiptScreenState();
}

class _ReceiptScreenState extends State<ReceiptScreen> {
  late Order _order = widget.order;
  bool _busy = false;

  Txn? get _txn => widget.transaction ?? _order.transaction;

  Future<void> _fulfil() async {
    setState(() => _busy = true);
    try {
      final o = await AppScope.read(context).api.fulfilOrder(_order.id);
      if (mounted) setState(() => _order = o);
    } catch (e) {
      if (mounted) showSnack(context, describeError(e), error: true);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final o = _order;
    final t = _txn;
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) Navigator.of(context).popUntil((r) => r.isFirst);
      },
      child: Scaffold(
        appBar: AppBar(title: const Text('Receipt'), automaticallyImplyLeading: false),
        body: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            const Icon(Icons.check_circle, size: 88, color: kGreen),
            Text(o.isFulfilled ? 'PAID · GOODS HANDED OVER' : 'PAID',
                key: const Key('receipt-status'),
                textAlign: TextAlign.center,
                style: const TextStyle(fontSize: 30, fontWeight: FontWeight.bold, color: kGreen)),
            const SizedBox(height: 8),
            Text(widget.message ?? 'Payment successful. You may hand over the goods.',
                textAlign: TextAlign.center, style: const TextStyle(fontSize: 18)),
            const SizedBox(height: 16),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  _row('Order', o.orderNo),
                  _row('Farmer', o.farmerName ?? ''),
                  _row('Shop', o.dealerShopName ?? ''),
                  if (o.paidAt != null) _row('Paid at', formatTime(o.paidAt)),
                  const Divider(),
                  for (final it in o.items)
                    _row('${it.quantity} × ${it.productName}', it.lineTotal.format()),
                  const Divider(),
                  _row('Total', o.totalAmount.format(), bold: true, key: const Key('receipt-total')),
                  if (t != null) ...[
                    const Divider(),
                    _row('Transaction', t.txnRef, key: const Key('receipt-txn')),
                    _row('Status', t.status),
                    if (t.balanceAfter != null) _row('Farmer card balance now', t.balanceAfter!.format()),
                  ],
                ]),
              ),
            ),
            const SizedBox(height: 8),
            const Text('An SMS receipt has been sent to the farmer\'s phone.',
                textAlign: TextAlign.center, style: TextStyle(fontSize: 16, color: Colors.black54)),
            const SizedBox(height: 16),
            if (o.isPaid)
              FilledButton.icon(
                key: const Key('fulfil'),
                onPressed: _busy ? null : _fulfil,
                icon: const Icon(Icons.local_shipping),
                label: Text(_busy ? 'Saving…' : 'Goods handed over'),
              ),
            const SizedBox(height: 12),
            OutlinedButton(
              key: const Key('receipt-done'),
              onPressed: () => Navigator.of(context).popUntil((r) => r.isFirst),
              child: const Text('Done — next customer'),
            ),
          ],
        ),
      ),
    );
  }

  Widget _row(String label, String value, {bool bold = false, Key? key}) {
    final style = TextStyle(fontSize: bold ? 20 : 16, fontWeight: bold ? FontWeight.bold : FontWeight.normal);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Expanded(child: Text(label, style: style)),
        const SizedBox(width: 12),
        Flexible(child: Text(value, key: key, style: style, textAlign: TextAlign.right)),
      ]),
    );
  }
}
