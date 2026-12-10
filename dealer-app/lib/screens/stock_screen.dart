import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';

import '../api/models.dart';
import '../app.dart';
import '../ui/common.dart';

/// The dealer holds the stock and keeps these numbers true. An order for an
/// item at zero is rejected and shows up as a restock alert.
class StockScreen extends StatefulWidget {
  const StockScreen({super.key, this.highlightProductIds = const {}});

  final Set<int> highlightProductIds;

  @override
  State<StockScreen> createState() => _StockScreenState();
}

class _StockScreenState extends State<StockScreen> {
  int _reloadToken = 0;

  Future<void> _edit(StockItem s) async {
    final ctrl = TextEditingController(text: '${s.quantity}');
    final value = await showDialog<int>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text(s.name),
        content: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('Units: ${s.unit}'),
          const SizedBox(height: 12),
          TextField(
            key: const Key('stock-qty-field'),
            controller: ctrl,
            autofocus: true,
            keyboardType: TextInputType.number,
            inputFormatters: [FilteringTextInputFormatter.digitsOnly],
            style: const TextStyle(fontSize: 28),
            decoration: const InputDecoration(labelText: 'Quantity in the shop now'),
          ),
        ]),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c), child: const Text('Cancel')),
          FilledButton(
            key: const Key('stock-save'),
            onPressed: () {
              final v = int.tryParse(ctrl.text);
              if (v != null && v >= 0) Navigator.pop(c, v);
            },
            child: const Text('Save'),
          ),
        ],
      ),
    );
    if (value == null || !mounted) return;
    try {
      await AppScope.read(context).api.setStock(s.productId, value);
      if (!mounted) return;
      showSnack(context, '${s.name}: stock set to $value');
      setState(() => _reloadToken++);
    } catch (e) {
      if (mounted) showSnack(context, 'Not saved: ${describeError(e)}', error: true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final api = AppScope.of(context).api;
    return Scaffold(
      appBar: AppBar(title: const Text('Stock')),
      body: AsyncView<List<StockItem>>(
        key: ValueKey(_reloadToken),
        load: api.stock,
        builder: (context, items, reload) => RefreshIndicator(
          onRefresh: reload,
          child: ListView.separated(
            itemCount: items.length,
            separatorBuilder: (_, _) => const Divider(height: 1),
            itemBuilder: (context, i) {
              final s = items[i];
              final empty = s.quantity == 0;
              return ListTile(
                key: Key('stock-${s.productId}'),
                tileColor: widget.highlightProductIds.contains(s.productId) ? const Color(0xFFFFF8E1) : null,
                contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6),
                title: Text(s.name, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w600)),
                subtitle: Text('${s.category} · ${s.unitPrice.format()} per ${s.unit}'
                    '${s.updatedAt != null ? '\nUpdated ${formatTime(s.updatedAt)}' : ''}'),
                trailing: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
                  Text('${s.quantity}',
                      style: TextStyle(fontSize: 26, fontWeight: FontWeight.bold, color: empty ? kRed : null)),
                  Text(empty ? 'OUT' : 'in stock', style: TextStyle(color: empty ? kRed : Colors.black54)),
                ]),
                onTap: () => _edit(s),
              );
            },
          ),
        ),
      ),
    );
  }
}
