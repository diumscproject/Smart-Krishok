import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';

import '../../api/api_client.dart';
import '../../api/models.dart';
import '../../app.dart';
import '../../state/settings_store.dart';
import '../../ui/common.dart';
import 'payment_check_screen.dart';
import 'receipt_screen.dart';
import 'rejection_screen.dart';

/// Step 3 of a counter sale: the farmer's one-time password.
///
/// The code goes to the FARMER's own phone, never the dealer's. The farmer
/// reads it out and the dealer types it here. Nothing is paid without it.
class OtpScreen extends StatefulWidget {
  const OtpScreen({super.key, required this.order, this.farmer, this.sendOnOpen = true});

  final Order order;
  final FarmerMatch? farmer;
  final bool sendOnOpen;

  @override
  State<OtpScreen> createState() => _OtpScreenState();
}

enum _PayState { idle, paying, unknown }

class _OtpScreenState extends State<OtpScreen> {
  final _otp = TextEditingController();
  OtpIssued? _issued;
  DateTime? _expiresAtLocal;
  bool _sending = false;
  Object? _sendError;

  _PayState _payState = _PayState.idle;
  Object? _payError;
  String? _payNotice;

  /// The payment attempt in flight: its key is reused for every retry of the
  /// same code, so a retry can never debit twice.
  String? _attemptKey;
  String? _attemptOtp;

  Timer? _ticker;
  int _secondsLeft = 0;

  Order get order => widget.order;

  @override
  void initState() {
    super.initState();
    if (widget.sendOnOpen) WidgetsBinding.instance.addPostFrameCallback((_) => _sendOtp());
  }

  @override
  void dispose() {
    _ticker?.cancel();
    _otp.dispose();
    super.dispose();
  }

  void _startCountdown(int seconds) {
    _ticker?.cancel();
    _expiresAtLocal = DateTime.now().add(Duration(seconds: seconds));
    _secondsLeft = seconds;
    _ticker = Timer.periodic(const Duration(seconds: 1), (_) {
      if (!mounted) return;
      final left = _expiresAtLocal!.difference(DateTime.now()).inSeconds;
      setState(() => _secondsLeft = left < 0 ? 0 : left);
      if (left <= 0) _ticker?.cancel();
    });
  }

  Future<void> _sendOtp() async {
    setState(() {
      _sending = true;
      _sendError = null;
      _payError = null;
      _payNotice = null;
    });
    try {
      final issued = await AppScope.read(context).api.requestOtp(order.id);
      if (!mounted) return;
      setState(() {
        _issued = issued;
        _otp.clear();
      });
      _startCountdown(issued.expiresInSeconds);
    } on ApiException catch (e) {
      if (!mounted) return;
      if (e.orderRejected || e.code == 'ORDER_NOT_PAYABLE') {
        await _resolveFromServer();
      } else {
        setState(() => _sendError = e);
      }
    } catch (e) {
      if (mounted) setState(() => _sendError = e);
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  Future<void> _fillDemoOtp() async {
    try {
      final code = await AppScope.read(context).api.debugOtpForOrder(order.id);
      if (!mounted) return;
      if (code == null) {
        showSnack(context, 'No OTP found for this order yet. Send one first.', error: true);
      } else {
        _otp.text = code;
        showSnack(context, 'Demo: filled the OTP the farmer received ($code)');
      }
    } catch (e) {
      if (mounted) showSnack(context, 'Demo OTP unavailable: ${describeError(e)}', error: true);
    }
  }

  Future<void> _pay({bool retrySame = false}) async {
    final app = AppScope.read(context);
    final code = retrySame ? _attemptOtp! : _otp.text.trim();
    if (!retrySame) {
      if (!RegExp(r'^\d{4,8}$').hasMatch(code)) {
        setState(() => _payError = 'Type the code the farmer reads from his phone.');
        return;
      }
      // A new code is a new attempt; the same code after a dropped connection is a retry.
      if (_attemptOtp != code || _attemptKey == null) {
        _attemptKey = newIdempotencyKey();
        _attemptOtp = code;
      }
    }
    final key = _attemptKey!;
    setState(() {
      _payState = _PayState.paying;
      _payError = null;
      _payNotice = null;
    });
    // Remember the attempt before sending, so a crash or dropped connection
    // still leads to a status check rather than a second payment.
    await app.store.addUnresolved(UnresolvedPayment(
      orderId: order.id,
      orderNo: order.orderNo,
      idempotencyKey: key,
      startedAt: DateTime.now(),
    ));
    try {
      final r = await app.api.pay(orderId: order.id, otp: code, idempotencyKey: key);
      if (!mounted) return;
      if (r.isCompleted) {
        await app.store.removeUnresolved(order.id);
        if (!mounted) return;
        await Navigator.of(context).pushReplacement(MaterialPageRoute(
          builder: (_) => ReceiptScreen(order: r.order, transaction: r.transaction, message: r.message),
        ));
      } else {
        // PENDING: the bank's answer is unknown. Do not pay again; watch the order.
        await Navigator.of(context).pushReplacement(MaterialPageRoute(
          builder: (_) => PaymentCheckScreen(orderId: order.id, initialMessage: r.message),
        ));
      }
    } on NetworkException catch (e) {
      if (mounted) {
        setState(() {
          _payState = _PayState.unknown;
          _payError = e;
        });
      }
    } on ApiException catch (e) {
      if (!mounted) return;
      await _handlePayError(e);
    } finally {
      if (mounted && _payState == _PayState.paying) setState(() => _payState = _PayState.idle);
    }
  }

  Future<void> _handlePayError(ApiException e) async {
    final app = AppScope.read(context);
    if (e.statusCode >= 500) {
      // The server failed mid-request: the outcome is unknown, not failed.
      setState(() {
        _payState = _PayState.unknown;
        _payError = e;
      });
      return;
    }
    switch (e.code) {
      case 'OTP_INVALID':
      case 'OTP_EXPIRED':
      case 'OTP_NOT_ISSUED':
        // Order is still payable. The definitive answer means nothing was paid.
        await app.store.removeUnresolved(order.id);
        _attemptKey = null;
        _attemptOtp = null;
        _otp.clear();
        setState(() {
          _payState = _PayState.idle;
          _payError = e;
          final left = e.attemptsRemaining;
          _payNotice = switch (e.code) {
            'OTP_INVALID' => left == null ? 'Wrong code.' : 'Wrong code. $left attempt${left == 1 ? '' : 's'} left before the order is locked.',
            'OTP_EXPIRED' => 'The code has expired. Tap "Send new OTP".',
            _ => 'Send an OTP to the farmer first.',
          };
        });
        return;
      case 'ORDER_ALREADY_PAID':
      case 'PAYMENT_IN_PROGRESS':
      case 'OTP_ALREADY_USED':
      case 'ORDER_NOT_PAYABLE':
        await _resolveFromServer();
        return;
    }
    await app.store.removeUnresolved(order.id);
    if (!mounted) return;
    if (e.isRuleRejection || e.orderRejected) {
      await Navigator.of(context).pushReplacement(
        MaterialPageRoute(builder: (_) => RejectionScreen(error: e, title: 'Payment rejected')),
      );
      return;
    }
    setState(() {
      _payState = _PayState.idle;
      _payError = e;
    });
  }

  /// Asks the server what actually happened to this order and goes to the
  /// matching screen. Used whenever this phone's view may be out of date.
  Future<void> _resolveFromServer() async {
    await Navigator.of(context).pushReplacement(
      MaterialPageRoute(builder: (_) => PaymentCheckScreen(orderId: order.id)),
    );
  }

  Future<void> _cancel() async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Cancel this order?'),
        content: const Text('No money has been taken. The farmer can start a new order later.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Keep')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Cancel order')),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    try {
      await AppScope.read(context).api.cancelOrder(order.id);
      if (mounted) {
        showSnack(context, 'Order ${order.orderNo} cancelled');
        Navigator.of(context).pop();
      }
    } catch (e) {
      if (mounted) showSnack(context, describeError(e), error: true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final busy = _payState == _PayState.paying;
    final unknown = _payState == _PayState.unknown;
    final sentTo = _issued?.sentTo ?? order.farmerPhoneMasked ?? 'the farmer';
    return PopScope(
      canPop: !busy && !unknown,
      child: Scaffold(
        appBar: AppBar(title: const Text('Farmer\'s OTP')),
        body: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            _orderSummary(),
            const SizedBox(height: 12),
            GestureDetector(
              // Hidden developer shortcut for the demo (no real SMS gateway).
              onLongPress: _fillDemoOtp,
              child: Card(
                key: const Key('otp-sent-card'),
                color: const Color(0xFFE3F2FD),
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Row(children: [
                    const Icon(Icons.sms, size: 36, color: Colors.blue),
                    const SizedBox(width: 12),
                    Expanded(
                      child: _sending
                          ? const Text('Sending OTP to the farmer\'s phone…', style: TextStyle(fontSize: 17))
                          : _issued == null
                              ? const Text('No OTP sent yet.', style: TextStyle(fontSize: 17))
                              : Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                                  Text('OTP sent to the farmer\'s phone $sentTo',
                                      key: const Key('otp-sent-text'),
                                      style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w600)),
                                  Text(
                                    _secondsLeft > 0
                                        ? 'Expires in ${_secondsLeft ~/ 60}:${(_secondsLeft % 60).toString().padLeft(2, '0')}'
                                        : 'Expired. Send a new OTP.',
                                    key: const Key('otp-countdown'),
                                    style: TextStyle(color: _secondsLeft > 0 ? Colors.black87 : kRed),
                                  ),
                                  const Text('Ask the farmer to read the code out to you.'),
                                ]),
                    ),
                  ]),
                ),
              ),
            ),
            if (_sendError != null) ...[const SizedBox(height: 8), ErrorPanel(error: _sendError!, onRetry: _sendOtp)],
            const SizedBox(height: 16),
            TextField(
              key: const Key('otp-field'),
              controller: _otp,
              enabled: !busy && !unknown,
              keyboardType: TextInputType.number,
              inputFormatters: [FilteringTextInputFormatter.digitsOnly, LengthLimitingTextInputFormatter(8)],
              textAlign: TextAlign.center,
              style: const TextStyle(fontSize: 34, letterSpacing: 8, fontWeight: FontWeight.bold),
              decoration: const InputDecoration(labelText: 'OTP from the farmer', counterText: ''),
              onSubmitted: (_) => _pay(),
            ),
            if (_payNotice != null) ...[
              const SizedBox(height: 8),
              Text(_payNotice!,
                  key: const Key('otp-notice'),
                  style: const TextStyle(color: kRed, fontSize: 17, fontWeight: FontWeight.w600)),
            ],
            const SizedBox(height: 16),
            if (unknown) _unknownPanel() else ...[
              FilledButton.icon(
                key: const Key('confirm-payment'),
                onPressed: busy || _issued == null ? null : () => _pay(),
                icon: busy
                    ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2))
                    : const Icon(Icons.verified_user),
                label: Text(busy ? 'Paying… do not close' : 'Confirm payment ${order.totalAmount.format()}'),
              ),
              const SizedBox(height: 12),
              Row(children: [
                Expanded(
                  child: OutlinedButton.icon(
                    key: const Key('resend-otp'),
                    onPressed: busy || _sending ? null : _sendOtp,
                    icon: const Icon(Icons.refresh),
                    label: Text(_issued == null ? 'Send OTP' : 'Send new OTP'),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: OutlinedButton.icon(
                    key: const Key('cancel-order'),
                    onPressed: busy ? null : _cancel,
                    icon: const Icon(Icons.close),
                    label: const Text('Cancel order'),
                  ),
                ),
              ]),
              if (app.demoMode) ...[
                const SizedBox(height: 12),
                TextButton.icon(
                  key: const Key('demo-otp'),
                  onPressed: busy ? null : _fillDemoOtp,
                  icon: const Icon(Icons.science),
                  label: const Text('Fetch demo OTP (demo mode only)'),
                ),
              ],
            ],
            if (_payError != null && !unknown && _payNotice == null) ...[
              const SizedBox(height: 12),
              ErrorPanel(error: _payError!),
            ],
          ],
        ),
      ),
    );
  }

  Widget _unknownPanel() {
    return Card(
      key: const Key('payment-unknown'),
      color: const Color(0xFFFFF3E0),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          const Row(children: [
            Icon(Icons.help_outline, color: kAmber, size: 32),
            SizedBox(width: 8),
            Expanded(
              child: Text('Payment result not known yet',
                  style: TextStyle(fontSize: 20, fontWeight: FontWeight.bold, color: kAmber)),
            ),
          ]),
          const SizedBox(height: 8),
          Text(describeError(_payError ?? '')),
          const SizedBox(height: 8),
          const Text(
            'Do NOT hand over goods and do NOT take payment another way. '
            'Retrying sends the same payment again; the farmer can never be charged twice.',
            style: TextStyle(fontWeight: FontWeight.w600),
          ),
          const SizedBox(height: 12),
          FilledButton.icon(
            key: const Key('retry-same-payment'),
            onPressed: () => _pay(retrySame: true),
            icon: const Icon(Icons.replay),
            label: const Text('Retry the same payment'),
          ),
          const SizedBox(height: 8),
          OutlinedButton.icon(
            key: const Key('check-status'),
            onPressed: _resolveFromServer,
            icon: const Icon(Icons.search),
            label: const Text('Check order status'),
          ),
        ]),
      ),
    );
  }

  Widget _orderSummary() {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('Order ${order.orderNo}', style: const TextStyle(fontSize: 16, color: Colors.black54)),
          Text(order.farmerName ?? widget.farmer?.name ?? '', style: const TextStyle(fontSize: 20, fontWeight: FontWeight.bold)),
          const Divider(),
          for (final it in order.items)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 2),
              child: Row(children: [
                Expanded(child: Text('${it.quantity} × ${it.productName} (${it.unit})', style: const TextStyle(fontSize: 16))),
                Text(it.lineTotal.format(), style: const TextStyle(fontSize: 16)),
              ]),
            ),
          const Divider(),
          Row(children: [
            const Expanded(child: Text('Total from subsidy card', style: TextStyle(fontSize: 18))),
            Text(order.totalAmount.format(),
                key: const Key('otp-total'), style: const TextStyle(fontSize: 22, fontWeight: FontWeight.bold)),
          ]),
        ]),
      ),
    );
  }
}
