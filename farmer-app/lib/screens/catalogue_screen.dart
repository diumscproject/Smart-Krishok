import 'package:material_ui/material_ui.dart';

import '../api/models.dart';
import '../api/money.dart';
import '../state/app_state.dart';
import '../ui/common.dart';
import 'order_review_screen.dart';

/// The approved products under the farmer's scheme that this dealer carries, with stock and
/// the farmer's remaining season limit. The farmer builds a cart here.
class CatalogueScreen extends StatefulWidget {
  const CatalogueScreen({super.key, required this.dealerId, required this.shopName, this.initialCart = const {}});
  final int dealerId;
  final String shopName;
  final Map<int, int> initialCart;

  @override
  State<CatalogueScreen> createState() => _CatalogueScreenState();
}

class _CatalogueScreenState extends State<CatalogueScreen> {
  late final Map<int, int> _cart = Map.of(widget.initialCart);
  List<CatalogueItem> _items = const [];

  Money get _total {
    var t = Money.zero;
    for (final it in _items) {
      t += it.unitPrice.times(_cart[it.productId] ?? 0);
    }
    return t;
  }

  int get _count => _cart.values.fold(0, (a, b) => a + b);

  /// Upper bound for the + button. Normally the season limit, so the farmer is not led into
  /// a rejection. Demo mode lifts it so the presenter can show the rule engine refusing.
  int _cap(CatalogueItem it, bool demo) => demo ? 99 : it.remainingLimit;

  void _change(CatalogueItem it, int delta, bool demo) {
    final q = (_cart[it.productId] ?? 0) + delta;
    setState(() {
      if (q <= 0) {
        _cart.remove(it.productId);
      } else if (q <= _cap(it, demo)) {
        _cart[it.productId] = q;
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final demo = app.demoMode;
    return Scaffold(
      appBar: AppBar(title: Text(widget.shopName)),
      body: Loader<List<CatalogueItem>>(
        load: () async {
          final items = await app.api.catalogue(widget.dealerId);
          _items = items;
          return items;
        },
        empty: 'This dealer has no approved products for your scheme.',
        builder: (context, items, _) => ListView.builder(
          padding: const EdgeInsets.fromLTRB(12, 12, 12, 100),
          itemCount: items.length,
          itemBuilder: (context, i) => _ProductCard(
            item: items[i],
            qty: _cart[items[i].productId] ?? 0,
            cap: _cap(items[i], demo),
            onAdd: () => _change(items[i], 1, demo),
            onRemove: () => _change(items[i], -1, demo),
          ),
        ),
      ),
      bottomNavigationBar: _count == 0
          ? null
          : SafeArea(
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: ElevatedButton(
                  key: const Key('reviewOrder'),
                  onPressed: () => Navigator.of(context).push(MaterialPageRoute(
                    builder: (_) => OrderReviewScreen(
                      dealerId: widget.dealerId,
                      shopName: widget.shopName,
                      lines: [
                        for (final it in _items)
                          if ((_cart[it.productId] ?? 0) > 0) CartLine(it, _cart[it.productId]!)
                      ],
                    ),
                  )),
                  child: Text('Review order ($_count) · ${_total.format()}'),
                ),
              ),
            ),
    );
  }
}

class _ProductCard extends StatelessWidget {
  const _ProductCard(
      {required this.item, required this.qty, required this.cap, required this.onAdd, required this.onRemove});
  final CatalogueItem item;
  final int qty, cap;
  final VoidCallback onAdd, onRemove;

  @override
  Widget build(BuildContext context) {
    final out = item.inStock <= 0;
    final overStock = qty > item.inStock;
    final overLimit = qty > item.remainingLimit;
    return Card(
      key: Key('product-${item.productId}'),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(item.name, style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w600)),
                if (item.nameBn != null) Text(item.nameBn!, style: const TextStyle(fontSize: 16)),
                Text('${item.category} · ${item.unit}', style: const TextStyle(fontSize: 14, color: Colors.black54)),
              ]),
            ),
            Text(item.unitPrice.format(), style: const TextStyle(fontSize: 20, fontWeight: FontWeight.bold)),
          ]),
          const SizedBox(height: 6),
          Wrap(spacing: 12, children: [
            Text(out ? 'Out of stock' : 'In stock: ${item.inStock}',
                style: TextStyle(fontSize: 15, color: out ? rejectRed : krishokGreen, fontWeight: FontWeight.w600)),
            Text('Your season limit left: ${item.remainingLimit} of ${item.seasonLimit}',
                style: const TextStyle(fontSize: 15)),
          ]),
          const SizedBox(height: 8),
          Row(children: [
            IconButton.filledTonal(
                key: Key('remove-${item.productId}'),
                iconSize: 30,
                onPressed: qty > 0 ? onRemove : null,
                icon: const Icon(Icons.remove)),
            SizedBox(
              width: 48,
              child: Text('$qty', key: Key('qty-${item.productId}'), textAlign: TextAlign.center,
                  style: const TextStyle(fontSize: 26, fontWeight: FontWeight.bold)),
            ),
            IconButton.filled(
                key: Key('add-${item.productId}'),
                iconSize: 30,
                onPressed: qty < cap ? onAdd : null,
                icon: const Icon(Icons.add)),
            const SizedBox(width: 8),
            Expanded(
              child: Text(qty > 0 ? item.unitPrice.times(qty).format() : '',
                  textAlign: TextAlign.end, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w600)),
            ),
          ]),
          if (overStock)
            const Padding(
              padding: EdgeInsets.only(top: 6),
              child: Text('More than the dealer has. The order will be refused and the dealer asked to restock.',
                  style: TextStyle(color: warnOrange, fontSize: 14)),
            ),
          if (overLimit)
            const Padding(
              padding: EdgeInsets.only(top: 6),
              child: Text('Above your season limit. The order will be refused.',
                  style: TextStyle(color: rejectRed, fontSize: 14)),
            ),
        ]),
      ),
    );
  }
}
