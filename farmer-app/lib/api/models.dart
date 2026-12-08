// Typed views over the backend JSON (see backend/API.md). Parsing is tolerant of missing
// optional fields so a small backend change does not crash the app on stage.
import 'money.dart';

typedef Json = Map<String, dynamic>;

int _int(Object? v, [int fallback = 0]) =>
    v is int ? v : (v is num ? v.toInt() : int.tryParse('${v ?? ''}') ?? fallback);
int? _intOrNull(Object? v) => v == null ? null : _int(v);
String _str(Object? v, [String fallback = '']) => v == null ? fallback : '$v';
String? _strOrNull(Object? v) => v?.toString();
Money _money(Object? v) => Money.tryParse(v) ?? Money.zero;
DateTime? _date(Object? v) => v == null ? null : DateTime.tryParse('$v')?.toLocal();
List<Json> _list(Object? v) => v is List ? v.whereType<Map>().map((e) => e.cast<String, dynamic>()).toList() : [];

class LoginResult {
  final String token;
  final String role;
  final int? farmerId;
  final String fullName;
  LoginResult({required this.token, required this.role, this.farmerId, required this.fullName});
  factory LoginResult.fromJson(Json j) => LoginResult(
      token: _str(j['access_token']),
      role: _str(j['role']),
      farmerId: _intOrNull(j['farmer_id']),
      fullName: _str(j['full_name']));
}

class Zone {
  final int id;
  final String code, name, district;
  final double? latitude, longitude;
  Zone({required this.id, required this.code, required this.name, required this.district, this.latitude, this.longitude});
  factory Zone.fromJson(Json j) => Zone(
      id: _int(j['id']),
      code: _str(j['code']),
      name: _str(j['name']),
      district: _str(j['district']),
      latitude: (j['latitude'] as num?)?.toDouble(),
      longitude: (j['longitude'] as num?)?.toDouble());
}

class CardInfo {
  final int id, schemeId;
  final String cardNumber, status;
  final Money balance, held;
  /// `available_balance` as sent by the backend, when present.
  final Money? availableFromServer;
  CardInfo({required this.id, required this.schemeId, required this.cardNumber, required this.status,
      required this.balance, required this.held, this.availableFromServer});
  Money get available => availableFromServer ?? balance - held;
  factory CardInfo.fromJson(Json j) => CardInfo(
      id: _int(j['id']),
      schemeId: _int(j['scheme_id']),
      cardNumber: _str(j['card_number']),
      status: _str(j['status']),
      balance: _money(j['balance']),
      held: _money(j['held_amount']),
      availableFromServer: Money.tryParse(j['available_balance']));
}

class Farmer {
  final int id;
  final String name, phone, status;
  final String? nameBn, village;
  final bool hasSmartphone;
  final Zone zone;
  final List<String> crops;
  final CardInfo? card;
  Farmer({required this.id, required this.name, required this.phone, required this.status, this.nameBn,
      this.village, required this.hasSmartphone, required this.zone, required this.crops, this.card});
  factory Farmer.fromJson(Json j) => Farmer(
      id: _int(j['id']),
      name: _str(j['name']),
      nameBn: _strOrNull(j['name_bn']),
      phone: _str(j['phone']),
      status: _str(j['status']),
      village: _strOrNull(j['village']),
      hasSmartphone: j['has_smartphone'] == true,
      zone: Zone.fromJson((j['zone'] as Map?)?.cast<String, dynamic>() ?? {'id': j['zone_id']}),
      crops: (j['crops'] as List?)?.map((e) => '$e').toList() ?? const [],
      card: j['card'] is Map ? CardInfo.fromJson((j['card'] as Map).cast<String, dynamic>()) : null);
}

class SchemeProduct {
  final int productId, maxQtyPerSeason;
  final String name, unit;
  SchemeProduct({required this.productId, required this.maxQtyPerSeason, required this.name, required this.unit});
  factory SchemeProduct.fromJson(Json j) {
    final p = (j['product'] as Map?)?.cast<String, dynamic>() ?? const {};
    return SchemeProduct(
        productId: _int(j['product_id']),
        maxQtyPerSeason: _int(j['max_qty_per_season']),
        name: _str(p['name']),
        unit: _str(p['unit']));
  }
}

class Scheme {
  final int id;
  final String code, name, season, status, startDate, endDate;
  final Money subsidyAmount;
  final List<SchemeProduct> products;
  Scheme({required this.id, required this.code, required this.name, required this.season, required this.status,
      required this.startDate, required this.endDate, required this.subsidyAmount, required this.products});
  factory Scheme.fromJson(Json j) => Scheme(
      id: _int(j['id']),
      code: _str(j['code']),
      name: _str(j['name']),
      season: _str(j['season']),
      status: _str(j['status']),
      startDate: _str(j['start_date']),
      endDate: _str(j['end_date']),
      subsidyAmount: _money(j['subsidy_amount']),
      products: _list(j['products']).map(SchemeProduct.fromJson).toList());
}

class Dealer {
  final int id;
  final String name, shopName, phone, licenseNo, authorizationStatus;
  final String? address;
  final Zone zone;
  Dealer({required this.id, required this.name, required this.shopName, required this.phone,
      required this.licenseNo, required this.authorizationStatus, this.address, required this.zone});
  factory Dealer.fromJson(Json j) => Dealer(
      id: _int(j['id']),
      name: _str(j['name']),
      shopName: _str(j['shop_name']),
      phone: _str(j['phone']),
      licenseNo: _str(j['license_no']),
      authorizationStatus: _str(j['authorization_status']),
      address: _strOrNull(j['address']),
      zone: Zone.fromJson((j['zone'] as Map?)?.cast<String, dynamic>() ?? {'id': j['zone_id']}));
}

class CatalogueItem {
  final int productId, inStock, seasonLimit, alreadyBought, remainingLimit;
  final String sku, name, category, unit;
  final String? nameBn;
  final Money unitPrice;
  CatalogueItem({required this.productId, required this.inStock, required this.seasonLimit,
      required this.alreadyBought, required this.remainingLimit, required this.sku, required this.name,
      required this.category, required this.unit, this.nameBn, required this.unitPrice});
  factory CatalogueItem.fromJson(Json j) => CatalogueItem(
      productId: _int(j['product_id']),
      inStock: _int(j['in_stock']),
      seasonLimit: _int(j['season_limit']),
      alreadyBought: _int(j['already_bought']),
      remainingLimit: _int(j['remaining_limit']),
      sku: _str(j['sku']),
      name: _str(j['name']),
      nameBn: _strOrNull(j['name_bn']),
      category: _str(j['category']),
      unit: _str(j['unit']),
      unitPrice: _money(j['unit_price']));

  /// The most the farmer may put in the cart: within stock and within his season limit.
  /// The backend enforces both again; this only keeps the UI honest.
  int get maxOrderable => inStock < remainingLimit ? inStock : remainingLimit;
}

class OrderItem {
  final int productId, quantity;
  final String productName, unit;
  final Money unitPrice, lineTotal;
  OrderItem({required this.productId, required this.quantity, required this.productName, required this.unit,
      required this.unitPrice, required this.lineTotal});
  factory OrderItem.fromJson(Json j) => OrderItem(
      productId: _int(j['product_id']),
      quantity: _int(j['quantity']),
      productName: _str(j['product_name']),
      unit: _str(j['unit']),
      unitPrice: _money(j['unit_price']),
      lineTotal: _money(j['line_total']));
}

class Transaction {
  final int id;
  final int? orderId;
  final String txnRef, type, status;
  final String? failureCode, failureReason;
  final Money amount;
  final Money? balanceAfter;
  final DateTime? createdAt, completedAt;
  Transaction({required this.id, this.orderId, required this.txnRef, required this.type, required this.status,
      this.failureCode, this.failureReason, required this.amount, this.balanceAfter, this.createdAt, this.completedAt});
  factory Transaction.fromJson(Json j) => Transaction(
      id: _int(j['id']),
      orderId: _intOrNull(j['order_id']),
      txnRef: _str(j['txn_ref']),
      type: _str(j['type']),
      status: _str(j['status']),
      failureCode: _strOrNull(j['failure_code']),
      failureReason: _strOrNull(j['failure_reason']),
      amount: _money(j['amount']),
      balanceAfter: Money.tryParse(j['balance_after']),
      createdAt: _date(j['created_at']),
      completedAt: _date(j['completed_at']));

  /// DEBITED means the farmer has paid and only the dealer credit is settling.
  bool get isPaid => status == 'COMPLETED' || status == 'DEBITED';
  bool get isPending => status == 'INITIATED' || status == 'PENDING_RECONCILIATION';
}

class Order {
  final int id;
  final int? dealerId;
  final String orderNo, channel, status;
  final String? dealerShopName, rejectionCode, rejectionReason, farmerName;
  final Money totalAmount;
  final List<OrderItem> items;
  final DateTime? createdAt, paidAt, fulfilledAt;
  final Transaction? transaction;
  Order({required this.id, this.dealerId, required this.orderNo, required this.channel, required this.status,
      this.dealerShopName, this.rejectionCode, this.rejectionReason, this.farmerName, required this.totalAmount,
      required this.items, this.createdAt, this.paidAt, this.fulfilledAt, this.transaction});
  factory Order.fromJson(Json j) => Order(
      id: _int(j['id']),
      dealerId: _intOrNull(j['dealer_id']),
      orderNo: _str(j['order_no']),
      channel: _str(j['channel']),
      status: _str(j['status']),
      dealerShopName: _strOrNull(j['dealer_shop_name']),
      farmerName: _strOrNull(j['farmer_name']),
      rejectionCode: _strOrNull(j['rejection_code']),
      rejectionReason: _strOrNull(j['rejection_reason']),
      totalAmount: _money(j['total_amount']),
      items: _list(j['items']).map(OrderItem.fromJson).toList(),
      createdAt: _date(j['created_at']),
      paidAt: _date(j['paid_at']),
      fulfilledAt: _date(j['fulfilled_at']),
      transaction: j['transaction'] is Map ? Transaction.fromJson((j['transaction'] as Map).cast<String, dynamic>()) : null);

  bool get isPaid => status == 'PAID' || status == 'FULFILLED';
  bool get isPayable => status == 'PENDING_PAYMENT';
  bool get isAwaitingBank => status == 'PAYMENT_PROCESSING' || status == 'PENDING_RECONCILIATION';
}

class OtpIssued {
  final int orderId, expiresInSeconds, maxAttempts;
  final String sentTo;
  OtpIssued({required this.orderId, required this.expiresInSeconds, required this.maxAttempts, required this.sentTo});
  factory OtpIssued.fromJson(Json j) => OtpIssued(
      orderId: _int(j['order_id']),
      expiresInSeconds: _int(j['expires_in_seconds'], 180),
      maxAttempts: _int(j['max_attempts'], 3),
      sentTo: _str(j['sent_to']));
}

/// The outcome of POST /orders/{id}/pay that the backend accepted (HTTP 200 or 202).
class PaymentResult {
  final String result; // COMPLETED | PENDING
  final String message;
  final bool idempotentReplay;
  final Order? order;
  final Transaction? transaction;
  PaymentResult({required this.result, required this.message, required this.idempotentReplay, this.order,
      this.transaction});
  factory PaymentResult.fromJson(Json j) => PaymentResult(
      result: _str(j['result']),
      message: _str(j['message']),
      idempotentReplay: j['idempotent_replay'] == true,
      order: j['order'] is Map ? Order.fromJson((j['order'] as Map).cast<String, dynamic>()) : null,
      transaction:
          j['transaction'] is Map ? Transaction.fromJson((j['transaction'] as Map).cast<String, dynamic>()) : null);
  bool get isCompleted => result == 'COMPLETED';
  bool get isPending => result == 'PENDING';
}

class AppNotification {
  final int id;
  final String kind, message, channel;
  final bool isRead;
  final int? relatedOrderId;
  final DateTime? createdAt;
  AppNotification({required this.id, required this.kind, required this.message, required this.channel,
      required this.isRead, this.relatedOrderId, this.createdAt});
  factory AppNotification.fromJson(Json j) => AppNotification(
      id: _int(j['id']),
      kind: _str(j['kind']),
      message: _str(j['message']),
      channel: _str(j['channel']),
      isRead: j['is_read'] == true,
      relatedOrderId: _intOrNull(j['related_order_id']),
      createdAt: _date(j['created_at']));
  bool get isWeather => kind.toUpperCase().contains('WEATHER');
}

class RemedyDealer {
  final int dealerId, inStock;
  final String shopName, phone;
  RemedyDealer({required this.dealerId, required this.inStock, required this.shopName, required this.phone});
  factory RemedyDealer.fromJson(Json j) => RemedyDealer(
      dealerId: _int(j['dealer_id']), inStock: _int(j['in_stock']), shopName: _str(j['shop_name']), phone: _str(j['phone']));
}

class RemedyProduct {
  final int productId, remainingLimit;
  final String sku, name, unit;
  final Money unitPrice;
  final List<RemedyDealer> dealers;
  RemedyProduct({required this.productId, required this.remainingLimit, required this.sku, required this.name,
      required this.unit, required this.unitPrice, required this.dealers});
  factory RemedyProduct.fromJson(Json j) => RemedyProduct(
      productId: _int(j['product_id']),
      remainingLimit: _int(j['remaining_limit']),
      sku: _str(j['sku']),
      name: _str(j['name']),
      unit: _str(j['unit']),
      unitPrice: _money(j['unit_price']),
      dealers: _list(j['dealers']).map(RemedyDealer.fromJson).toList());
}

class Diagnosis {
  final String diseaseCode, displayName, crop, remedy;
  final String? remedyBn, note, message, backendError;
  final bool isHealthy, lowConfidence;
  final double confidence; // a probability, not money: double is right here
  final List<RemedyProduct> products;
  Diagnosis({required this.diseaseCode, required this.displayName, required this.crop, required this.remedy,
      this.remedyBn, this.note, this.message, this.backendError, required this.isHealthy,
      this.lowConfidence = false, required this.confidence, required this.products});

  /// Parses either the AI service response of `POST /disease/predict` (which carries the
  /// backend DiagnosisOut under `backend`) or a bare backend DiagnosisOut.
  factory Diagnosis.fromJson(Json raw) {
    final backend = raw['backend'] is Map ? (raw['backend'] as Map).cast<String, dynamic>() : null;
    final b = backend ?? (raw['remedy'] is String ? raw : const <String, dynamic>{});
    final code = _str(raw['disease_code'] ?? b['disease_code'] ?? raw['label']);
    final aiRemedy = raw['remedy'] is Map ? (raw['remedy'] as Map).cast<String, dynamic>() : const <String, dynamic>{};
    final conf = (raw['confidence'] ?? b['confidence']) as num?;
    final display = b['display_name'] ?? raw['display_name'] ?? raw['disease'];
    return Diagnosis(
        diseaseCode: code,
        displayName: _str(display, code.replaceAll('___', ' - ').replaceAll('_', ' ')),
        crop: _str(raw['crop'] ?? b['crop']),
        remedy: _str(b['remedy'] ?? aiRemedy['advice_en']),
        remedyBn: _strOrNull(b['remedy_bn'] ?? aiRemedy['advice_bn']),
        note: _strOrNull(b['note']),
        message: _strOrNull(raw['message']),
        backendError: _strOrNull(raw['backend_error']),
        isHealthy: raw['is_healthy'] == true || b['is_healthy'] == true,
        lowConfidence: raw['low_confidence'] == true,
        confidence: conf?.toDouble() ?? 0,
        products: _list(b['recommended_products']).map(RemedyProduct.fromJson).toList());
  }
}

class WeatherAlert {
  final String type, severity, date, messageEn;
  final String? messageBn, adviceEn;
  WeatherAlert({required this.type, required this.severity, required this.date, required this.messageEn,
      this.messageBn, this.adviceEn});
  factory WeatherAlert.fromJson(Json j) => WeatherAlert(
      type: _str(j['type']),
      severity: _str(j['severity']),
      date: _str(j['date']),
      messageEn: _str(j['message_en'] ?? j['message']),
      messageBn: _strOrNull(j['message_bn']),
      adviceEn: _strOrNull(j['advice_en']));
}

class WeatherReport {
  final String status; // ok | stale | unavailable
  final List<WeatherAlert> alerts;
  WeatherReport({required this.status, required this.alerts});
  factory WeatherReport.fromJson(Json j) =>
      WeatherReport(status: _str(j['status'], 'ok'), alerts: _list(j['alerts']).map(WeatherAlert.fromJson).toList());
}
