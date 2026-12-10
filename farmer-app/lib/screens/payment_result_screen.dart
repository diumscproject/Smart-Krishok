import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../api/models.dart';
import '../state/app_state.dart';
import '../state/payment_controller.dart';
import '../ui/common.dart';
import '../ui/rule_trace.dart';
import 'otp_screen.dart';

/// The end of the purchase. Every state is explicit: paid (receipt), pending at the bank
/// (do not pay again), rejected (with the rule that stopped it), or unknown because the
/// network dropped (check again, which is always safe).
class PaymentResultScreen extends StatefulWidget {
  const PaymentResultScreen({super.key, required this.orderId, required PaymentOutcome this.initial, this.order});
  const PaymentResultScreen.checking({super.key, required this.orderId})
      : initial = null,
        order = null;

  final int orderId;
  final PaymentOutcome? initial;
  final Order? order;

  @override
  State<PaymentResultScreen> createState() => _PaymentResultScreenState();
}

class _PaymentResultScreenState extends State<PaymentResultScreen> {
  PaymentOutcome? _outcome;
  bool _checking = false;
  Timer? _poll;
  int _polls = 0;

  @override
  void initState() {
    super.initState();
    _outcome = widget.initial;
    if (_outcome == null) {
      WidgetsBinding.instance.addPostFrameCallback((_) => _check());
    } else {
      _maybePoll();
    }
  }

  @override
  void dispose() {
    _poll?.cancel();
    super.dispose();
  }

  void _maybePoll() {
    _poll?.cancel();
    if (_outcome?.status == PayStatus.pending && _polls < 24) {
      _poll = Timer(const Duration(seconds: 5), () {
        _polls++;
        _check();
      });
    }
  }

  Future<void> _check() async {
    if (!mounted) return;
    setState(() => _checking = true);
    final o = await AppScope.read(context).payments.checkStatus(widget.orderId);
    if (!mounted) return;
    setState(() {
      _outcome = o;
      _checking = false;
    });
    _maybePoll();
    if (o.status == PayStatus.paid) AppScope.read(context).refresh().catchError((_) {});
  }

  @override
  Widget build(BuildContext context) {
    final o = _outcome;
    return Scaffold(
      appBar: AppBar(title: const Text('Payment')),
      body: o == null
          ? const Center(child: CircularProgressIndicator())
          : ListView(padding: const EdgeInsets.all(16), children: [
              ...switch (o.status) {
                PayStatus.paid => _paid(o),
                PayStatus.pending => _pending(o),
                PayStatus.rejected => _rejected(o),
                PayStatus.unknown => _unknown(o),
                PayStatus.retryOtp => _notPaid(o),
              },
              const SizedBox(height: 24),
              OutlinedButton(
                key: const Key('backHome'),
                onPressed: () => Navigator.of(context).popUntil((r) => r.isFirst),
                child: const Text('Back to home'),
              ),
            ]),
    );
  }

  List<Widget> _paid(PaymentOutcome o) => [
        const Icon(Icons.check_circle, color: krishokGreen, size: 88),
        const Text('Payment successful', key: Key('paidTitle'), textAlign: TextAlign.center,
            style: TextStyle(fontSize: 28, fontWeight: FontWeight.bold, color: krishokGreen)),
        const SizedBox(height: 6),
        const Text('Show this receipt to the dealer to collect your goods. An SMS receipt was sent.',
            textAlign: TextAlign.center, style: TextStyle(fontSize: 17)),
        const SizedBox(height: 16),
        Receipt(order: o.order ?? widget.order, transaction: o.transaction),
      ];

  List<Widget> _pending(PaymentOutcome o) => [
        const Icon(Icons.hourglass_top, color: warnOrange, size: 88),
        const Text('Waiting for bank confirmation', key: Key('pendingTitle'), textAlign: TextAlign.center,
            style: TextStyle(fontSize: 26, fontWeight: FontWeight.bold, color: warnOrange)),
        const SizedBox(height: 10),
        Text(o.message, textAlign: TextAlign.center, style: const TextStyle(fontSize: 18)),
        const SizedBox(height: 8),
        const Text('Do NOT pay again. Money is on hold, not lost.',
            textAlign: TextAlign.center, style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
        const SizedBox(height: 16),
        _checkButton('Check now'),
        if (o.order != null || widget.order != null) ...[
          const SizedBox(height: 16),
          Receipt(order: o.order ?? widget.order, transaction: o.transaction),
        ],
      ];

  List<Widget> _rejected(PaymentOutcome o) => [
        if (o.error != null)
          RejectionView(error: o.error!, title: 'Payment refused')
        else ...[
          const Icon(Icons.block, color: rejectRed, size: 88),
          const Text('Payment refused', textAlign: TextAlign.center,
              style: TextStyle(fontSize: 26, fontWeight: FontWeight.bold, color: rejectRed)),
          const SizedBox(height: 10),
          Text(o.message, key: const Key('rejectionMessage'), textAlign: TextAlign.center,
              style: const TextStyle(fontSize: 20)),
        ],
        const SizedBox(height: 10),
        const Text('Nothing was taken from your card. Start a new order if you want to try again.',
            textAlign: TextAlign.center, style: TextStyle(fontSize: 16)),
      ];

  List<Widget> _unknown(PaymentOutcome o) => [
        const Icon(Icons.wifi_off, color: warnOrange, size: 88),
        const Text('Not confirmed yet', key: Key('unknownTitle'), textAlign: TextAlign.center,
            style: TextStyle(fontSize: 26, fontWeight: FontWeight.bold, color: warnOrange)),
        const SizedBox(height: 10),
        Text(o.message, textAlign: TextAlign.center, style: const TextStyle(fontSize: 18)),
        const SizedBox(height: 16),
        _checkButton('Check again'),
      ];

  List<Widget> _notPaid(PaymentOutcome o) => [
        const Icon(Icons.info_outline, color: Colors.blueGrey, size: 88),
        const Text('Not paid', textAlign: TextAlign.center, style: TextStyle(fontSize: 26, fontWeight: FontWeight.bold)),
        const SizedBox(height: 10),
        Text(o.message, textAlign: TextAlign.center, style: const TextStyle(fontSize: 18)),
        if (o.order != null) ...[
          const SizedBox(height: 16),
          ElevatedButton(
            onPressed: () => Navigator.of(context)
                .pushReplacement(MaterialPageRoute(builder: (_) => OtpScreen(order: o.order!))),
            child: const Text('Pay now'),
          ),
        ],
      ];

  Widget _checkButton(String label) => ElevatedButton.icon(
        key: const Key('checkAgain'),
        onPressed: _checking ? null : _check,
        icon: _checking
            ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(color: Colors.white, strokeWidth: 2))
            : const Icon(Icons.refresh),
        label: Text(_checking ? 'Checking…' : label),
      );
}

/// A plain receipt for an order and its payment.
class Receipt extends StatelessWidget {
  const Receipt({super.key, required this.order, this.transaction});
  final Order? order;
  final Transaction? transaction;

  @override
  Widget build(BuildContext context) {
    final o = order;
    final t = transaction ?? o?.transaction;
    Widget row(String k, String v, {bool bold = false}) => Padding(
          padding: const EdgeInsets.symmetric(vertical: 3),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            SizedBox(width: 130, child: Text(k, style: const TextStyle(fontSize: 16, color: Colors.black54))),
            Expanded(
                child: Text(v, style: TextStyle(fontSize: 17, fontWeight: bold ? FontWeight.bold : FontWeight.normal))),
          ]),
        );
    return Card(
      key: const Key('receipt'),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Text('RECEIPT', style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold, letterSpacing: 2)),
          const Divider(),
          if (o != null) ...[
            row('Order', o.orderNo),
            row('Dealer', o.dealerShopName ?? '-'),
            row('Status', o.status.replaceAll('_', ' ')),
            row('Date', formatDateTime(o.paidAt ?? o.createdAt)),
            const Divider(),
            for (final i in o.items) row('${i.quantity} × ${i.productName}', i.lineTotal.format()),
            const Divider(),
            row('Total', o.totalAmount.format(), bold: true),
          ],
          if (t != null) ...[
            row('Transaction', t.txnRef),
            row('Payment', t.status.replaceAll('_', ' ')),
            if (t.balanceAfter != null) row('Balance after', t.balanceAfter!.format(), bold: true),
          ],
        ]),
      ),
    );
  }
}
