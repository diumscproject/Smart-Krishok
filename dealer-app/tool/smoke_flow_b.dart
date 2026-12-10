// End-to-end check of Flow B against a RUNNING backend, using the app's own
// API client. Run from dealer-app/:
//
//   dart run tool/smoke_flow_b.dart http://localhost:8000
//
// It signs in as the seeded dealer Karim Krishi Bitan (Savar), sells one bag of
// Urea to the feature-phone farmer Morium Akter with her OTP, and checks the
// rejection cases. It changes demo data (one sale, one fulfilled order), so
// reset with `python -m app.seed --reset` afterwards if needed.

import 'dart:io';

import 'package:smart_krishok_dealer/api/api_client.dart';
import 'package:smart_krishok_dealer/api/money.dart';

var _failures = 0;

void check(bool ok, String what) {
  stdout.writeln('${ok ? 'PASS' : 'FAIL'}  $what');
  if (!ok) _failures++;
}

Future<ApiException?> rejected(Future<Object?> f) async {
  try {
    await f;
    return null;
  } on ApiException catch (e) {
    return e;
  }
}

Future<void> main(List<String> args) async {
  final api = ApiClient(baseUrl: args.isEmpty ? 'http://localhost:8000' : args.first);
  stdout.writeln('Backend: ${api.baseUrl}');

  final health = await api.health();
  check(health['status'] == 'ok', 'backend is healthy: $health');

  await api.login('01711000001', 'dealer123');
  final me = await api.me();
  check(me.isAuthorized && me.zone.name == 'Savar', 'signed in as ${me.shopName} (${me.zone.name})');

  // --- Flow B happy path -------------------------------------------------------
  final found = await api.lookupFarmer('01911000002');
  check(found.length == 1 && found.single.inMyZone && !found.single.hasSmartphone,
      'lookup finds feature-phone farmer ${found.single.name} in my zone');
  final farmer = found.single;

  final cat = await api.farmerCatalogue(farmer.farmerId);
  final urea = cat.firstWhere((c) => c.sku == 'FRT-UREA');
  check(urea.inStock > 0, 'catalogue lists Urea at ${urea.unitPrice.format()}, ${urea.inStock} in stock');

  final orderKey = newIdempotencyKey();
  final order = await api.createOrder(farmerId: farmer.farmerId, quantities: {urea.productId: 1}, idempotencyKey: orderKey);
  check(order.isPendingPayment && order.channel == 'DEALER_ASSISTED',
      'order ${order.orderNo} created on the farmer\'s behalf: ${order.status}, ${order.totalAmount.format()}');
  check(order.totalAmount == urea.unitPrice, 'order total equals the catalogue price exactly');

  final again = await api.createOrder(farmerId: farmer.farmerId, quantities: {urea.productId: 1}, idempotencyKey: orderKey);
  check(again.id == order.id, 'repeating POST /orders with the same key returns the same order');

  final otp = await api.requestOtp(order.id);
  check(otp.sentTo == farmer.phoneMasked, 'OTP sent to the FARMER\'s phone ${otp.sentTo}, expires in ${otp.expiresInSeconds}s');

  final wrong = await rejected(api.pay(orderId: order.id, otp: '000000', idempotencyKey: newIdempotencyKey()));
  check(wrong?.code == 'OTP_INVALID', 'wrong OTP is refused: ${wrong?.code} "${wrong?.message}", attempts left ${wrong?.attemptsRemaining}');

  final code = await api.debugOtpForOrder(order.id);
  check(code != null, 'demo shortcut reads the OTP from the debug outbox');

  final payKey = newIdempotencyKey();
  final paid = await api.pay(orderId: order.id, otp: code!, idempotencyKey: payKey);
  check(paid.isCompleted && paid.order.isPaid, 'payment ${paid.result}: ${paid.message}');
  check(paid.transaction != null && paid.transaction!.amount == order.totalAmount,
      'transaction ${paid.transaction?.txnRef} for ${paid.transaction?.amount.format()}, farmer balance now ${paid.transaction?.balanceAfter?.format()}');

  final replay = await api.pay(orderId: order.id, otp: code, idempotencyKey: payKey);
  check(replay.idempotentReplay && replay.transaction?.txnRef == paid.transaction?.txnRef,
      'retrying with the same Idempotency-Key replays the result, no second debit');

  final twice = await rejected(api.pay(orderId: order.id, otp: code, idempotencyKey: newIdempotencyKey()));
  check(twice?.code == 'ORDER_ALREADY_PAID', 'a new payment on a paid order is refused: ${twice?.code}');

  final done = await api.fulfilOrder(order.id);
  check(done.isFulfilled, 'goods handed over: ${done.status}');

  // --- Rejections ----------------------------------------------------------------
  final other = (await api.lookupFarmer('01911000006')).single;
  check(!other.inMyZone, 'farmer ${other.name} is flagged as another zone (${other.zoneName})');
  final zoneErr = await rejected(api.createOrder(farmerId: other.farmerId, quantities: {urea.productId: 1}, idempotencyKey: newIdempotencyKey()));
  check(zoneErr?.code == 'DEALER_OUT_OF_ZONE' && zoneErr?.check == 3, 'out-of-zone order rejected at check 3: "${zoneErr?.message}"');

  final stock = await api.stock();
  final mop = stock.firstWhere((s) => s.sku == 'FRT-MOP');
  if (mop.quantity != 0) await api.setStock(mop.productId, 0);
  final stockErr = await rejected(api.createOrder(farmerId: farmer.farmerId, quantities: {mop.productId: 1}, idempotencyKey: newIdempotencyKey()));
  check(stockErr?.code == 'OUT_OF_STOCK' && stockErr?.check == 6, 'out-of-stock order rejected at check 6: "${stockErr?.message}"');
  final alerts = await api.restockAlerts();
  check(alerts.isNotEmpty && alerts.first.kind == 'RESTOCK', 'restock alert raised for the dealer: "${alerts.first.message}"');

  final big = await rejected(api.createOrder(farmerId: farmer.farmerId, quantities: {urea.productId: 50}, idempotencyKey: newIdempotencyKey()));
  check(big?.code == 'SEASON_LIMIT_EXCEEDED' || big?.code == 'OUT_OF_STOCK' || big?.code == 'INSUFFICIENT_BALANCE',
      'oversized order rejected: ${big?.code} "${big?.message}"');

  // --- Shop views ----------------------------------------------------------------
  final restocked = await api.setStock(mop.productId, 5);
  check(restocked.quantity == 5, 'stock update: MoP set to ${restocked.quantity}');
  await api.setStock(mop.productId, mop.quantity);

  final txns = await api.dealerTransactions();
  var sum = Money.zero;
  for (final t in txns.where((t) => t.isSettledForDealer)) {
    sum += t.amount;
  }
  check(txns.any((t) => t.txnRef == paid.transaction!.txnRef), 'sale appears in dealer transactions (settled total ${sum.format()})');

  final orders = await api.dealerOrders();
  check(orders.any((o) => o.id == order.id && o.isFulfilled), 'sale appears in dealer orders as FULFILLED');

  api.close();
  stdout.writeln(_failures == 0 ? '\nALL CHECKS PASSED' : '\n$_failures CHECK(S) FAILED');
  exit(_failures == 0 ? 0 : 1);
}
