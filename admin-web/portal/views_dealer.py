"""Dealer screens, including Flow B: an order placed at the counter on behalf of a feature-phone
krishok, settled only with the one-time password sent to the krishok's own phone.

The four calls are the same ones the farmer app uses (POST /orders, /otp, /pay, /fulfil), so the
same rule engine decides both flows.
"""
from __future__ import annotations

import re
import uuid
from collections import OrderedDict
from datetime import date, datetime

from django.contrib import messages
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_http_methods, require_POST

from .api import ApiError, to_decimal
from .auth import dealer_required

PHONE_RE = re.compile(r"^01[3-9]\d{8}$")
ORDER_STATUSES = ["PENDING_PAYMENT", "PAYMENT_PROCESSING", "PAID", "FULFILLED", "REJECTED", "CANCELLED",
                  "PENDING_RECONCILIATION"]
PAY_KEYS = "sk_pay_keys"
LOOKUP_PHONES = "sk_lookup_phones"
LOOKUP_FARMERS = "sk_lookup_farmers"


def _safe_back(request, default: str) -> str:
    back = request.POST.get("back") or ""
    return back if back.startswith("/") and not back.startswith("//") else default


def _report(request, e: ApiError) -> None:
    messages.error(request, e.message)
    for line in e.field_errors():
        messages.error(request, line)


def _remember(request, name: str, key, value, keep: int = 30) -> None:
    """Store a small per-order/per-farmer value in the session, keeping only the newest ``keep``."""
    store = request.session.get(name) or {}
    store.pop(str(key), None)
    store[str(key)] = value
    while len(store) > keep:
        store.pop(next(iter(store)))
    request.session[name] = store


def _local_date(iso: str | None) -> date | None:
    if not iso:
        return None
    d = parse_datetime(iso)
    if d is None:
        return None
    if timezone.is_naive(d):
        d = timezone.make_aware(d, timezone.utc)
    return timezone.localtime(d).date()


def _payment_key(request, order_id: int) -> str:
    """One Idempotency-Key per order, kept in the session and reused on every retry.

    The backend records a key only when money starts to move, so a rejected attempt (e.g. a
    mistyped OTP) does not consume it; a retry after a timeout replays the original result and
    can never debit twice."""
    key = (request.session.get(PAY_KEYS) or {}).get(str(order_id))
    if not key:
        key = f"web-{uuid.uuid4()}"
        _remember(request, PAY_KEYS, order_id, key, keep=100)
    return key


def _fetch_all(api, path: str, stop_before: date | None = None, page: int = 200, max_pages: int = 20,
               date_field: str = "created_at") -> list:
    """Page through a newest-first list until items are older than ``stop_before``."""
    out = []
    for i in range(max_pages):
        rows = api.get(path, limit=page, offset=i * page)
        out.extend(rows)
        if len(rows) < page:
            break
        if stop_before and rows and (_local_date(rows[-1].get(date_field)) or stop_before) < stop_before:
            break
    return out


# ------------------------------------------------------------------------------- dashboard
@dealer_required
def dashboard(request):
    api = request.api
    me = api.get("/dealer/me")
    orders = api.get("/dealer/orders", limit=50)
    today = timezone.localdate()
    summary = _settlement(api, today)
    return render(request, "portal/dealer/dashboard.html", {
        "me": me,
        "restock": [n for n in api.get("/dealer/restock-alerts") if not n.get("is_read")],
        "awaiting_payment": [o for o in orders if o["status"] == "PENDING_PAYMENT"],
        "to_hand_over": [o for o in orders if o["status"] == "PAID"],
        "recent": orders[:10],
        "summary": summary,
        "low_stock": [s for s in api.get("/dealer/stock") if s["quantity"] <= 5],
    })


# ------------------------------------------------------------------------------- stock
@dealer_required
@require_http_methods(["GET", "POST"])
def stock(request):
    api = request.api
    if request.method == "POST":
        pid = request.POST.get("product_id", "")
        mode = request.POST.get("mode")
        raw = (request.POST.get("value") or "").strip()
        try:
            value = int(raw)
        except ValueError:
            messages.error(request, "Enter a whole number.")
            return redirect("/dealer/stock/")
        try:
            if mode == "set":
                if value < 0:
                    raise ApiError(422, "VALIDATION_ERROR", "Stock cannot be negative.")
                s = api.put(f"/dealer/stock/{int(pid)}", {"quantity": value})
            else:
                s = api.post(f"/dealer/stock/{int(pid)}/adjust", {"delta": value})
            messages.success(request, f"{s['name']}: stock is now {s['quantity']} {s['unit']}.")
        except (ApiError, ValueError) as e:
            if isinstance(e, ApiError):
                _report(request, e)
            else:
                messages.error(request, "Choose a product.")
        return redirect("/dealer/stock/")
    rows = api.get("/dealer/stock")
    have = {r["product_id"] for r in rows}
    return render(request, "portal/dealer/stock.html", {
        "stock": rows,
        "other_products": [p for p in api.get("/products") if p["id"] not in have and p.get("is_active", True)],
    })


# ------------------------------------------------------------------------------- orders
@dealer_required
def orders(request):
    status = request.GET.get("status", "")
    return render(request, "portal/dealer/orders.html", {
        "orders": request.api.get("/dealer/orders", status=status, limit=200),
        "status": status, "statuses": ORDER_STATUSES})


@dealer_required
def order_detail(request, order_id: int):
    order = request.api.get(f"/orders/{order_id}")
    lookup_phone = (request.session.get(LOOKUP_PHONES) or {}).get(str(order["farmer_id"]), "")
    return render(request, "portal/dealer/order_detail.html", {
        "order": order,
        "otp_info": (request.session.get("sk_otp_info") or {}).get(str(order_id)),
        "rejection": (request.session.pop("sk_last_rejection", None) or {}),
        "lookup_phone": lookup_phone,
    })


@dealer_required
@require_POST
def order_otp(request, order_id: int):
    try:
        info = request.api.post(f"/orders/{order_id}/otp")
        _remember(request, "sk_otp_info", order_id, info)
        messages.success(request, f"One-time password sent by SMS to the krishok's phone {info['sent_to']}. "
                                  f"It expires in {info['expires_in_seconds'] // 60} minutes.")
    except ApiError as e:
        _report(request, e)
    return redirect(f"/dealer/orders/{order_id}/")


@dealer_required
@require_POST
def order_pay(request, order_id: int):
    otp = re.sub(r"\s+", "", request.POST.get("otp", ""))
    if not otp:
        messages.error(request, "Enter the one-time password the krishok reads from his phone.")
        return redirect(f"/dealer/orders/{order_id}/")
    key = _payment_key(request, order_id)
    try:
        resp = request.api.request("POST", f"/orders/{order_id}/pay", json={"otp": otp},
                                   headers={"Idempotency-Key": key})
    except ApiError as e:
        if e.is_network:
            messages.warning(request, e.message + " The payment may or may not have gone through. "
                             "Refresh this order before trying again. A retry is safe: it cannot charge twice.")
        elif e.status == 422 and e.checks:
            request.session["sk_last_rejection"] = {"code": e.code, "message": e.message, "checks": e.checks,
                                                    "attempts_remaining": e.data.get("attempts_remaining")}
            messages.error(request, f"Payment rejected: {e.message}")
        else:
            _report(request, e)
        return redirect(f"/dealer/orders/{order_id}/")

    data = resp.data or {}
    txn = data.get("transaction") or {}
    if data.get("result") == "COMPLETED":
        replay = " (already processed earlier; no second charge)" if data.get("idempotent_replay") else ""
        messages.success(request, f"{data.get('message', 'Payment successful.')} Transaction {txn.get('txn_ref')}, "
                                  f"amount {txn.get('amount')}{replay}. The krishok gets an SMS receipt.")
    else:
        messages.warning(request, data.get("message") or "Bank result unknown. Do not take payment again; "
                         "the order will update when the bank confirms.")
    return redirect(f"/dealer/orders/{order_id}/")


@dealer_required
@require_POST
def order_fulfil(request, order_id: int):
    try:
        o = request.api.post(f"/orders/{order_id}/fulfil")
        messages.success(request, f"Order {o['order_no']} marked as handed over.")
    except ApiError as e:
        _report(request, e)
    return redirect(f"/dealer/orders/{order_id}/")


@dealer_required
@require_POST
def order_cancel(request, order_id: int):
    try:
        o = request.api.post(f"/orders/{order_id}/cancel")
        messages.info(request, f"Order {o['order_no']} cancelled. No money was taken.")
    except ApiError as e:
        _report(request, e)
    return redirect(f"/dealer/orders/{order_id}/")


# ------------------------------------------------------------------------------- Flow B
@dealer_required
def sell_lookup(request):
    q = request.GET.get("q", "").strip()
    results, error = None, None
    if q:
        if len(q) < 4:
            error = "Enter at least 4 characters of the phone, NID or card number."
        else:
            try:
                results = request.api.get("/dealer/farmers/lookup", q=q)
            except ApiError as e:
                error = e.message
        if results:
            for r in results:
                _remember(request, LOOKUP_FARMERS, r["farmer_id"],
                          {k: r.get(k) for k in ("farmer_id", "name", "phone_masked", "has_smartphone",
                                                 "zone_name", "in_my_zone", "card_number")})
        if results is not None and PHONE_RE.match(q):
            for r in results:
                _remember(request, LOOKUP_PHONES, r["farmer_id"], q)
    return render(request, "portal/dealer/sell_lookup.html", {"q": q, "results": results, "error": error})


@dealer_required
@require_http_methods(["GET", "POST"])
def sell_order(request, farmer_id: int):
    api = request.api
    try:
        catalogue = api.get(f"/dealer/farmers/{farmer_id}/catalogue")
    except ApiError as e:
        if e.is_network or e.is_auth:
            raise
        messages.error(request, e.message)
        return redirect("/dealer/sell/")
    # The lookup is by phone / NID / card number; remember what the counter search showed.
    farmer = (request.session.get(LOOKUP_FARMERS) or {}).get(str(farmer_id))
    qty, rejection = {}, None
    if request.method == "POST":
        items = []
        bad = False
        for c in catalogue:
            raw = (request.POST.get(f"qty_{c['product_id']}") or "").strip()
            if not raw:
                continue
            try:
                n = int(raw)
            except ValueError:
                bad = True
                continue
            if n < 0:
                bad = True
            elif n > 0:
                items.append({"product_id": c["product_id"], "quantity": n})
                qty[c["product_id"]] = n
        if bad:
            messages.error(request, "Quantities must be whole numbers, 0 or more.")
        elif not items:
            messages.error(request, "Choose at least one product.")
        else:
            idem = request.POST.get("idempotency_key") or f"web-order-{uuid.uuid4()}"
            try:
                resp = api.request("POST", "/orders", json={"farmer_id": farmer_id, "items": items},
                                   headers={"Idempotency-Key": idem})
                order = resp.data
                try:
                    info = api.post(f"/orders/{order['id']}/otp")
                    _remember(request, "sk_otp_info", order["id"], info)
                    messages.success(request, f"Order {order['order_no']} passed checks 1–7 "
                                              f"(total {order['total_amount']}). One-time password sent to the "
                                              f"krishok's phone {info['sent_to']}. Ask him to read it out.")
                except ApiError as e:
                    messages.warning(request, f"Order {order['order_no']} created, but the OTP was not sent: "
                                              f"{e.message}")
                return redirect(f"/dealer/orders/{order['id']}/")
            except ApiError as e:
                if e.is_network or e.is_auth:
                    raise
                if e.status == 422 and e.checks:
                    rejection = {"code": e.code, "message": e.message, "checks": e.checks,
                                 "order_id": e.data.get("order_id"), "out_of_stock": e.data.get("out_of_stock")}
                    messages.error(request, f"Order rejected: {e.message}")
                else:
                    _report(request, e)
    return render(request, "portal/dealer/sell_order.html", {
        "farmer_id": farmer_id, "catalogue": catalogue, "qty": qty, "rejection": rejection,
        "idempotency_key": f"web-order-{uuid.uuid4()}", "farmer": farmer,
    })


# ------------------------------------------------------------------------------- notifications
@dealer_required
@require_http_methods(["GET", "POST"])
def notifications(request):
    if request.method == "POST":
        try:
            request.api.post(f"/dealer/notifications/{int(request.POST.get('id', 0))}/read")
        except (ApiError, ValueError) as e:
            messages.error(request, getattr(e, "message", "Unknown notification."))
        return redirect(_safe_back(request, "/dealer/notifications/"))
    kind = request.GET.get("kind", "")
    return render(request, "portal/dealer/notifications.html", {
        "notes": request.api.get("/dealer/notifications", kind=kind, limit=200), "kind": kind,
        "kinds": ["NEW_ORDER", "PAYMENT_RECEIVED", "RESTOCK"]})


# ------------------------------------------------------------------------------- settlement
def _settlement(api, day: date) -> dict:
    """Daily settlement for one local (Dhaka) date, summed with Decimal from the API's strings."""
    txns = [t for t in _fetch_all(api, "/dealer/transactions", stop_before=day)
            if t.get("type") == "PURCHASE" and _local_date(t.get("created_at")) == day]
    buckets = OrderedDict((s, {"count": 0, "amount": to_decimal("0")}) for s in
                          ("COMPLETED", "DEBITED", "PENDING_RECONCILIATION", "INITIATED", "FAILED"))
    for t in txns:
        b = buckets.setdefault(t["status"], {"count": 0, "amount": to_decimal("0")})
        b["count"] += 1
        b["amount"] += to_decimal(t.get("amount"))
    settled = buckets["COMPLETED"]["amount"] + buckets["DEBITED"]["amount"]
    return {"date": day, "transactions": txns, "buckets": buckets,
            "settled_count": buckets["COMPLETED"]["count"] + buckets["DEBITED"]["count"],
            "settled_amount": f"{settled:.2f}",
            "credited_amount": f"{buckets['COMPLETED']['amount']:.2f}",
            "pending_amount": f"{buckets['PENDING_RECONCILIATION']['amount'] + buckets['INITIATED']['amount']:.2f}"}


@dealer_required
def settlement(request):
    raw = request.GET.get("date", "")
    try:
        day = datetime.strptime(raw, "%Y-%m-%d").date() if raw else timezone.localdate()
    except ValueError:
        messages.error(request, "Use a date like 2026-12-08.")
        day = timezone.localdate()
    api = request.api
    summary = _settlement(api, day)
    paid_ids = {t["order_id"] for t in summary["transactions"] if t["status"] in ("COMPLETED", "DEBITED")}
    day_orders = [o for o in _fetch_all(api, "/dealer/orders", stop_before=day)
                  if _local_date(o.get("created_at")) == day or o["id"] in paid_ids]
    by_product: dict = OrderedDict()
    for o in day_orders:
        if o["id"] not in paid_ids:
            continue
        for it in o["items"]:
            row = by_product.setdefault(it["product_name"], {"unit": it["unit"], "quantity": 0,
                                                             "amount": to_decimal("0")})
            row["quantity"] += it["quantity"]
            row["amount"] += to_decimal(it["line_total"])
    channels = OrderedDict()
    for o in day_orders:
        if o["id"] in paid_ids:
            channels[o["channel"]] = channels.get(o["channel"], 0) + 1
    rejected = [o for o in day_orders if o["status"] == "REJECTED" and _local_date(o.get("created_at")) == day]
    return render(request, "portal/dealer/settlement.html", {
        "summary": summary, "day": day,
        "by_product": [(k, v["unit"], v["quantity"], f"{v['amount']:.2f}") for k, v in by_product.items()],
        "channels": channels, "rejected": rejected,
        "fulfilled": sum(1 for o in day_orders if o["status"] == "FULFILLED" and o["id"] in paid_ids),
    })
