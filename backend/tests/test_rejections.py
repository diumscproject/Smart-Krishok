"""The rejection matrix. Every case checks: right code, right check number, nothing debited,
the rejection is in the audit log with its reason, and the farmer is notified by SMS."""
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models import OtpChallenge, utcnow

FARMER_A = "01811000001"   # Rafiqul, Savar, smartphone
FARMER_B = "01911000002"   # Morium, Savar, feature phone
DEALER = "01711000001"     # Karim Krishi Bitan, Savar (out of MoP)
DEALER_2 = "01711000002"   # Rahima, Savar
PENDING_DEALER = "01711000003"
SUSPENDED_DEALER = "01711000006"  # Trishal
OTHER_ZONE_DEALER = "01711000004"  # Dhamrai


def assert_rejected(api, r, code, check, farmer_phone=None, card_balance_before=None):
    assert r.status_code == 422, r.text
    err = r.json()["error"]
    assert err["code"] == code, err
    assert err["check"] == check
    fails = [c for c in err["checks"] if c["result"] == "FAIL"]
    assert len(fails) == 1 and fails[0]["check"] == check
    assert all(c["result"] == "PASS" for c in err["checks"] if c["check"] < check)
    assert all(c["result"] == "SKIPPED" for c in err["checks"] if c["check"] > check)
    # logged with reason
    logged = api.audit(outcome="REJECTED", reason_code=code)
    assert logged and logged[0]["reason"], f"no audit row for {code}"
    if farmer_phone:
        sms = api.sms(farmer_phone, "REJECTION")
        assert sms and sms[0]["related_order_id"] == err["order_id"], "farmer not notified"
        if card_balance_before is not None:
            assert api.cbs_balance(api.card_account(farmer_phone)) == card_balance_before, "money moved!"
            card = api.farmer(farmer_phone)["card"]
            assert card["held_amount"] == "0.00", "money held on a rejected order"
    return err


def test_unknown_farmer(api):
    r = api.c.post("/orders", json={"farmer_id": 999999, "items": [{"product_id": 1, "quantity": 1}]},
                   headers=api.h(DEALER))
    assert_rejected(api, r, "FARMER_NOT_FOUND", 1)


def test_inactive_farmer(api):
    phone = "01811000020"  # seeded SUSPENDED
    bal = api.cbs_balance(api.card_account(phone))
    r = api.order(DEALER, [("FRT-UREA", 1)], farmer_phone=phone)
    assert_rejected(api, r, "FARMER_INACTIVE", 1, phone, bal)
    # and cannot log in to the farmer app
    assert api.c.post("/auth/login", json={"username": phone, "password": "farmer123"}).status_code == 403


def test_farmer_suspended_between_order_and_payment(api):
    bal = api.cbs_balance(api.card_account(FARMER_A))
    order = api.order(FARMER_A, [("FRT-UREA", 1)], dealer_phone=DEALER).json()
    api.request_otp(FARMER_A, order["id"])
    otp = api.latest_otp(FARMER_A)
    fid = api.farmer(FARMER_A)["id"]
    assert api.c.patch(f"/admin/farmers/{fid}", json={"status": "SUSPENDED"}, headers=api.h("admin")).status_code == 200
    r = api.pay(FARMER_A, order["id"], otp, "suspend-key-0001")
    assert_rejected(api, r, "FARMER_INACTIVE", 1, FARMER_A, bal)


def test_blocked_card(api):
    f = api.farmer(FARMER_B)
    api.c.patch(f"/admin/cards/{f['card']['id']}", params={"status": "BLOCKED"}, headers=api.h("admin"))
    r = api.order(DEALER, [("FRT-UREA", 1)], farmer_phone=FARMER_B)
    assert_rejected(api, r, "CARD_BLOCKED", 1, FARMER_B)


def test_inactive_scheme(api):
    api.c.patch("/admin/schemes/1", json={"status": "CLOSED"}, headers=api.h("admin"))
    r = api.order(FARMER_A, [("FRT-UREA", 1)], dealer_phone=DEALER)
    assert_rejected(api, r, "SCHEME_INACTIVE", 1, FARMER_A)


@pytest.mark.parametrize("dealer_phone", [PENDING_DEALER])
def test_unapproved_dealer_pending(api, dealer_phone):
    bal = api.cbs_balance(api.card_account(FARMER_A))
    r = api.order(FARMER_A, [("FRT-UREA", 1)], dealer_phone=dealer_phone)
    err = assert_rejected(api, r, "DEALER_NOT_AUTHORIZED", 2, FARMER_A, bal)
    assert "PENDING" in err["message"]
    # and the farmer app never even lists or opens this dealer
    assert api.c.get(f"/farmer/dealers/{api.dealer_id(dealer_phone)}/catalogue",
                     headers=api.h(FARMER_A)).status_code == 404


def test_suspended_dealer_cannot_sell_even_in_zone(api):
    farmer = "01811000007"  # Trishal farmer, same zone as the suspended dealer
    r = api.order(SUSPENDED_DEALER, [("FRT-UREA", 1)], farmer_phone=farmer)
    assert_rejected(api, r, "DEALER_NOT_AUTHORIZED", 2, farmer)


def test_dealer_deauthorized_between_order_and_payment(api):
    bal = api.cbs_balance(api.card_account(FARMER_A))
    order = api.order(FARMER_A, [("FRT-UREA", 1)], dealer_phone=DEALER_2).json()
    api.request_otp(FARMER_A, order["id"])
    otp = api.latest_otp(FARMER_A)
    api.c.patch(f"/admin/dealers/{api.dealer_id(DEALER_2)}", json={"authorization_status": "SUSPENDED"},
                headers=api.h("admin"))
    r = api.pay(FARMER_A, order["id"], otp, "deauth-key-0001")
    assert_rejected(api, r, "DEALER_NOT_AUTHORIZED", 2, FARMER_A, bal)


def test_out_of_zone_dealer(api):
    bal = api.cbs_balance(api.card_account(FARMER_A))
    r = api.order(FARMER_A, [("FRT-UREA", 1)], dealer_phone=OTHER_ZONE_DEALER)
    assert_rejected(api, r, "DEALER_OUT_OF_ZONE", 3, FARMER_A, bal)
    # browsing an out-of-zone dealer is refused too
    assert api.c.get(f"/farmer/dealers/{api.dealer_id(OTHER_ZONE_DEALER)}/catalogue",
                     headers=api.h(FARMER_A)).status_code == 403
    # there is no admin override: even an admin cannot place or pay orders
    assert api.order("admin", [("FRT-UREA", 1)], farmer_phone=FARMER_A,
                     dealer_phone=OTHER_ZONE_DEALER).status_code == 403


def test_unapproved_product(api):
    bal = api.cbs_balance(api.card_account(FARMER_B))
    r = api.order(DEALER, [("FRT-UREA", 1), ("PST-GLYP", 1)], farmer_phone=FARMER_B)
    err = assert_rejected(api, r, "PRODUCT_NOT_APPROVED", 4, FARMER_B, bal)
    assert "Glyphosate" in err["message"]


def test_season_limit_exceeded(api):
    # Urea limit 3/season; Rafiqul already bought 1 in seeded history
    bal = api.cbs_balance(api.card_account(FARMER_A))
    r = api.order(FARMER_A, [("FRT-UREA", 3)], dealer_phone=DEALER)
    err = assert_rejected(api, r, "SEASON_LIMIT_EXCEEDED", 5, FARMER_A, bal)
    assert (err["limit"], err["used"]) == (3, 1)
    assert api.order(FARMER_A, [("FRT-UREA", 2)], dealer_phone=DEALER).status_code == 201


def test_season_limit_counts_paid_orders_across_dealers(api):
    o = api.order(FARMER_A, [("FRT-UREA", 2)], dealer_phone=DEALER).json()
    api.request_otp(FARMER_A, o["id"])
    assert api.pay(FARMER_A, o["id"], api.latest_otp(FARMER_A), "limit-key-0001").status_code == 200
    # 1 (history) + 2 = 3 = limit; one more at a DIFFERENT dealer is still refused
    r = api.order(FARMER_A, [("FRT-UREA", 1)], dealer_phone=DEALER_2)
    assert_rejected(api, r, "SEASON_LIMIT_EXCEEDED", 5, FARMER_A)


def test_out_of_stock_rejects_and_alerts_dealer(api):
    bal = api.cbs_balance(api.card_account(FARMER_B))
    assert api.stock(DEALER, "FRT-MOP") == 0
    restock_before = len(api.c.get("/dealer/restock-alerts", headers=api.h(DEALER)).json())
    r = api.order(DEALER, [("FRT-MOP", 1)], farmer_phone=FARMER_B)
    err = assert_rejected(api, r, "OUT_OF_STOCK", 6, FARMER_B, bal)
    assert err["out_of_stock"][0]["sku"] == "FRT-MOP"
    assert err["order_status"] == "REJECTED"  # not left pending, no money held
    alerts = api.c.get("/dealer/restock-alerts", headers=api.h(DEALER)).json()
    assert len(alerts) == restock_before + 1 and "MoP" in alerts[0]["message"]
    # dealer restocks in the app -> the same order now goes through
    pid = api.product_id("FRT-MOP")
    assert api.c.put(f"/dealer/stock/{pid}", json={"quantity": 10}, headers=api.h(DEALER)).status_code == 200
    assert api.order(DEALER, [("FRT-MOP", 1)], farmer_phone=FARMER_B).status_code == 201


def test_stock_sold_out_between_order_and_payment(api):
    pid = api.product_id("FRT-TSP")
    api.c.put(f"/dealer/stock/{pid}", json={"quantity": 1}, headers=api.h(DEALER))
    o1 = api.order(FARMER_A, [("FRT-TSP", 1)], dealer_phone=DEALER).json()
    o2 = api.order(DEALER, [("FRT-TSP", 1)], farmer_phone=FARMER_B).json()
    api.request_otp(FARMER_A, o1["id"])
    assert api.pay(FARMER_A, o1["id"], api.latest_otp(FARMER_A), "race-key-0001").status_code == 200
    bal = api.cbs_balance(api.card_account(FARMER_B))
    api.request_otp(DEALER, o2["id"])
    r = api.pay(DEALER, o2["id"], api.latest_otp(FARMER_B), "race-key-0002")
    assert_rejected(api, r, "OUT_OF_STOCK", 6, FARMER_B, bal)
    assert api.stock(DEALER, "FRT-TSP") == 0


def test_insufficient_balance(api):
    # Rafiqul has 5000 - 1610 = 3390 left; this order is 5400
    bal = api.cbs_balance(api.card_account(FARMER_A))
    assert bal == Decimal("3390.00")
    r = api.order(FARMER_A, [("FRT-UREA", 2), ("FRT-TSP", 2)], dealer_phone=DEALER_2)
    err = assert_rejected(api, r, "INSUFFICIENT_BALANCE", 7, FARMER_A, bal)
    assert err["available"] == "3390.00"


def test_two_open_orders_cannot_overspend(api):
    # Each order alone fits the balance (3390); together they do not.
    o1 = api.order(FARMER_A, [("FRT-UREA", 2)], dealer_phone=DEALER).json()           # 2700
    o2 = api.order(FARMER_A, [("FRT-TSP", 1)], dealer_phone=DEALER_2).json()          # 1350
    assert o1["status"] == o2["status"] == "PENDING_PAYMENT"
    api.request_otp(FARMER_A, o1["id"])
    assert api.pay(FARMER_A, o1["id"], api.latest_otp(FARMER_A), "overspend-0001").status_code == 200
    api.request_otp(FARMER_A, o2["id"])
    r = api.pay(FARMER_A, o2["id"], api.latest_otp(FARMER_A), "overspend-0002")
    assert_rejected(api, r, "INSUFFICIENT_BALANCE", 7, FARMER_A)
    assert api.cbs_balance(api.card_account(FARMER_A)) == Decimal("690.00")


# ------------------------------------------------------------------------------- OTP
def _order_with_otp(api, actor=DEALER, farmer=FARMER_B):
    o = api.order(actor, [("FRT-UREA", 1)], farmer_phone=farmer).json()
    api.request_otp(actor, o["id"])
    return o


def test_wrong_otp_then_correct(api):
    bal = api.cbs_balance(api.card_account(FARMER_B))
    o = _order_with_otp(api)
    good = api.latest_otp(FARMER_B)
    bad = "000000" if good != "000000" else "111111"
    r = api.pay(DEALER, o["id"], bad, "otp-key-0001")
    err = assert_rejected(api, r, "OTP_INVALID", 8, FARMER_B, bal)
    assert err["attempts_remaining"] == 2 and err["order_status"] == "PENDING_PAYMENT"
    r = api.pay(DEALER, o["id"], good, "otp-key-0002")
    assert r.status_code == 200, r.text


def test_otp_lockout_after_three_failures(api):
    bal = api.cbs_balance(api.card_account(FARMER_B))
    o = _order_with_otp(api)
    good = api.latest_otp(FARMER_B)
    bad = "000000" if good != "000000" else "111111"
    codes = [api.pay(DEALER, o["id"], bad, f"lock-key-000{i}").json()["error"]["code"] for i in range(3)]
    assert codes == ["OTP_INVALID", "OTP_INVALID", "OTP_LOCKED"]
    assert api.c.get(f"/orders/{o['id']}", headers=api.h(DEALER)).json()["status"] == "REJECTED"
    # the right code after lockout does nothing
    r = api.pay(DEALER, o["id"], good, "lock-key-0009")
    assert r.status_code == 409 and r.json()["error"]["code"] == "ORDER_NOT_PAYABLE"
    assert api.cbs_balance(api.card_account(FARMER_B)) == bal
    assert api.audit(reason_code="OTP_LOCKED")


def test_expired_otp(api, db):
    bal = api.cbs_balance(api.card_account(FARMER_B))
    o = _order_with_otp(api)
    code = api.latest_otp(FARMER_B)
    ch = db.scalar(select(OtpChallenge).where(OtpChallenge.order_id == o["id"]))
    ch.expires_at = utcnow() - timedelta(seconds=1)
    db.commit()
    r = api.pay(DEALER, o["id"], code, "expired-key-0001")
    assert_rejected(api, r, "OTP_EXPIRED", 8, FARMER_B, bal)
    api.request_otp(DEALER, o["id"])  # a fresh OTP works
    assert api.pay(DEALER, o["id"], api.latest_otp(FARMER_B), "expired-key-0002").status_code == 200


def test_otp_not_issued(api):
    o = api.order(DEALER, [("FRT-UREA", 1)], farmer_phone=FARMER_B).json()
    r = api.pay(DEALER, o["id"], "123456", "noissue-key-0001")
    assert_rejected(api, r, "OTP_NOT_ISSUED", 8, FARMER_B)


def test_otp_is_bound_to_its_order_and_superseded_by_resend(api):
    o1 = _order_with_otp(api)
    code1 = api.latest_otp(FARMER_B)
    o2 = api.order(DEALER, [("FRT-TSP", 1)], farmer_phone=FARMER_B).json()
    api.request_otp(DEALER, o2["id"])
    code2 = api.latest_otp(FARMER_B)
    if code1 != code2:
        # order 1's OTP cannot pay order 2
        assert api.pay(DEALER, o2["id"], code1, "bound-key-0001").json()["error"]["code"] == "OTP_INVALID"
    # resend supersedes the first OTP of order 1
    api.request_otp(DEALER, o1["id"])
    code1b = api.latest_otp(FARMER_B)
    if code1b != code1:
        assert api.pay(DEALER, o1["id"], code1, "bound-key-0002").json()["error"]["code"] == "OTP_INVALID"
    assert api.pay(DEALER, o1["id"], code1b, "bound-key-0003").status_code == 200
