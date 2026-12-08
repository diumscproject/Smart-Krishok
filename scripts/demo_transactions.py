#!/usr/bin/env python3
"""Walk through both purchase flows and the rejection cases against a running stack.

    python3 scripts/demo_transactions.py                      # http://localhost:8000
    python3 scripts/demo_transactions.py http://192.168.0.5:8000

Uses only the Python standard library. Run `docker compose exec backend python -m app.seed --reset`
first for a clean dataset (the script also works on a used one; some steps may then differ).
"""
import json
import sys
import time
import urllib.error
import urllib.request
import uuid

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/")
CBS = BASE.rsplit(":", 1)[0] + ":8001"

FARMER_A, FARMER_B = "01811000001", "01911000002"
DEALER, OTHER_ZONE_DEALER, PENDING_DEALER = "01711000001", "01711000004", "01711000003"


def call(method, url, body=None, token=None, headers=None):
    h = {"Content-Type": "application/json", **(headers or {})}
    if token:
        h["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, method=method, headers=h,
                                 data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def api(method, path, body=None, token=None, headers=None):
    return call(method, BASE + path, body, token, headers)


def login(user, pw):
    s, b = api("POST", "/auth/login", {"username": user, "password": pw})
    assert s == 200, b
    return b["access_token"]


def title(t):
    print(f"\n=== {t} " + "=" * max(0, 70 - len(t)))


def show(label, status, body):
    if isinstance(body, dict) and "error" in body:
        e = body["error"]
        chk = f" [check {e['check']} {e['check_name']}]" if e.get("check") else ""
        print(f"  {label}: HTTP {status} REJECTED {e['code']}{chk} - {e['message']}")
    elif isinstance(body, dict) and "result" in body:
        t = body["transaction"]
        print(f"  {label}: HTTP {status} {body['result']} txn {t['txn_ref']} BDT {t['amount']} "
              f"balance after {t['balance_after']}")
    elif isinstance(body, dict) and "order_no" in body:
        print(f"  {label}: HTTP {status} order {body['order_no']} {body['status']} BDT {body['total_amount']}")
    else:
        print(f"  {label}: HTTP {status} {json.dumps(body)[:160]}")


def otp_for(phone):
    return api("GET", f"/debug/otp/latest?phone={phone}")[1]["otp"]


def products(token):
    return {p["sku"]: p["id"] for p in api("GET", "/products", token=token)[1]}


def main():
    s, h = api("GET", "/health")
    print(f"Backend {BASE}: {h}")
    admin = login("admin", "admin123")
    sku = products(admin)
    dealers = {d["phone"]: d["id"] for d in api("GET", "/admin/dealers", token=admin)[1]}

    title("Flow A - smartphone farmer Rafiqul orders in the app")
    fa = login(FARMER_A, "farmer123")
    me = api("GET", "/farmer/me", token=fa)[1]
    print(f"  {me['name']}, zone {me['zone']['name']}, card {me['card']['card_number']} "
          f"balance BDT {me['card']['available_balance']}")
    print("  Dealers he can see:", [d["shop_name"] for d in api("GET", "/farmer/dealers", token=fa)[1]])
    s, o = api("POST", "/orders", {"dealer_id": dealers[DEALER], "items": [{"product_id": sku["PST-MANC"], "quantity": 1}]}, fa)
    show("place order", s, o)
    s, b = api("POST", f"/orders/{o['id']}/otp", token=fa)
    print(f"  OTP sent to {b['sent_to']}  (SMS outbox says: {otp_for(FARMER_A)})")
    s, b = api("POST", f"/orders/{o['id']}/pay", {"otp": otp_for(FARMER_A)}, fa, {"Idempotency-Key": str(uuid.uuid4())})
    show("pay", s, b)

    title("Flow B - dealer Karim serves feature-phone farmer Morium at the shop")
    dk = login(DEALER, "dealer123")
    f = api("GET", f"/dealer/farmers/lookup?q={FARMER_B}", token=dk)[1][0]
    print(f"  lookup: {f['name']} phone {f['phone_masked']} smartphone={f['has_smartphone']} in_my_zone={f['in_my_zone']}")
    s, o = api("POST", "/orders", {"farmer_id": f["farmer_id"], "items": [{"product_id": sku["FRT-TSP"], "quantity": 1}]}, dk)
    show("dealer builds order", s, o)
    api("POST", f"/orders/{o['id']}/otp", token=dk)
    code = otp_for(FARMER_B)
    print(f"  OTP goes to Morium's own phone; she reads it out: {code}")
    key = str(uuid.uuid4())
    s, b = api("POST", f"/orders/{o['id']}/pay", {"otp": code}, dk, {"Idempotency-Key": key})
    show("dealer enters OTP", s, b)
    s, b = api("POST", f"/orders/{o['id']}/pay", {"otp": code}, dk, {"Idempotency-Key": key})
    show("network retry, same key (no double debit)", s, b)
    print("  replay flag:", b.get("idempotent_replay"))
    receipt = api("GET", f"/debug/sms?phone={FARMER_B}&limit=1")[1][0]["message"]
    print(f"  SMS receipt to Morium: {receipt}")
    s, b = api("POST", f"/orders/{o['id']}/fulfil", token=dk)
    show("dealer hands over goods", s, b)

    title("Rejections - each one logged with its reason, farmer told by SMS")
    s, b = api("POST", "/orders", {"dealer_id": dealers[OTHER_ZONE_DEALER], "items": [{"product_id": sku["FRT-UREA"], "quantity": 1}]}, fa)
    show("dealer in another zone", s, b)
    s, b = api("POST", "/orders", {"dealer_id": dealers[PENDING_DEALER], "items": [{"product_id": sku["FRT-UREA"], "quantity": 1}]}, fa)
    show("dealer not authorized", s, b)
    s, b = api("POST", "/orders", {"farmer_id": f["farmer_id"], "items": [{"product_id": sku["PST-GLYP"], "quantity": 1}]}, dk)
    show("product not approved", s, b)
    s, b = api("POST", "/orders", {"farmer_id": f["farmer_id"], "items": [{"product_id": sku["FRT-UREA"], "quantity": 3}]}, dk)
    show("season limit", s, b)
    s, b = api("POST", "/orders", {"farmer_id": f["farmer_id"], "items": [{"product_id": sku["FRT-MOP"], "quantity": 1}]}, dk)
    show("out of stock", s, b)
    alerts = api("GET", "/dealer/restock-alerts", token=dk)[1]
    print(f"  dealer restock alert: {alerts[0]['message'] if alerts else '-'}")
    s, b = api("POST", "/orders", {"dealer_id": dealers[DEALER], "items": [{"product_id": sku["SED-BR89"], "quantity": 2}, {"product_id": sku["FRT-TSP"], "quantity": 2}, {"product_id": sku["FRT-DAP"], "quantity": 2}]}, fa)
    show("insufficient balance", s, b)
    s, o = api("POST", "/orders", {"farmer_id": f["farmer_id"], "items": [{"product_id": sku["PST-MANC"], "quantity": 1}]}, dk)
    api("POST", f"/orders/{o['id']}/otp", token=dk)
    for i in range(3):
        s, b = api("POST", f"/orders/{o['id']}/pay", {"otp": "000000"}, dk, {"Idempotency-Key": str(uuid.uuid4())})
        show(f"wrong OTP #{i + 1}", s, b)

    title("Unknown bank result -> reconciliation")
    call("POST", CBS + "/admin/faults", {"mode": "unknown_after_commit", "operations": ["debit"], "remaining": 1})
    s, o = api("POST", "/orders", {"farmer_id": f["farmer_id"], "items": [{"product_id": sku["PST-MANC"], "quantity": 1}]}, dk)
    api("POST", f"/orders/{o['id']}/otp", token=dk)
    s, b = api("POST", f"/orders/{o['id']}/pay", {"otp": otp_for(FARMER_B)}, dk, {"Idempotency-Key": str(uuid.uuid4())})
    show("pay while bank times out", s, b)
    s, r = api("POST", "/admin/reconcile?min_age_seconds=0", token=admin)
    print(f"  reconcile: {r}")
    now = api("GET", "/orders/%d" % o["id"], token=dk)[1]["status"]
    print(f"  order now: {now}")

    title("Audit")
    print("  chain:", api("GET", "/admin/audit/verify", token=admin)[1])
    print("  rejections by reason:", api("GET", "/admin/stats", token=admin)[1]["rejections_by_reason"])


if __name__ == "__main__":
    main()
