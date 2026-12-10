import 'package:material_ui/material_ui.dart';
import 'package:uuid/uuid.dart';

import '../api/api_client.dart';
import '../api/models.dart';
import '../api/money.dart';
import '../state/app_state.dart';
import '../ui/common.dart';
import '../ui/rule_trace.dart';
import 'otp_screen.dart';

class CartLine {
  CartLine(this.item, this.quantity);
  final CatalogueItem item;
  final int quantity;
  Money get total => item.unitPrice.times(quantity);
}

/// Confirms the cart and places the order (rule checks 1–7 on the server; no money held).
class OrderReviewScreen extends StatefulWidget {
  const OrderReviewScreen({super.key, required this.dealerId, required this.shopName, required this.lines});
  final int dealerId;
  final String shopName;
  final List<CartLine> lines;

  @override
  State<OrderReviewScreen> createState() => _OrderReviewScreenState();
}

class _OrderReviewScreenState extends State<OrderReviewScreen> {
  /// One key for this order attempt: a retry after a dropped connection returns the same
  /// order instead of creating a second one.
  final String _orderKey = const Uuid().v4();
  bool _busy = false;
  ApiException? _error;

  Money get _total => widget.lines.fold(Money.zero, (t, l) => t + l.total);

  Future<void> _place() async {
    final app = AppScope.read(context);
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final order = await app.api.createOrder(
        dealerId: widget.dealerId,
        items: {for (final l in widget.lines) l.item.productId: l.quantity},
        idempotencyKey: _orderKey,
      );
      if (!mounted) return;
      if (order.status == 'REJECTED') {
        // Defensive: a replayed rejected order.
        setState(() => _error = ApiException(422, order.rejectionCode ?? 'REJECTED',
            order.rejectionReason ?? 'Order rejected'));
        return;
      }
      await Navigator.of(context).pushReplacement(MaterialPageRoute(builder: (_) => OtpScreen(order: order)));
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final available = app.farmer?.card?.available;
    final rejected = _error != null && _error!.statusCode == 422;
    return Scaffold(
      appBar: AppBar(title: const Text('Review order')),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        if (rejected) ...[
          RejectionView(error: _error!, title: 'Order refused'),
          const SizedBox(height: 20),
          ElevatedButton(onPressed: () => Navigator.of(context).pop(), child: const Text('Change order')),
        ] else ...[
          Text('Dealer: ${widget.shopName}', style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w600)),
          const SizedBox(height: 12),
          Card(
            child: Column(children: [
              for (final l in widget.lines)
                ListTile(
                  title: Text(l.item.name, style: const TextStyle(fontSize: 18)),
                  subtitle: Text('${l.quantity} × ${l.item.unitPrice.format()} (${l.item.unit})'),
                  trailing: Text(l.total.format(), style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w600)),
                ),
              const Divider(height: 1),
              ListTile(
                title: const Text('Total', style: TextStyle(fontSize: 22, fontWeight: FontWeight.bold)),
                trailing: Text(_total.format(), key: const Key('orderTotal'),
                    style: const TextStyle(fontSize: 22, fontWeight: FontWeight.bold)),
              ),
            ]),
          ),
          if (available != null) ...[
            const SizedBox(height: 8),
            Text('Card balance: ${available.format()}', style: const TextStyle(fontSize: 18)),
            if (_total > available)
              const Text('Your balance is not enough. The order will be refused.',
                  style: TextStyle(color: rejectRed, fontSize: 16)),
          ],
          const SizedBox(height: 8),
          const Text('Next, a one-time code is sent to your phone. Nothing is paid until you enter it.',
              style: TextStyle(fontSize: 16, color: Colors.black54)),
          const SizedBox(height: 20),
          if (_error != null) ...[ErrorPanel(error: _error!), const SizedBox(height: 12)],
          ElevatedButton(
            key: const Key('placeOrder'),
            onPressed: _busy ? null : _place,
            child: _busy
                ? const Row(mainAxisAlignment: MainAxisAlignment.center, children: [
                    SizedBox(width: 22, height: 22, child: CircularProgressIndicator(color: Colors.white)),
                    SizedBox(width: 12),
                    Flexible(child: Text('Placing order…', overflow: TextOverflow.ellipsis)),
                  ])
                : Text(_error == null ? 'Place order' : 'Try again'),
          ),
        ],
      ]),
    );
  }
}
