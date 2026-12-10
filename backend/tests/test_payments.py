"""Idempotency, unknown CBS results and reconciliation, disbursement, concurrency."""
import threading
from decimal import Decimal

from app.db import SessionLocal
from app.services import payments

FARMER_A = "01811000001"
FARMER_B = "01911000002"
DEALER = "01711000001"


def _ready_order(api, items=(("FRT-UREA", 1),)):
    o = api.order(DEALER, list(items), farmer_phone=FARMER_B).json()
    api.request_otp(DEALER, o["id"])
    return o, api.latest_otp(FARMER_B)


def _reconcile():
    with SessionLocal() as db:
        return payments.reconcile(db, min_age_seconds=0)


def test_duplicate_request_same_key_never_double_debits(api):
    acct = api.card_account(FARMER_B)
    bal0, debits0 = api.cbs_balance(acct), len(api.cbs_postings(acct, "DEBIT"))
    o, otp = _ready_order(api)
    r1 = api.pay(DEALER, o["id"], otp, "dup-key-000000001")
    r2 = api.pay(DEALER, o["id"], otp, "dup-key-000000001")  # client retry after a dropped response
    r3 = api.pay(DEALER, o["id"], otp, "dup-key-000000001")
    assert r1.status_code == r2.status_code == r3.status_code == 200
    assert r1.headers["Idempotent-Replay"] == "false" and r2.headers["Idempotent-Replay"] == "true"
    assert r1.json()["transaction"]["txn_ref"] == r2.json()["transaction"]["txn_ref"] == r3.json()["transaction"]["txn_ref"]
    assert api.cbs_balance(acct) == bal0 - Decimal("1350.00")
    assert len(api.cbs_postings(acct, "DEBIT")) == debits0 + 1


def test_duplicate_request_different_key_is_refused(api):
    acct = api.card_account(FARMER_B)
    o, otp = _ready_order(api)
    assert api.pay(DEALER, o["id"], otp, "first-key-00000001").status_code == 200
    bal = api.cbs_balance(acct)
    r = api.pay(DEALER, o["id"], otp, "second-key-0000001")
    assert r.status_code == 409 and r.json()["error"]["code"] == "ORDER_ALREADY_PAID"
    assert api.cbs_balance(acct) == bal


def test_idempotency_key_required_and_not_reusable_across_orders(api):
    o, otp = _ready_order(api)
    r = api.c.post(f"/orders/{o['id']}/pay", json={"otp": otp}, headers=api.h(DEALER))
    assert r.status_code == 400 and r.json()["error"]["code"] == "IDEMPOTENCY_KEY_REQUIRED"
    assert api.pay(DEALER, o["id"], otp, "shared-key-0000001").status_code == 200
    o2, otp2 = _ready_order(api, (("FRT-TSP", 1),))
    r = api.pay(DEALER, o2["id"], otp2, "shared-key-0000001")
    assert r.status_code == 422 and r.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"


def test_concurrent_payments_of_one_order_debit_once(api):
    acct = api.card_account(FARMER_B)
    debits0 = len(api.cbs_postings(acct, "DEBIT"))
    o, otp = _ready_order(api)
    results = []

    def go(i):
        results.append(api.pay(DEALER, o["id"], otp, f"concurrent-key-{i:04d}").status_code)

    threads = [threading.Thread(target=go, args=(i,)) for i in range(5)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert results.count(200) == 1, results
    assert len(api.cbs_postings(acct, "DEBIT")) == debits0 + 1


def test_unknown_cbs_result_debit_applied_then_reconciled(api):
    acct, dacct = api.card_account(FARMER_B), api.dealer_account(DEALER)
    bal0, dbal0 = api.cbs_balance(acct), api.cbs_balance(dacct)
    o, otp = _ready_order(api)
    api.fault("unknown_after_commit", ["debit"])      # bank applies the debit, then times out
    r = api.pay(DEALER, o["id"], otp, "unknown-key-000001")
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["result"] == "PENDING" and body["transaction"]["status"] == "PENDING_RECONCILIATION"
    assert body["order"]["status"] == "PENDING_RECONCILIATION"
    assert api.farmer(FARMER_B)["card"]["held_amount"] == "1350.00"   # hold kept while unknown
    assert api.sms(FARMER_B, "PAYMENT_PENDING")

    # retries must not debit again
    assert api.pay(DEALER, o["id"], otp, "unknown-key-000001").status_code == 202
    r = api.pay(DEALER, o["id"], otp, "unknown-key-000002")
    assert r.status_code == 409 and r.json()["error"]["code"] == "PAYMENT_IN_PROGRESS"
    assert api.cbs_balance(acct) == bal0 - Decimal("1350.00")         # bank moved it exactly once

    s = api.c.post("/admin/reconcile", params={"min_age_seconds": 0}, headers=api.h("admin")).json()
    assert s["completed"] == 1, s
    txn = api.c.get(f"/transactions/{body['transaction']['txn_ref']}", headers=api.h(DEALER)).json()
    assert txn["status"] == "COMPLETED"
    assert api.c.get(f"/orders/{o['id']}", headers=api.h(DEALER)).json()["status"] == "PAID"
    assert api.cbs_balance(acct) == bal0 - Decimal("1350.00")
    assert api.cbs_balance(dacct) == dbal0 + Decimal("1350.00")
    card = api.farmer(FARMER_B)["card"]
    assert card["held_amount"] == "0.00" and Decimal(card["balance"]) == bal0 - Decimal("1350.00")
    assert api.sms(FARMER_B, "RECEIPT")[0]["related_order_id"] == o["id"]
    refs = [p["reference"] for p in api.cbs_postings(acct, "DEBIT")]
    assert sum(1 for x in refs if x.startswith(body["transaction"]["txn_ref"])) == 1  # one debit at the bank
    assert _reconcile()["checked"] == 0  # nothing left


def test_unknown_cbs_result_debit_never_applied_releases_hold(api):
    acct = api.card_account(FARMER_B)
    bal0, stock0 = api.cbs_balance(acct), api.stock(DEALER, "FRT-UREA")
    o, otp = _ready_order(api)
    api.fault("unknown_before_commit", ["debit"])     # bank times out without applying
    r = api.pay(DEALER, o["id"], otp, "lost-key-00000001")
    assert r.status_code == 202
    assert api.stock(DEALER, "FRT-UREA") == stock0 - 1   # reserved while unknown
    s = _reconcile()
    assert s["failed"] == 1, s
    order = api.c.get(f"/orders/{o['id']}", headers=api.h(DEALER)).json()
    assert order["status"] == "REJECTED" and order["rejection_code"] == "CBS_NOT_APPLIED"
    assert api.cbs_balance(acct) == bal0
    assert api.farmer(FARMER_B)["card"]["held_amount"] == "0.00"
    assert api.stock(DEALER, "FRT-UREA") == stock0       # stock released
    # replay of the original request now reports the failure, still without moving money
    r = api.pay(DEALER, o["id"], otp, "lost-key-00000001")
    assert r.status_code == 422 and r.json()["error"]["code"] == "CBS_NOT_APPLIED"
    assert api.cbs_balance(acct) == bal0


def test_cbs_down_during_reconciliation_stays_pending_until_back(api):
    acct = api.card_account(FARMER_B)
    bal0 = api.cbs_balance(acct)
    o, otp = _ready_order(api)
    api.fault("unknown_after_commit", ["debit"])
    assert api.pay(DEALER, o["id"], otp, "down-key-000000001").status_code == 202
    api.fault("down", ["status", "debit", "credit"], remaining=-1)
    assert _reconcile()["still_pending"] == 1
    api.fault("none")
    assert _reconcile()["completed"] == 1
    assert api.cbs_balance(acct) == bal0 - Decimal("1350.00")


def test_dealer_credit_unknown_is_settled_by_reconciliation(api):
    dacct = api.dealer_account(DEALER)
    dbal0 = api.cbs_balance(dacct)
    o, otp = _ready_order(api)
    api.fault("unknown_before_commit", ["credit"])
    r = api.pay(DEALER, o["id"], otp, "credit-key-0000001")
    assert r.status_code == 200 and r.json()["transaction"]["status"] == "DEBITED"  # farmer paid; goods may go
    assert api.cbs_balance(dacct) == dbal0
    s = _reconcile()
    assert s["dealer_credits_settled"] == 1, s
    assert api.cbs_balance(dacct) == dbal0 + Decimal("1350.00")
    assert len(api.cbs_postings(dacct, "CREDIT")) == len({p["reference"] for p in api.cbs_postings(dacct, "CREDIT")})


def test_bank_declines_debit(api):
    """The CBS is the final word on balance: if it declines, nothing moves and stock returns."""
    acct = api.card_account(FARMER_B)
    o, otp = _ready_order(api)
    from conftest import cbs_http
    cbs_http.patch(f"/accounts/{acct}", json={"status": "BLOCKED"})
    stock0 = api.stock(DEALER, "FRT-UREA")
    r = api.pay(DEALER, o["id"], otp, "decline-key-000001")
    assert r.status_code == 422 and r.json()["error"]["code"] == "CBS_ACCOUNT_BLOCKED"
    assert api.stock(DEALER, "FRT-UREA") == stock0
    assert api.farmer(FARMER_B)["card"]["held_amount"] == "0.00"


def test_disbursement_is_fixed_and_never_twice(api):
    txns = api.c.get("/admin/transactions", params={"type": "DISBURSEMENT", "limit": 500},
                     headers=api.h("admin")).json()
    assert len(txns) == 20 and {t["amount"] for t in txns} == {"5000.00"}   # same for every farmer
    acct = api.card_account(FARMER_A)
    bal = api.cbs_balance(acct)
    r = api.c.post("/admin/schemes/1/disburse", json={}, headers=api.h("admin")).json()
    assert r["disbursed"] == [] and len(r["already_disbursed"]) == 20
    assert api.cbs_balance(acct) == bal


def test_disbursement_unknown_result_reconciled(api):
    fid = api.c.post("/admin/farmers", headers=api.h("admin"), json={
        "nid": "1990000000999", "name": "New Farmer", "phone": "01811999999", "has_smartphone": True,
        "zone_id": 1, "land_acres": "1.0", "crops": ["rice"], "scheme_id": 1}).json()["id"]
    api.fault("unknown_after_commit", ["credit"])
    r = api.c.post("/admin/schemes/1/disburse", json={"farmer_ids": [fid]}, headers=api.h("admin")).json()
    assert r["pending"] == [fid]
    assert _reconcile()["completed"] == 1
    f = api.c.get(f"/admin/farmers/{fid}", headers=api.h("admin")).json()
    assert f["card"]["balance"] == "5000.00"
    assert api.cbs_balance(f"FC-{f['card']['card_number']}") == Decimal("5000.00")
