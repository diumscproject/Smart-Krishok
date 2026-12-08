"""Administrator screens. Every write is a backend API call; nothing is stored here."""
from __future__ import annotations

from django.contrib import messages
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from .api import ApiError
from .auth import admin_required

DEALER_STATUSES = ["PENDING", "AUTHORIZED", "SUSPENDED", "REVOKED"]
FARMER_STATUSES = ["ACTIVE", "SUSPENDED"]
PRODUCT_CATEGORIES = ["FERTILISER", "SEED", "PESTICIDE"]
SCHEME_STATUSES = ["DRAFT", "ACTIVE", "CLOSED"]
ORDER_STATUSES = ["PENDING_PAYMENT", "PAYMENT_PROCESSING", "PAID", "FULFILLED", "REJECTED", "CANCELLED",
                  "PENDING_RECONCILIATION"]
TXN_STATUSES = ["INITIATED", "DEBITED", "COMPLETED", "FAILED", "PENDING_RECONCILIATION"]
TXN_TYPES = ["DISBURSEMENT", "PURCHASE"]


def _safe_back(request, default: str) -> str:
    back = request.POST.get("back") or ""
    return back if back.startswith("/") and not back.startswith("//") else default


def _report(request, e: ApiError) -> None:
    """Put an API failure on screen: the backend's own message plus any field errors."""
    messages.error(request, e.message)
    for line in e.field_errors():
        messages.error(request, line)


def _opt_int(value):
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _opt_float(value):
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _crops(value: str) -> list[str]:
    return [c.strip().lower() for c in (value or "").split(",") if c.strip()]


def _filters(request, *names) -> dict:
    return {n: request.GET.get(n, "").strip() for n in names}


# ------------------------------------------------------------------------------- dashboard
@admin_required
def dashboard(request):
    api = request.api
    stats = api.get("/admin/stats")
    rejections = api.get("/admin/rejections", limit=8)
    try:
        chain = api.get("/admin/audit/verify")
    except ApiError as e:
        chain = {"valid": None, "error": e.message}
    return render(request, "portal/admin/dashboard.html", {
        "stats": stats, "rejections": rejections, "chain": chain,
        "rejections_by_reason": sorted((stats.get("rejections_by_reason") or {}).items(),
                                       key=lambda kv: -kv[1]),
    })


@admin_required
@require_POST
def reconcile(request):
    try:
        res = request.api.post("/admin/reconcile", params={"min_age_seconds": 0})
        messages.success(request, "Reconciliation run: checked {checked}, completed {completed}, failed {failed}, "
                                  "still pending {still_pending}, dealer credits settled {dealer_credits_settled}."
                         .format(**{k: res.get(k, 0) for k in ("checked", "completed", "failed", "still_pending",
                                                               "dealer_credits_settled")}))
    except ApiError as e:
        _report(request, e)
    return redirect("/admin/transactions/")


# ------------------------------------------------------------------------------- zones
@admin_required
@require_http_methods(["GET", "POST"])
def zones(request):
    form = {}
    if request.method == "POST":
        form = {k: request.POST.get(k, "").strip() for k in
                ("code", "name", "district", "division", "latitude", "longitude")}
        body = {"code": form["code"].upper(), "name": form["name"], "district": form["district"],
                "division": form["division"], "latitude": _opt_float(form["latitude"]),
                "longitude": _opt_float(form["longitude"])}
        try:
            z = request.api.post("/admin/zones", body)
            messages.success(request, f"Zone {z['name']} ({z['code']}) created.")
            return redirect("/admin/zones/")
        except ApiError as e:
            _report(request, e)
    return render(request, "portal/admin/zones.html", {"zones": request.api.get("/zones"), "form": form})


# ------------------------------------------------------------------------------- dealers
@admin_required
def dealers(request):
    f = _filters(request, "zone_id", "authorization_status")
    return render(request, "portal/admin/dealers.html", {
        "dealers": request.api.get("/admin/dealers", **f),
        "zones": request.api.get("/zones"), "f": f, "statuses": DEALER_STATUSES,
    })


@admin_required
@require_http_methods(["GET", "POST"])
def dealer_new(request):
    form = {"authorization_status": "AUTHORIZED"}
    if request.method == "POST":
        form = {k: request.POST.get(k, "").strip() for k in
                ("name", "shop_name", "phone", "license_no", "zone_id", "address", "authorization_status",
                 "password")}
        body = {"name": form["name"], "shop_name": form["shop_name"], "phone": form["phone"],
                "license_no": form["license_no"], "zone_id": _opt_int(form["zone_id"]),
                "address": form["address"] or None,
                "authorization_status": form["authorization_status"] or "PENDING"}
        if form["password"]:
            body["password"] = form["password"]
        try:
            d = request.api.post("/admin/dealers", body)
            messages.success(request, f"Dealer {d['shop_name']} onboarded in {d['zone']['name']} "
                                      f"({d['authorization_status']}). Login: {d['phone']}.")
            return redirect("/admin/dealers/")
        except ApiError as e:
            _report(request, e)
    return render(request, "portal/admin/dealer_form.html", {
        "form": form, "zones": request.api.get("/zones"), "statuses": DEALER_STATUSES})


@admin_required
@require_POST
def dealer_status(request, dealer_id: int):
    status = request.POST.get("authorization_status", "")
    try:
        d = request.api.patch(f"/admin/dealers/{dealer_id}", {"authorization_status": status})
        messages.success(request, f"{d['shop_name']} is now {d['authorization_status']}.")
    except ApiError as e:
        _report(request, e)
    return redirect(_safe_back(request, "/admin/dealers/"))


@admin_required
def dealer_stock(request, dealer_id: int):
    dealer = next((d for d in request.api.get("/admin/dealers") if d["id"] == dealer_id), None)
    return render(request, "portal/admin/dealer_stock.html", {
        "dealer": dealer, "stock": request.api.get(f"/admin/dealers/{dealer_id}/stock")})


# ------------------------------------------------------------------------------- farmers
@admin_required
def farmers(request):
    f = _filters(request, "zone_id", "q", "status")
    return render(request, "portal/admin/farmers.html", {
        "farmers": request.api.get("/admin/farmers", limit=500, **f),
        "zones": request.api.get("/zones"), "f": f, "statuses": FARMER_STATUSES,
    })


@admin_required
@require_http_methods(["GET", "POST"])
def farmer_new(request):
    schemes = request.api.get("/schemes")
    active = [s for s in schemes if s["status"] == "ACTIVE"]
    form = {"has_smartphone": "1", "scheme_id": str(active[0]["id"]) if active else ""}
    if request.method == "POST":
        form = {k: request.POST.get(k, "").strip() for k in
                ("nid", "name", "name_bn", "phone", "zone_id", "village", "land_acres", "crops", "scheme_id",
                 "password")}
        form["has_smartphone"] = "1" if request.POST.get("has_smartphone") else ""
        body = {"nid": form["nid"], "name": form["name"], "name_bn": form["name_bn"] or None,
                "phone": form["phone"], "has_smartphone": bool(form["has_smartphone"]),
                "zone_id": _opt_int(form["zone_id"]), "village": form["village"] or None,
                "land_acres": form["land_acres"] or "0", "crops": _crops(form["crops"]),
                "scheme_id": _opt_int(form["scheme_id"])}
        if form["password"]:
            body["password"] = form["password"]
        try:
            fm = request.api.post("/admin/farmers", body)
            card = fm.get("card") or {}
            messages.success(request, f"Krishok {fm['name']} onboarded in {fm['zone']['name']}. "
                                      f"Card {card.get('card_number', '—')} issued. "
                                      "Disburse the subsidy from the scheme page.")
            return redirect(f"/admin/farmers/{fm['id']}/")
        except ApiError as e:
            _report(request, e)
    return render(request, "portal/admin/farmer_form.html", {
        "form": form, "zones": request.api.get("/zones"), "schemes": schemes})


@admin_required
@require_http_methods(["GET", "POST"])
def farmer_detail(request, farmer_id: int):
    api = request.api
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "update":
                body = {"status": request.POST.get("status") or None,
                        "has_smartphone": bool(request.POST.get("has_smartphone")),
                        "land_acres": request.POST.get("land_acres") or None,
                        "crops": _crops(request.POST.get("crops", "")),
                        "village": request.POST.get("village") or None}
                api.patch(f"/admin/farmers/{farmer_id}", body)
                messages.success(request, "Krishok profile updated.")
            elif action == "card":
                card_id = _opt_int(request.POST.get("card_id"))
                status = request.POST.get("card_status")
                api.patch(f"/admin/cards/{card_id}", params={"status": status})
                messages.success(request, f"Card is now {status}.")
            elif action == "disburse":
                res = api.post(f"/admin/schemes/{_opt_int(request.POST.get('scheme_id'))}/disburse",
                               {"farmer_ids": [farmer_id]})
                _disburse_message(request, res)
        except ApiError as e:
            _report(request, e)
        return redirect(f"/admin/farmers/{farmer_id}/")

    farmer = api.get(f"/admin/farmers/{farmer_id}")
    return render(request, "portal/admin/farmer_detail.html", {
        "farmer": farmer, "statuses": FARMER_STATUSES,
        "orders": api.get("/admin/orders", farmer_id=farmer_id, limit=50),
        "transactions": api.get("/admin/transactions", farmer_id=farmer_id, limit=50),
    })


# ------------------------------------------------------------------------------- products
@admin_required
@require_http_methods(["GET", "POST"])
def products(request):
    form = {"category": "FERTILISER"}
    if request.method == "POST":
        form = {k: request.POST.get(k, "").strip() for k in
                ("sku", "name", "name_bn", "category", "unit", "unit_price", "description")}
        body = {"sku": form["sku"].upper(), "name": form["name"], "name_bn": form["name_bn"] or None,
                "category": form["category"], "unit": form["unit"], "unit_price": form["unit_price"],
                "description": form["description"] or None, "is_active": True}
        try:
            p = request.api.post("/admin/products", body)
            messages.success(request, f"Product {p['name']} ({p['sku']}) added at {p['unit_price']} per {p['unit']}.")
            return redirect("/admin/products/")
        except ApiError as e:
            _report(request, e)
    return render(request, "portal/admin/products.html", {
        "products": request.api.get("/products"), "form": form, "categories": PRODUCT_CATEGORIES})


@admin_required
@require_POST
def product_update(request, product_id: int):
    body = {}
    if request.POST.get("unit_price", "").strip():
        body["unit_price"] = request.POST["unit_price"].strip()
    if "is_active" in request.POST:
        body["is_active"] = request.POST["is_active"] == "1"
    try:
        p = request.api.patch(f"/admin/products/{product_id}", body)
        messages.success(request, f"{p['name']}: price {p['unit_price']}, "
                                  f"{'active' if p['is_active'] else 'inactive'}.")
    except ApiError as e:
        _report(request, e)
    return redirect("/admin/products/")


# ------------------------------------------------------------------------------- schemes
def _scheme_products_from_post(request, products) -> list[dict]:
    out = []
    for p in products:
        if request.POST.get(f"approve_{p['id']}"):
            out.append({"product_id": p["id"],
                        "max_qty_per_season": _opt_int(request.POST.get(f"max_{p['id']}")) or 0})
    return out


def _disburse_message(request, res: dict) -> None:
    done = len(res.get("disbursed") or [])
    already = len(res.get("already_disbursed") or [])
    skipped = len(res.get("skipped_ineligible") or [])
    failed = len(res.get("failed") or [])
    pending = len(res.get("pending") or [])
    text = (f"Disbursed {res.get('amount_per_farmer')} to {done} card(s). "
            f"Already received: {already}. Skipped (ineligible): {skipped}.")
    if failed or pending:
        messages.warning(request, text + f" Failed: {failed}. Pending bank confirmation: {pending}.")
    else:
        messages.success(request, text)


@admin_required
def schemes(request):
    return render(request, "portal/admin/schemes.html", {"schemes": request.api.get("/schemes")})


@admin_required
@require_http_methods(["GET", "POST"])
def scheme_new(request):
    products = request.api.get("/products")
    form = {"status": "ACTIVE"}
    picked = {}
    if request.method == "POST":
        form = {k: request.POST.get(k, "").strip() for k in
                ("code", "name", "season", "start_date", "end_date", "subsidy_amount", "status")}
        sp = _scheme_products_from_post(request, products)
        picked = {x["product_id"]: x["max_qty_per_season"] for x in sp}
        body = dict(form, code=form["code"].upper(), products=sp)
        try:
            s = request.api.post("/admin/schemes", body)
            messages.success(request, f"Scheme {s['code']} created with {len(s['products'])} approved product(s), "
                                      f"fixed subsidy {s['subsidy_amount']} per krishok.")
            return redirect(f"/admin/schemes/{s['id']}/")
        except ApiError as e:
            _report(request, e)
    return render(request, "portal/admin/scheme_form.html", {
        "form": form, "products": products, "picked": picked, "statuses": SCHEME_STATUSES})


@admin_required
@require_http_methods(["GET", "POST"])
def scheme_detail(request, scheme_id: int):
    api = request.api
    products = api.get("/products")
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "update":
                body = {k: request.POST.get(k) or None for k in ("name", "end_date", "status")}
                api.patch(f"/admin/schemes/{scheme_id}", {k: v for k, v in body.items() if v})
                messages.success(request, "Scheme updated.")
            elif action == "products":
                sp = _scheme_products_from_post(request, products)
                api.put(f"/admin/schemes/{scheme_id}/products", sp)
                messages.success(request, f"Approved product list replaced: {len(sp)} product(s).")
            elif action == "disburse":
                ids = [i for i in (_opt_int(x) for x in request.POST.getlist("farmer_ids")) if i]
                res = api.post(f"/admin/schemes/{scheme_id}/disburse", {"farmer_ids": ids} if ids else {})
                _disburse_message(request, res)
        except ApiError as e:
            _report(request, e)
        return redirect(f"/admin/schemes/{scheme_id}/")

    scheme = next((s for s in api.get("/schemes") if s["id"] == scheme_id), None)
    if scheme is None:
        raise ApiError(404, "NOT_FOUND", f"Scheme {scheme_id} not found")
    picked = {p["product_id"]: p["max_qty_per_season"] for p in scheme["products"]}
    return render(request, "portal/admin/scheme_detail.html", {
        "scheme": scheme, "products": products, "picked": picked, "statuses": SCHEME_STATUSES,
    })


# ------------------------------------------------------------------------------- records
@admin_required
def orders(request):
    f = _filters(request, "status", "farmer_id", "dealer_id")
    return render(request, "portal/admin/orders.html", {
        "orders": request.api.get("/admin/orders", limit=200, **f), "f": f, "statuses": ORDER_STATUSES})


@admin_required
def transactions(request):
    f = _filters(request, "type", "status", "farmer_id", "dealer_id")
    return render(request, "portal/admin/transactions.html", {
        "transactions": request.api.get("/admin/transactions", limit=200, **f), "f": f,
        "statuses": TXN_STATUSES, "types": TXN_TYPES})


@admin_required
def audit(request):
    f = _filters(request, "action", "outcome", "reason_code", "farmer_id", "dealer_id")
    return render(request, "portal/admin/audit.html", {
        "entries": request.api.get("/admin/audit", limit=300, **f), "f": f,
        "chain": request.api.get("/admin/audit/verify")})


@admin_required
def rejections(request):
    return render(request, "portal/admin/rejections.html", {
        "entries": request.api.get("/admin/rejections", limit=300)})


@admin_required
def notifications(request):
    f = _filters(request, "kind", "phone")
    return render(request, "portal/admin/notifications.html", {
        "notes": request.api.get("/admin/notifications", limit=300, **f), "f": f,
        "kinds": ["OTP", "RECEIPT", "REJECTION", "DISBURSEMENT", "NEW_ORDER", "PAYMENT_RECEIVED",
                  "PAYMENT_PENDING", "RESTOCK", "WEATHER", "DISEASE"]})
