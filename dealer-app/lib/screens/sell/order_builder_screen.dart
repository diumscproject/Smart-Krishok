import 'package:material_ui/material_ui.dart';

import '../../api/api_client.dart';
import '../../api/models.dart';
import '../../api/money.dart';
import '../../app.dart';
import '../../ui/common.dart';
import 'otp_screen.dart';
import 'rejection_screen.dart';

/// Step 2 of a counter sale: build the order from what this farmer may buy here.
///
/// Limits and stock are shown so the dealer can get it right first time, but
/// they are not enforced here. The backend rule engine is the only judge, and
/// a rejected order is logged with its reason, which is what the audit trail
/// is for.
class OrderBuilderScreen extends StatefulWidget {
  const OrderBuilderScreen({super.key, required this.farmer});

  final FarmerMatch farmer;

  @override
  State<OrderBuilderScreen> createState() => _OrderBuilderScreenState();
}

class _OrderBuilderScreenState extends State<OrderBuilderScreen> {
  List<CatalogueItem>? _items;
  Object? _loadError;
  bool _otherZone = false;
  final Map<int, int> _qty = {};
  bool _placing = false;
  Object? _placeError;

  /// One key per order being built. Reused if "Place order" is retried after
  /// a dropped connection, so the backend returns the same order instead of a
  /// second one. Changed whenever the basket changes.
  String _orderKey = newIdempotencyKey();

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _load());
  }

  Future<void> _load() async {
    final api = AppScope.read(context).api;
    setState(() {
      _loadError = null;
      _items = null;
    });
    try {
      final items = await api.farmerCatalogue(widget.farmer.farmerId);
      if (mounted) setState(() => _items = items);
    } on ApiException catch (e) {
      if (e.code == 'DEALER_OUT_OF_ZONE') {
        // Show the shop's own stock so the attempt can still be made and the
        // backend can reject and log it. Nothing here can override the zone rule.
        try {
          final stock = await api.stock();
          if (mounted) {
            setState(() {
              _otherZone = true;
              _items = stock.map(CatalogueItem.fromStock).toList();
            });
          }
        } catch (e2) {
          if (mounted) setState(() => _loadError = e2);
        }
      } else if (mounted) {
        setState(() => _loadError = e);
      }
    } catch (e) {
      if (mounted) setState(() => _loadError = e);
    }
  }

  Money get _total {
    var t = Money.zero;
    for (final it in _items ?? const <CatalogueItem>[]) {
      t += it.unitPrice * (_qty[it.productId] ?? 0);
    }
    return t;
  }

  int get _lineCount => _qty.values.where((q) => q > 0).length;

  void _change(CatalogueItem it, int delta) {
    setState(() {
      final q = ((_qty[it.productId] ?? 0) + delta).clamp(0, 999);
      _qty[it.productId] = q;
      _orderKey = newIdempotencyKey();
      _placeError = null;
    });
  }

  Future<void> _place() async {
    final api = AppScope.read(context).api;
    setState(() {
      _placing = true;
      _placeError = null;
    });
    try {
      final order = await api.createOrder(
        farmerId: widget.farmer.farmerId,
        quantities: Map.of(_qty)..removeWhere((_, q) => q <= 0),
        idempotencyKey: _orderKey,
      );
      if (!mounted) return;
      if (!order.isPendingPayment) {
        // A repeat of an earlier request whose order has since moved on.
        setState(() => _placeError = 'Order ${order.orderNo} is already ${order.status}. Start a new order.');
        return;
      }
      await Navigator.of(context).pushReplacement(
        MaterialPageRoute(builder: (_) => OtpScreen(order: order, farmer: widget.farmer)),
      );
    } on ApiException catch (e) {
      if (!mounted) return;
      if (e.isRuleRejection) {
        await Navigator.of(context).pushReplacement(
          MaterialPageRoute(builder: (_) => RejectionScreen(error: e, title: 'Order rejected')),
        );
      } else {
        setState(() => _placeError = e);
      }
    } catch (e) {
      if (mounted) setState(() => _placeError = e);
    } finally {
      if (mounted) setState(() => _placing = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final f = widget.farmer;
    return Scaffold(
      appBar: AppBar(title: Text('Order for ${f.name}')),
      body: Column(children: [
        Material(
          color: const Color(0xFFE8F5E9),
          child: ListTile(
            leading: const Icon(Icons.person, color: kGreen, size: 32),
            title: Text(f.name, style: const TextStyle(fontSize: 19, fontWeight: FontWeight.bold)),
            subtitle: Text('${f.phoneMasked} · ${f.zoneName} · ${f.hasSmartphone ? 'Smartphone' : 'Feature phone'}'),
          ),
        ),
        if (_otherZone)
          Container(
            key: const Key('other-zone-banner'),
            width: double.infinity,
            color: const Color(0xFFFFEBEE),
            padding: const EdgeInsets.all(12),
            child: const Text(
              'This farmer is registered in another zone. Farmers may only buy from dealers in their own zone. '
              'If you place this order the system will reject it and record the attempt.',
              style: TextStyle(color: kRed, fontSize: 16, fontWeight: FontWeight.w600),
            ),
          ),
        Expanded(child: _body()),
        _bottomBar(),
      ]),
    );
  }

  Widget _body() {
    if (_loadError != null) {
      return ListView(padding: const EdgeInsets.all(16), children: [ErrorPanel(error: _loadError!, onRetry: _load)]);
    }
    final items = _items;
    if (items == null) return const Center(child: CircularProgressIndicator());
    if (items.isEmpty) {
      return const Center(
        child: Padding(
          padding: EdgeInsets.all(24),
          child: Text('Nothing approved under this farmer\'s scheme is stocked here.', style: TextStyle(fontSize: 18)),
        ),
      );
    }
    return ListView.separated(
      padding: const EdgeInsets.only(bottom: 16),
      itemCount: items.length,
      separatorBuilder: (_, _) => const Divider(height: 1),
      itemBuilder: (context, i) => _itemRow(items[i]),
    );
  }

  Widget _itemRow(CatalogueItem it) {
    final q = _qty[it.productId] ?? 0;
    final warnings = <String>[
      if (q > it.inStock) 'Only ${it.inStock} in stock',
      if (it.limitKnown && q > it.remainingLimit) 'Over season limit (${it.remainingLimit} left)',
    ];
    return Padding(
      key: Key('item-${it.productId}'),
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
      child: Row(children: [
        Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(it.name, style: const TextStyle(fontSize: 19, fontWeight: FontWeight.w600)),
            Text('${it.unitPrice.format()} per ${it.unit}', style: const TextStyle(fontSize: 15)),
            Text(
              [
                'In stock: ${it.inStock}',
                if (it.limitKnown) 'Season limit: ${it.remainingLimit} of ${it.seasonLimit} left',
              ].join('   ·   '),
              style: TextStyle(fontSize: 14, color: it.inStock == 0 ? kRed : Colors.black54),
            ),
            for (final w in warnings)
              Text('⚠ $w — the system will reject this', style: const TextStyle(color: kAmber, fontSize: 14)),
          ]),
        ),
        IconButton.outlined(
          key: Key('minus-${it.productId}'),
          onPressed: q > 0 && !_placing ? () => _change(it, -1) : null,
          icon: const Icon(Icons.remove),
        ),
        SizedBox(
          width: 44,
          child: Text('$q',
              key: Key('qty-${it.productId}'),
              textAlign: TextAlign.center,
              style: const TextStyle(fontSize: 22, fontWeight: FontWeight.bold)),
        ),
        IconButton.filled(
          key: Key('plus-${it.productId}'),
          onPressed: _placing ? null : () => _change(it, 1),
          icon: const Icon(Icons.add),
        ),
      ]),
    );
  }

  Widget _bottomBar() {
    return Material(
      elevation: 8,
      child: SafeArea(
        top: false,
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            if (_placeError != null) ...[ErrorPanel(error: _placeError!), const SizedBox(height: 8)],
            Row(children: [
              Expanded(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text('$_lineCount item${_lineCount == 1 ? '' : 's'}', style: const TextStyle(color: Colors.black54)),
                  Text(_total.format(),
                      key: const Key('order-total'),
                      style: const TextStyle(fontSize: 24, fontWeight: FontWeight.bold)),
                ]),
              ),
              FilledButton.icon(
                key: const Key('place-order'),
                onPressed: _lineCount == 0 || _placing ? null : _place,
                icon: _placing
                    ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2))
                    : const Icon(Icons.send),
                label: Text(_placing ? 'Checking…' : 'Place order'),
              ),
            ]),
          ]),
        ),
      ),
    );
  }
}
