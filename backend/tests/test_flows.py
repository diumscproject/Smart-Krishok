"""Happy paths for both purchase flows — same endpoints, same rule engine, only the actor differs."""
from decimal import Decimal

FARMER_A = "01811000001"   # Rafiqul, Savar, smartphone
FARMER_B = "01911000002"   # Morium, Savar, feature phone
DEALER = "01711000001"     # Karim Krishi Bitan, Savar


def test_flow_a_smartphone_farmer_orders_and_pays(api):
    h = api.h(FARMER_A)
    dealers = api.c.get("/farmer/dealers", headers=h).json()
    names = {d["shop_name"] for d in dealers}
    # only AUTHORIZED dealers in his own zone: not the PENDING Savar dealer, not other zones
    assert names == {"Karim Krishi Bitan", "Rahima Sar O Beej Ghar"}

    dealer_id = api.dealer_id(DEALER)
    cat = api.c.get(f"/farmer/dealers/{dealer_id}/catalogue", headers=h).json()
    skus = {c["sku"] for c in cat}
    assert "FRT-UREA" in skus and "PST-GLYP" not in skus  # unapproved product never offered

    card_acct, dealer_acct = api.card_account(FARMER_A), api.dealer_account(DEALER)
    bal0, dbal0, stock0 = api.cbs_balance(card_acct), api.cbs_balance(dealer_acct), api.stock(DEALER, "FRT-UREA")

    r = api.order(FARMER_A, [("FRT-UREA", 1), ("PST-MANC", 1)], dealer_phone=DEALER)
    assert r.status_code == 201, r.text
    order = r.json()
    assert order["status"] == "PENDING_PAYMENT" and order["channel"] == "FARMER_APP"
    assert order["total_amount"] == "1610.00"
    # no money held at order time
    assert api.cbs_balance(card_acct) == bal0
    assert api.c.get("/farmer/me", headers=h).json()["card"]["held_amount"] == "0.00"

    otp = api.request_otp(FARMER_A, order["id"])
    assert otp["sent_to"].endswith("001") and otp["max_attempts"] == 3
    r = api.pay(FARMER_A, order["id"], api.latest_otp(FARMER_A), "flow-a-key-0001")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["result"] == "COMPLETED"
    assert body["transaction"]["status"] == "COMPLETED"
    assert body["order"]["status"] == "PAID"

    assert api.cbs_balance(card_acct) == bal0 - Decimal("1610.00")
    assert api.cbs_balance(dealer_acct) == dbal0 + Decimal("1610.00")
    assert api.stock(DEALER, "FRT-UREA") == stock0 - 1
    assert api.sms(FARMER_A, "RECEIPT")[0]["related_order_id"] == order["id"]

    card = api.c.get("/farmer/card", headers=h).json()
    assert Decimal(card["balance"]) == bal0 - Decimal("1610.00") and card["held_amount"] == "0.00"

    r = api.c.post(f"/orders/{order['id']}/fulfil", headers=api.h(DEALER))
    assert r.status_code == 200 and r.json()["status"] == "FULFILLED"


def test_flow_b_dealer_orders_for_feature_phone_farmer(api):
    dh = api.h(DEALER)
    found = api.c.get("/dealer/farmers/lookup", params={"q": FARMER_B}, headers=dh).json()
    assert len(found) == 1 and found[0]["in_my_zone"] and not found[0]["has_smartphone"]
    farmer_id = found[0]["farmer_id"]

    cat = api.c.get(f"/dealer/farmers/{farmer_id}/catalogue", headers=dh).json()
    urea = next(c for c in cat if c["sku"] == "FRT-UREA")
    assert urea["already_bought"] == 1 and urea["remaining_limit"] == 2  # seeded history counts

    card_acct = api.card_account(FARMER_B)
    bal0 = api.cbs_balance(card_acct)
    r = api.c.post("/orders", json={"farmer_id": farmer_id, "items": [{"product_id": api.product_id("FRT-UREA"),
                                                                      "quantity": 1}]}, headers=dh)
    assert r.status_code == 201, r.text
    order = r.json()
    assert order["channel"] == "DEALER_ASSISTED" and order["farmer_id"] == farmer_id

    api.request_otp(DEALER, order["id"])
    # the OTP goes to the FARMER's phone, never the dealer's
    assert api.sms(FARMER_B, "OTP") and not api.sms(DEALER, "OTP")
    farmer_reads_out = api.latest_otp(FARMER_B)
    r = api.pay(DEALER, order["id"], farmer_reads_out, "flow-b-key-0001")
    assert r.status_code == 200, r.text
    assert r.json()["result"] == "COMPLETED"
    assert api.cbs_balance(card_acct) == bal0 - Decimal("1350.00")
    receipt = api.sms(FARMER_B, "RECEIPT")[0]
    assert "1350.00" in receipt["message"] and receipt["related_order_id"] == order["id"]

    paid = api.c.get("/dealer/orders", params={"status": "PAID"}, headers=dh).json()
    assert any(o["id"] == order["id"] for o in paid)


def test_both_flows_run_the_same_rule_engine(api):
    """Same rejection, same check number and code, whichever actor places the order."""
    a = api.order(FARMER_A, [("FRT-UREA", 1)], dealer_phone="01711000004")          # farmer -> Dhamrai dealer
    b = api.order("01711000004", [("FRT-UREA", 1)], farmer_phone=FARMER_A)           # Dhamrai dealer -> farmer
    for r in (a, b):
        assert r.status_code == 422
        e = r.json()["error"]
        assert (e["code"], e["check"], e["check_name"]) == ("DEALER_OUT_OF_ZONE", 3, "DEALER_IN_FARMER_ZONE")
    assert [c["name"] for c in a.json()["error"]["checks"]] == [c["name"] for c in b.json()["error"]["checks"]]


def test_order_creation_is_idempotent_for_offline_queue(api):
    hdr = {"Idempotency-Key": "offline-queue-0001"}
    r1 = api.order(FARMER_A, [("FRT-TSP", 1)], dealer_phone=DEALER, headers=hdr)
    r2 = api.order(FARMER_A, [("FRT-TSP", 1)], dealer_phone=DEALER, headers=hdr)
    assert r1.status_code == 201 and r2.status_code == 200
    assert r1.json()["id"] == r2.json()["id"]


def test_seed_data_is_complete(api):
    stats = api.c.get("/admin/stats", headers=api.h("admin")).json()
    assert stats["farmers"] == 20 and stats["zones"] == 6
    assert 0 < stats["farmers_smartphone"] < 20
    assert stats["dealers_authorized"] >= 6
    assert stats["orders_paid"] == 8 and stats["orders_rejected"] == 3
    assert stats["total_disbursed"] == "100000.00"  # 20 x fixed 5000
    hist = api.c.get("/farmer/transactions", headers=api.h(FARMER_A)).json()
    assert {t["type"] for t in hist} == {"DISBURSEMENT", "PURCHASE"}
