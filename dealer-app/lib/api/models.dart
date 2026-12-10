// Typed views of the backend's JSON (see backend/API.md and backend/openapi.json).
// Money fields stay exact: they are parsed into [Money], never into double.

import 'money.dart';

int _int(Object? v) => v is int ? v : int.parse(v.toString());
int? _intOrNull(Object? v) => v == null ? null : _int(v);
String _str(Object? v) => v == null ? '' : v.toString();
String? _strOrNull(Object? v) => v?.toString();
Money _money(Object? v) => Money.parse(_str(v));
DateTime? _date(Object? v) => v == null ? null : DateTime.tryParse(v.toString());
List<Map<String, dynamic>> _list(Object? v) =>
    v is List ? v.whereType<Map>().map((e) => e.cast<String, dynamic>()).toList() : const [];

class LoginResult {
  LoginResult({
    required this.accessToken,
    required this.role,
    required this.userId,
    required this.dealerId,
    required this.fullName,
  });

  factory LoginResult.fromJson(Map<String, dynamic> j) => LoginResult(
        accessToken: _str(j['access_token']),
        role: _str(j['role']),
        userId: _int(j['user_id']),
        dealerId: _intOrNull(j['dealer_id']),
        fullName: _str(j['full_name']),
      );

  final String accessToken;
  final String role;
  final int userId;
  final int? dealerId;
  final String fullName;
}

class Zone {
  Zone({required this.id, required this.code, required this.name, required this.district});

  factory Zone.fromJson(Map<String, dynamic> j) => Zone(
        id: _int(j['id']),
        code: _str(j['code']),
        name: _str(j['name']),
        district: _str(j['district']),
      );

  final int id;
  final String code;
  final String name;
  final String district;
}

class Dealer {
  Dealer({
    required this.id,
    required this.name,
    required this.shopName,
    required this.phone,
    required this.licenseNo,
    required this.zone,
    required this.authorizationStatus,
    this.address,
  });

  factory Dealer.fromJson(Map<String, dynamic> j) => Dealer(
        id: _int(j['id']),
        name: _str(j['name']),
        shopName: _str(j['shop_name']),
        phone: _str(j['phone']),
        licenseNo: _str(j['license_no']),
        zone: Zone.fromJson((j['zone'] as Map).cast<String, dynamic>()),
        authorizationStatus: _str(j['authorization_status']),
        address: _strOrNull(j['address']),
      );

  final int id;
  final String name;
  final String shopName;
  final String phone;
  final String licenseNo;
  final Zone zone;
  final String authorizationStatus;
  final String? address;

  bool get isAuthorized => authorizationStatus == 'AUTHORIZED';
}

/// One row of `GET /dealer/farmers/lookup`.
class FarmerMatch {
  FarmerMatch({
    required this.farmerId,
    required this.name,
    required this.phoneMasked,
    required this.hasSmartphone,
    required this.zoneName,
    required this.inMyZone,
    required this.status,
    this.nameBn,
    this.cardNumber,
  });

  factory FarmerMatch.fromJson(Map<String, dynamic> j) => FarmerMatch(
        farmerId: _int(j['farmer_id']),
        name: _str(j['name']),
        nameBn: _strOrNull(j['name_bn']),
        phoneMasked: _str(j['phone_masked']),
        hasSmartphone: j['has_smartphone'] == true,
        zoneName: _str(j['zone_name']),
        inMyZone: j['in_my_zone'] == true,
        status: _str(j['status']),
        cardNumber: _strOrNull(j['card_number']),
      );

  final int farmerId;
  final String name;
  final String? nameBn;
  final String phoneMasked;
  final bool hasSmartphone;
  final String zoneName;
  final bool inMyZone;
  final String status;
  final String? cardNumber;

  bool get isActive => status == 'ACTIVE';
}

/// What a farmer may buy here: `GET /dealer/farmers/{id}/catalogue`.
class CatalogueItem {
  CatalogueItem({
    required this.productId,
    required this.sku,
    required this.name,
    required this.category,
    required this.unit,
    required this.unitPrice,
    required this.inStock,
    required this.seasonLimit,
    required this.alreadyBought,
    required this.remainingLimit,
    this.nameBn,
  });

  factory CatalogueItem.fromJson(Map<String, dynamic> j) => CatalogueItem(
        productId: _int(j['product_id']),
        sku: _str(j['sku']),
        name: _str(j['name']),
        nameBn: _strOrNull(j['name_bn']),
        category: _str(j['category']),
        unit: _str(j['unit']),
        unitPrice: _money(j['unit_price']),
        inStock: _int(j['in_stock']),
        seasonLimit: _int(j['season_limit']),
        alreadyBought: _int(j['already_bought']),
        remainingLimit: _int(j['remaining_limit']),
      );

  /// Used when the farmer's catalogue is unavailable (another zone): the order
  /// can still be attempted from the dealer's own stock so the backend rule
  /// engine records the rejection. Limits are unknown, so they are not shown.
  factory CatalogueItem.fromStock(StockItem s) => CatalogueItem(
        productId: s.productId,
        sku: s.sku,
        name: s.name,
        category: s.category,
        unit: s.unit,
        unitPrice: s.unitPrice,
        inStock: s.quantity,
        seasonLimit: -1,
        alreadyBought: 0,
        remainingLimit: -1,
      );

  final int productId;
  final String sku;
  final String name;
  final String? nameBn;
  final String category;
  final String unit;
  final Money unitPrice;
  final int inStock;

  /// -1 when unknown.
  final int seasonLimit;
  final int alreadyBought;

  /// -1 when unknown.
  final int remainingLimit;

  bool get limitKnown => remainingLimit >= 0;
}

class StockItem {
  StockItem({
    required this.productId,
    required this.sku,
    required this.name,
    required this.category,
    required this.unit,
    required this.unitPrice,
    required this.quantity,
    this.updatedAt,
  });

  factory StockItem.fromJson(Map<String, dynamic> j) => StockItem(
        productId: _int(j['product_id']),
        sku: _str(j['sku']),
        name: _str(j['name']),
        category: _str(j['category']),
        unit: _str(j['unit']),
        unitPrice: _money(j['unit_price']),
        quantity: _int(j['quantity']),
        updatedAt: _date(j['updated_at']),
      );

  final int productId;
  final String sku;
  final String name;
  final String category;
  final String unit;
  final Money unitPrice;
  final int quantity;
  final DateTime? updatedAt;
}

class OrderItem {
  OrderItem({
    required this.productId,
    required this.productName,
    required this.unit,
    required this.quantity,
    required this.unitPrice,
    required this.lineTotal,
  });

  factory OrderItem.fromJson(Map<String, dynamic> j) => OrderItem(
        productId: _int(j['product_id']),
        productName: _str(j['product_name']),
        unit: _str(j['unit']),
        quantity: _int(j['quantity']),
        unitPrice: _money(j['unit_price']),
        lineTotal: _money(j['line_total']),
      );

  final int productId;
  final String productName;
  final String unit;
  final int quantity;
  final Money unitPrice;
  final Money lineTotal;
}

class Txn {
  Txn({
    required this.id,
    required this.txnRef,
    required this.type,
    required this.farmerId,
    required this.amount,
    required this.status,
    required this.createdAt,
    this.orderId,
    this.dealerId,
    this.failureCode,
    this.failureReason,
    this.balanceAfter,
    this.completedAt,
  });

  factory Txn.fromJson(Map<String, dynamic> j) => Txn(
        id: _int(j['id']),
        txnRef: _str(j['txn_ref']),
        type: _str(j['type']),
        orderId: _intOrNull(j['order_id']),
        farmerId: _int(j['farmer_id']),
        dealerId: _intOrNull(j['dealer_id']),
        amount: _money(j['amount']),
        status: _str(j['status']),
        failureCode: _strOrNull(j['failure_code']),
        failureReason: _strOrNull(j['failure_reason']),
        balanceAfter: Money.tryParse(j['balance_after']),
        createdAt: _date(j['created_at']) ?? DateTime.fromMillisecondsSinceEpoch(0, isUtc: true),
        completedAt: _date(j['completed_at']),
      );

  final int id;
  final String txnRef;
  final String type;
  final int? orderId;
  final int farmerId;
  final int? dealerId;
  final Money amount;
  final String status;
  final String? failureCode;
  final String? failureReason;
  final Money? balanceAfter;
  final DateTime createdAt;
  final DateTime? completedAt;

  /// The farmer's money has moved to (or is moving to) the dealer.
  /// `DEBITED` means the dealer credit is still settling; the API says to treat it as paid.
  bool get isSettledForDealer => status == 'COMPLETED' || status == 'DEBITED';
}

class Order {
  Order({
    required this.id,
    required this.orderNo,
    required this.channel,
    required this.status,
    required this.totalAmount,
    required this.items,
    required this.createdAt,
    this.farmerId,
    this.farmerName,
    this.farmerPhoneMasked,
    this.dealerId,
    this.dealerShopName,
    this.rejectionCode,
    this.rejectionReason,
    this.paidAt,
    this.fulfilledAt,
    this.transaction,
  });

  factory Order.fromJson(Map<String, dynamic> j) => Order(
        id: _int(j['id']),
        orderNo: _str(j['order_no']),
        farmerId: _intOrNull(j['farmer_id']),
        farmerName: _strOrNull(j['farmer_name']),
        farmerPhoneMasked: _strOrNull(j['farmer_phone_masked']),
        dealerId: _intOrNull(j['dealer_id']),
        dealerShopName: _strOrNull(j['dealer_shop_name']),
        channel: _str(j['channel']),
        status: _str(j['status']),
        totalAmount: _money(j['total_amount']),
        rejectionCode: _strOrNull(j['rejection_code']),
        rejectionReason: _strOrNull(j['rejection_reason']),
        items: _list(j['items']).map(OrderItem.fromJson).toList(),
        createdAt: _date(j['created_at']) ?? DateTime.fromMillisecondsSinceEpoch(0, isUtc: true),
        paidAt: _date(j['paid_at']),
        fulfilledAt: _date(j['fulfilled_at']),
        transaction: j['transaction'] is Map
            ? Txn.fromJson((j['transaction'] as Map).cast<String, dynamic>())
            : null,
      );

  final int id;
  final String orderNo;
  final int? farmerId;
  final String? farmerName;
  final String? farmerPhoneMasked;
  final int? dealerId;
  final String? dealerShopName;
  final String channel;
  final String status;
  final Money totalAmount;
  final String? rejectionCode;
  final String? rejectionReason;
  final List<OrderItem> items;
  final DateTime createdAt;
  final DateTime? paidAt;
  final DateTime? fulfilledAt;
  final Txn? transaction;

  bool get isPendingPayment => status == 'PENDING_PAYMENT';
  bool get isPaid => status == 'PAID';
  bool get isFulfilled => status == 'FULFILLED';
  bool get isRejected => status == 'REJECTED';

  /// The bank result is not known yet. Never pay again while in this state.
  bool get isPaymentUnresolved =>
      status == 'PAYMENT_PROCESSING' || status == 'PENDING_RECONCILIATION';

  bool get isFarmerApp => channel == 'FARMER_APP';
}

class OtpIssued {
  OtpIssued({
    required this.orderId,
    required this.sentTo,
    required this.expiresInSeconds,
    required this.maxAttempts,
    this.expiresAt,
  });

  factory OtpIssued.fromJson(Map<String, dynamic> j) => OtpIssued(
        orderId: _int(j['order_id']),
        sentTo: _str(j['sent_to']),
        expiresAt: _date(j['expires_at']),
        expiresInSeconds: _int(j['expires_in_seconds']),
        maxAttempts: _int(j['max_attempts']),
      );

  final int orderId;
  final String sentTo;
  final DateTime? expiresAt;
  final int expiresInSeconds;
  final int maxAttempts;
}

class PaymentResult {
  PaymentResult({
    required this.result,
    required this.message,
    required this.order,
    required this.idempotentReplay,
    this.transaction,
  });

  factory PaymentResult.fromJson(Map<String, dynamic> j, {bool replayHeader = false}) => PaymentResult(
        result: _str(j['result']),
        message: _str(j['message']),
        order: Order.fromJson((j['order'] as Map).cast<String, dynamic>()),
        transaction: j['transaction'] is Map
            ? Txn.fromJson((j['transaction'] as Map).cast<String, dynamic>())
            : null,
        idempotentReplay: j['idempotent_replay'] == true || replayHeader,
      );

  /// `COMPLETED` or `PENDING` (bank result unknown).
  final String result;
  final String message;
  final Order order;
  final Txn? transaction;
  final bool idempotentReplay;

  bool get isCompleted => result == 'COMPLETED';
  bool get isPending => result == 'PENDING';
}

class AppNotification {
  AppNotification({
    required this.id,
    required this.kind,
    required this.message,
    required this.isRead,
    required this.createdAt,
    this.phone,
    this.relatedOrderId,
  });

  factory AppNotification.fromJson(Map<String, dynamic> j) => AppNotification(
        id: _int(j['id']),
        kind: _str(j['kind']),
        message: _str(j['message']),
        isRead: j['is_read'] == true,
        phone: _strOrNull(j['phone']),
        relatedOrderId: _intOrNull(j['related_order_id']),
        createdAt: _date(j['created_at']) ?? DateTime.fromMillisecondsSinceEpoch(0, isUtc: true),
      );

  final int id;
  final String kind;
  final String message;
  final bool isRead;
  final String? phone;
  final int? relatedOrderId;
  final DateTime createdAt;
}

/// One entry of the rule-engine trace attached to a rejection.
class RuleCheck {
  RuleCheck({required this.check, required this.name, required this.result, this.code, this.message});

  factory RuleCheck.fromJson(Map<String, dynamic> j) => RuleCheck(
        check: _intOrNull(j['check']) ?? 0,
        name: _str(j['check_name'] ?? j['name']),
        result: _str(j['result']),
        code: _strOrNull(j['code']),
        message: _strOrNull(j['message'] ?? j['detail']),
      );

  final int check;
  final String name;

  /// PASS, FAIL or SKIPPED.
  final String result;
  final String? code;
  final String? message;
}
