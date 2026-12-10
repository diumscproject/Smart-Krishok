import 'package:uuid/uuid.dart';

import '../api/api_client.dart';
import '../api/models.dart';

/// Where payment idempotency keys are kept. Persisted (SharedPreferences) in the app so that
/// if the phone drops off the network or the app is killed mid-payment, the retry still uses
/// the same key and can never debit twice.
abstract class PaymentKeyStore {
  String? keyFor(int orderId);
  Future<void> save(int orderId, String key);
  Future<void> remove(int orderId);

  /// Orders whose payment was sent but whose final result is not yet known on this phone.
  List<int> unresolvedOrders();
}

class MemoryPaymentKeyStore implements PaymentKeyStore {
  final Map<int, String> _keys = {};
  @override
  String? keyFor(int orderId) => _keys[orderId];
  @override
  Future<void> save(int orderId, String key) async => _keys[orderId] = key;
  @override
  Future<void> remove(int orderId) async => _keys.remove(orderId);
  @override
  List<int> unresolvedOrders() => _keys.keys.toList();
}

enum PayStatus {
  /// Money moved. Show the receipt.
  paid,

  /// Bank result unknown; the backend reconciles. Never pay again.
  pending,

  /// Wrong / expired OTP. The order is still payable: re-enter or request a new code.
  retryOtp,

  /// The rule engine or the bank rejected the payment. The order is closed.
  rejected,

  /// The phone could not reach the server. The payment may or may not have arrived;
  /// checking again is safe.
  unknown,
}

class PaymentOutcome {
  final PayStatus status;
  final String message;
  final Order? order;
  final Transaction? transaction;
  final ApiException? error;
  PaymentOutcome(this.status, this.message, {this.order, this.transaction, this.error});

  int? get attemptsRemaining => error?.attemptsRemaining;
}

/// Drives `POST /orders/{id}/pay` safely on a weak connection.
///
/// One idempotency key per order, created before the first attempt and reused for every
/// retry. The backend stores the key only with a transaction that passed all eight checks,
/// so re-using it after a wrong OTP is correct, and re-using it after a lost response
/// returns the original result instead of debiting again.
class PaymentController {
  PaymentController(this.api, this.keys, {String Function()? newKey}) : _newKey = newKey ?? (() => const Uuid().v4());

  final ApiClient api;
  final PaymentKeyStore keys;
  final String Function() _newKey;

  static const _retryableOtpCodes = {'OTP_INVALID', 'OTP_EXPIRED', 'OTP_NOT_ISSUED', 'OTP_ALREADY_USED'};

  /// The key that will be (or was) used for this order's payment.
  Future<String> keyFor(int orderId) async {
    final existing = keys.keyFor(orderId);
    if (existing != null) return existing;
    final k = _newKey();
    await keys.save(orderId, k);
    return k;
  }

  Future<PaymentOutcome> pay(int orderId, String otp) async {
    final key = await keyFor(orderId);
    try {
      final res = await api.pay(orderId, otp, idempotencyKey: key);
      if (res.isCompleted) {
        await keys.remove(orderId);
        return PaymentOutcome(PayStatus.paid, res.message, order: res.order, transaction: res.transaction);
      }
      // PENDING: keep the key so a later check can reuse it.
      return PaymentOutcome(PayStatus.pending, res.message, order: res.order, transaction: res.transaction);
    } on ApiException catch (e) {
      if (e.isNetwork) {
        return PaymentOutcome(PayStatus.unknown,
            'We could not reach the server, so we do not know yet whether this payment went through. '
            'Tap "Check again". It is safe: you can never be charged twice.',
            error: e);
      }
      if (e.code == 'ORDER_ALREADY_PAID' || e.code == 'PAYMENT_IN_PROGRESS') {
        return _fromOrderStatus(orderId, fallback: e);
      }
      if (_retryableOtpCodes.contains(e.code) && e.orderStatus != 'REJECTED') {
        return PaymentOutcome(PayStatus.retryOtp, e.message, error: e);
      }
      await keys.remove(orderId);
      return PaymentOutcome(PayStatus.rejected, e.message, error: e);
    }
  }

  /// Resolves an uncertain payment by reading the order from the server (no money moves).
  Future<PaymentOutcome> checkStatus(int orderId) async {
    try {
      return await _fromOrderStatus(orderId);
    } on ApiException catch (e) {
      return PaymentOutcome(PayStatus.unknown, e.message, error: e);
    }
  }

  Future<PaymentOutcome> _fromOrderStatus(int orderId, {ApiException? fallback}) async {
    final order = await api.getOrder(orderId);
    final txn = order.transaction;
    if (order.isPaid || (txn != null && txn.isPaid)) {
      await keys.remove(orderId);
      return PaymentOutcome(PayStatus.paid, 'Payment successful. The dealer may hand over the goods.',
          order: order, transaction: txn);
    }
    if (order.isAwaitingBank || (txn != null && txn.isPending)) {
      return PaymentOutcome(PayStatus.pending,
          'Bank confirmation pending. Do NOT pay again. You will get an SMS when it is settled.',
          order: order, transaction: txn);
    }
    if (order.isPayable) {
      // The earlier request never arrived. Nothing was charged; the farmer can pay now.
      return PaymentOutcome(PayStatus.retryOtp,
          fallback?.message ?? 'No payment was made for this order yet. Enter the code to pay.',
          order: order, error: fallback);
    }
    await keys.remove(orderId);
    return PaymentOutcome(PayStatus.rejected,
        order.rejectionReason ?? fallback?.message ?? 'This order is ${order.status.toLowerCase()}.',
        order: order, transaction: txn, error: fallback);
  }
}
