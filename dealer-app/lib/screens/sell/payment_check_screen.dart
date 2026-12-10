import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../../api/models.dart';
import '../../app.dart';
import '../../ui/common.dart';
import 'otp_screen.dart';
import 'receipt_screen.dart';

/// Finds out from the server what happened to a payment whose result this
/// phone did not see, and keeps checking while the bank's answer is pending.
/// The screen never guesses: it shows only what the server says.
class PaymentCheckScreen extends StatefulWidget {
  const PaymentCheckScreen({
    super.key,
    required this.orderId,
    this.initialMessage,
    this.pollEvery = const Duration(seconds: 5),
  });

  final int orderId;
  final String? initialMessage;
  final Duration pollEvery;

  @override
  State<PaymentCheckScreen> createState() => _PaymentCheckScreenState();
}

class _PaymentCheckScreenState extends State<PaymentCheckScreen> {
  Order? _order;
  Object? _error;
  bool _checking = false;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _check());
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _check() async {
    _timer?.cancel();
    final app = AppScope.read(context);
    setState(() {
      _checking = true;
      _error = null;
    });
    try {
      final o = await app.api.getOrder(widget.orderId);
      if (!mounted) return;
      setState(() => _order = o);
      if (!o.isPaymentUnresolved) await app.store.removeUnresolved(o.id);
      if (!mounted) return;
      if (o.isPaid || o.isFulfilled) {
        await Navigator.of(context).pushReplacement(MaterialPageRoute(
          builder: (_) => ReceiptScreen(order: o, transaction: o.transaction),
        ));
        return;
      }
      if (o.isPaymentUnresolved) {
        _timer = Timer(widget.pollEvery, () {
          if (mounted) _check();
        });
      }
    } catch (e) {
      if (!mounted) return;
      setState(() => _error = e);
      _timer = Timer(widget.pollEvery, () {
        if (mounted) _check();
      });
    } finally {
      if (mounted) setState(() => _checking = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final o = _order;
    return Scaffold(
      appBar: AppBar(title: const Text('Payment status')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          if (o == null && _error == null) ...[
            const SizedBox(height: 40),
            const Center(child: CircularProgressIndicator()),
            const SizedBox(height: 16),
            const Text('Asking the server what happened to this payment…',
                textAlign: TextAlign.center, style: TextStyle(fontSize: 18)),
          ],
          if (_error != null) ...[
            ErrorPanel(error: _error!, onRetry: _check),
            const SizedBox(height: 8),
            const Text('Still checking automatically. Do not hand over goods until the result is known.',
                style: TextStyle(fontWeight: FontWeight.w600)),
          ],
          if (o != null) ..._forOrder(o),
          if (_checking && o != null) const Padding(padding: EdgeInsets.only(top: 12), child: LinearProgressIndicator()),
        ],
      ),
    );
  }

  List<Widget> _forOrder(Order o) {
    if (o.isPaymentUnresolved) {
      return [
        const Icon(Icons.hourglass_top, size: 72, color: kAmber),
        const Text('Waiting for the bank to confirm',
            key: Key('status-pending'),
            textAlign: TextAlign.center,
            style: TextStyle(fontSize: 24, fontWeight: FontWeight.bold, color: kAmber)),
        const SizedBox(height: 12),
        if (widget.initialMessage != null) Text(widget.initialMessage!, style: const TextStyle(fontSize: 17)),
        const SizedBox(height: 8),
        Text('Order ${o.orderNo} · ${o.totalAmount.format()}', style: const TextStyle(fontSize: 17)),
        const SizedBox(height: 12),
        const Text(
          'Do NOT pay again and do NOT hand over goods yet. This screen checks every few seconds. '
          'The farmer gets an SMS when the bank confirms.',
          style: TextStyle(fontSize: 17, fontWeight: FontWeight.w600),
        ),
        const SizedBox(height: 16),
        OutlinedButton.icon(onPressed: _check, icon: const Icon(Icons.refresh), label: const Text('Check now')),
      ];
    }
    if (o.isPendingPayment) {
      return [
        const Icon(Icons.info_outline, size: 72, color: Colors.blueGrey),
        const Text('Not paid',
            key: Key('status-not-paid'),
            textAlign: TextAlign.center,
            style: TextStyle(fontSize: 24, fontWeight: FontWeight.bold)),
        const SizedBox(height: 12),
        Text('Order ${o.orderNo} is still waiting for payment. No money was taken from the farmer.',
            style: const TextStyle(fontSize: 18)),
        const SizedBox(height: 16),
        FilledButton.icon(
          key: const Key('back-to-otp'),
          onPressed: () => Navigator.of(context).pushReplacement(
            MaterialPageRoute(builder: (_) => OtpScreen(order: o, sendOnOpen: false)),
          ),
          icon: const Icon(Icons.password),
          label: const Text('Enter the farmer\'s OTP'),
        ),
      ];
    }
    return [
      const Icon(Icons.block, size: 72, color: kRed),
      Text('Order ${o.status.replaceAll('_', ' ').toLowerCase()}',
          key: const Key('status-closed'),
          textAlign: TextAlign.center,
          style: const TextStyle(fontSize: 24, fontWeight: FontWeight.bold, color: kRed)),
      const SizedBox(height: 12),
      Text(o.rejectionReason ?? 'This order was not paid. No money was taken from the farmer.',
          style: const TextStyle(fontSize: 18)),
      if (o.rejectionCode != null) Text('Code: ${o.rejectionCode}', style: const TextStyle(color: Colors.black54)),
      const SizedBox(height: 16),
      FilledButton(onPressed: () => Navigator.of(context).popUntil((r) => r.isFirst), child: const Text('Done')),
    ];
  }
}
