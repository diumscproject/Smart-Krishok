import 'dart:async';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../api/api_client.dart';
import '../api/models.dart';
import '../state/app_state.dart';
import '../state/payment_controller.dart';
import '../ui/common.dart';
import 'payment_result_screen.dart';

/// Sends the one-time code to the farmer's own phone and pays the order with it.
/// Nothing moves without this code.
class OtpScreen extends StatefulWidget {
  const OtpScreen({super.key, required this.order});
  final Order order;

  @override
  State<OtpScreen> createState() => _OtpScreenState();
}

class _OtpScreenState extends State<OtpScreen> {
  final _code = TextEditingController();
  OtpIssued? _issued;
  bool _sending = false;
  bool _paying = false;
  ApiException? _sendError;
  String? _otpProblem;
  int _secondsLeft = 0;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _sendCode());
  }

  @override
  void dispose() {
    _timer?.cancel();
    _code.dispose();
    super.dispose();
  }

  Future<void> _sendCode() async {
    setState(() {
      _sending = true;
      _sendError = null;
    });
    try {
      final issued = await AppScope.read(context).api.requestOtp(widget.order.id);
      if (!mounted) return;
      _timer?.cancel();
      setState(() {
        _issued = issued;
        _secondsLeft = issued.expiresInSeconds;
        _otpProblem = null;
        _code.clear();
      });
      _timer = Timer.periodic(const Duration(seconds: 1), (t) {
        if (!mounted) return;
        setState(() => _secondsLeft = _secondsLeft > 0 ? _secondsLeft - 1 : 0);
        if (_secondsLeft == 0) t.cancel();
      });
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() => _sendError = e);
      if (e.code == 'ORDER_NOT_PAYABLE') {
        // Already paid or closed elsewhere: show the true state rather than a dead end.
        _showResult(await AppScope.read(context).payments.checkStatus(widget.order.id));
      }
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  Future<void> _fillFromServer() async {
    final app = AppScope.read(context);
    final phone = app.farmer?.phone;
    if (phone == null) return;
    try {
      final otp = await app.api.debugLatestOtp(phone);
      _code.text = otp;
      setState(() {});
    } on ApiException catch (e) {
      if (mounted) showSnack(context, e.message);
    }
  }

  Future<void> _pay() async {
    final code = _code.text.trim();
    if (code.length < 4) {
      setState(() => _otpProblem = 'Enter the code from the SMS.');
      return;
    }
    setState(() {
      _paying = true;
      _otpProblem = null;
    });
    final outcome = await AppScope.read(context).payments.pay(widget.order.id, code);
    if (!mounted) return;
    setState(() => _paying = false);
    if (outcome.status == PayStatus.retryOtp) {
      final left = outcome.attemptsRemaining;
      setState(() {
        _otpProblem = left == null ? outcome.message : '${outcome.message} ($left tries left)';
        _code.clear();
      });
      return;
    }
    _showResult(outcome);
  }

  void _showResult(PaymentOutcome outcome) {
    Navigator.of(context).pushReplacement(MaterialPageRoute(
        builder: (_) => PaymentResultScreen(orderId: widget.order.id, initial: outcome, order: widget.order)));
  }

  Future<void> _cancel() async {
    try {
      await AppScope.read(context).api.cancelOrder(widget.order.id);
      if (mounted) {
        showSnack(context, 'Order cancelled. Nothing was paid.');
        Navigator.of(context).pop();
      }
    } on ApiException catch (e) {
      if (mounted) showSnack(context, e.message);
    }
  }

  String get _countdown => '${_secondsLeft ~/ 60}:${(_secondsLeft % 60).toString().padLeft(2, '0')}';

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final o = widget.order;
    return PopScope(
      canPop: !_paying, // never leave the screen with a payment in flight
      child: Scaffold(
        appBar: AppBar(title: const Text('Confirm with code')),
        body: ListView(padding: const EdgeInsets.all(16), children: [
          Card(
            child: ListTile(
              title: Text('Order ${o.orderNo}', style: const TextStyle(fontSize: 18)),
              subtitle: Text(o.dealerShopName ?? ''),
              trailing: Text(o.totalAmount.format(), key: const Key('otpTotal'),
                  style: const TextStyle(fontSize: 22, fontWeight: FontWeight.bold)),
            ),
          ),
          const SizedBox(height: 12),
          if (_sending)
            const Row(children: [
              SizedBox(width: 22, height: 22, child: CircularProgressIndicator()),
              SizedBox(width: 12),
              Expanded(child: Text('Sending code to your phone…', style: TextStyle(fontSize: 18))),
            ])
          else if (_sendError != null)
            ErrorPanel(error: _sendError!, onRetry: _sendCode)
          else if (_issued != null)
            Text(
              _secondsLeft > 0
                  ? 'A 6-digit code was sent by SMS to ${_issued!.sentTo}. It expires in $_countdown.'
                  : 'The code has expired. Tap "Send a new code".',
              key: const Key('otpSentText'),
              style: TextStyle(fontSize: 18, color: _secondsLeft > 0 ? Colors.black87 : rejectRed),
            ),
          const SizedBox(height: 16),
          TextField(
            key: const Key('otpField'),
            controller: _code,
            enabled: !_paying,
            keyboardType: TextInputType.number,
            inputFormatters: [FilteringTextInputFormatter.digitsOnly, LengthLimitingTextInputFormatter(6)],
            textAlign: TextAlign.center,
            style: const TextStyle(fontSize: 36, letterSpacing: 12, fontWeight: FontWeight.bold),
            decoration: const InputDecoration(hintText: '••••••', counterText: ''),
            onSubmitted: (_) => _pay(),
          ),
          if (_otpProblem != null)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(_otpProblem!, key: const Key('otpProblem'),
                  style: const TextStyle(color: rejectRed, fontSize: 18, fontWeight: FontWeight.w600)),
            ),
          const SizedBox(height: 16),
          ElevatedButton(
            key: const Key('payButton'),
            onPressed: _paying || _sending ? null : _pay,
            child: _paying
                ? const Row(mainAxisAlignment: MainAxisAlignment.center, children: [
                    SizedBox(width: 22, height: 22, child: CircularProgressIndicator(color: Colors.white)),
                    SizedBox(width: 12),
                    Flexible(child: Text('Paying… please wait', overflow: TextOverflow.ellipsis)),
                  ])
                : Text('Pay ${o.totalAmount.format()}'),
          ),
          const SizedBox(height: 12),
          OutlinedButton(
            key: const Key('resendCode'),
            onPressed: _paying || _sending ? null : _sendCode,
            child: const Text('Send a new code'),
          ),
          if (app.demoMode) ...[
            const SizedBox(height: 12),
            TextButton.icon(
              key: const Key('fillOtp'),
              onPressed: _paying ? null : _fillFromServer,
              icon: const Icon(Icons.developer_mode),
              label: const Text('Demo: fill code from server SMS log'),
            ),
          ],
          const SizedBox(height: 12),
          TextButton(
            onPressed: _paying ? null : _cancel,
            child: const Text('Cancel order', style: TextStyle(color: rejectRed, fontSize: 16)),
          ),
        ]),
      ),
    );
  }
}
