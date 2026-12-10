"""Auth and roles, the append-only audit chain, the AI hook, and the scheme-only card."""
import pytest
from sqlalchemy import text

from app.db import SessionLocal, engine

FARMER_A = "01811000001"
FARMER_B = "01911000002"
DEALER = "01711000001"


def test_login_and_roles(api):
    assert api.c.post("/auth/login", json={"username": FARMER_A, "password": "wrong"}).status_code == 401
    assert api.c.get("/farmer/me").status_code == 401
    assert api.c.get("/admin/stats", headers=api.h(FARMER_A)).status_code == 403
    assert api.c.get("/admin/stats", headers=api.h(DEALER)).status_code == 403
    assert api.c.get("/dealer/stock", headers=api.h(FARMER_A)).status_code == 403
    assert api.c.get("/farmer/me", headers=api.h(DEALER)).status_code == 403
    me = api.c.get("/auth/me", headers=api.h(FARMER_A)).json()
    assert me["role"] == "farmer" and me["farmer_id"]


def test_actors_only_see_their_own_orders(api):
    o = api.order(DEALER, [("FRT-UREA", 1)], farmer_phone=FARMER_B).json()
    assert api.c.get(f"/orders/{o['id']}", headers=api.h(FARMER_B)).status_code == 200
    assert api.c.get(f"/orders/{o['id']}", headers=api.h(FARMER_A)).status_code == 403
    assert api.c.get(f"/orders/{o['id']}", headers=api.h("01711000002")).status_code == 403
    api.request_otp(DEALER, o["id"])
    otp = api.latest_otp(FARMER_B)
    # another dealer cannot settle this order even holding the OTP
    r = api.pay("01711000002", o["id"], otp, "other-dealer-key-01")
    assert r.status_code == 403


def test_audit_chain_is_intact_and_append_only(api):
    o = api.order(DEALER, [("FRT-UREA", 1)], farmer_phone=FARMER_B).json()
    api.request_otp(DEALER, o["id"])
    api.pay(DEALER, o["id"], api.latest_otp(FARMER_B), "audit-key-0000001")
    api.order(FARMER_A, [("FRT-UREA", 1)], dealer_phone="01711000004")  # a rejection
    v = api.c.get("/admin/audit/verify", headers=api.h("admin")).json()
    assert v["valid"] and v["entries_checked"] > 50
    actions = {a["action"] for a in api.audit()}
    assert {"ORDER_PLACED", "OTP_ISSUED", "PAYMENT_HOLD", "CARD_DEBITED", "DEALER_CREDITED",
            "ORDER_REJECTED", "SUBSIDY_DISBURSED"} <= actions
    with SessionLocal() as db:
        if engine.dialect.name == "postgresql":
            with pytest.raises(Exception, match="append-only"):
                db.execute(text("UPDATE audit_log SET reason = 'tampered' WHERE id = 2"))
                db.commit()
            db.rollback()
            with pytest.raises(Exception, match="append-only"):
                db.execute(text("DELETE FROM audit_log WHERE id = 2"))
                db.commit()
            db.rollback()
        else:  # no trigger on SQLite; the hash chain still detects tampering
            db.execute(text("UPDATE audit_log SET reason = 'tampered' WHERE id = 2"))
            db.commit()
            v = api.c.get("/admin/audit/verify", headers=api.h("admin")).json()
            assert not v["valid"] and v["broken_at_id"] == 2


def test_rejections_are_listed_for_admin(api):
    rej = api.c.get("/admin/rejections", headers=api.h("admin")).json()
    codes = {r["reason_code"] for r in rej}
    assert {"DEALER_OUT_OF_ZONE", "OUT_OF_STOCK", "SEASON_LIMIT_EXCEEDED"} <= codes  # seeded history
    stats = api.c.get("/admin/stats", headers=api.h("admin")).json()
    assert stats["rejections_by_reason"]["OUT_OF_STOCK"] >= 1


def test_ai_hook_maps_disease_to_approved_in_zone_products(api):
    fid = api.farmer(FARMER_A)["id"]
    r = api.c.post("/ai/diagnoses", headers={"X-Service-Key": "test-ai-key"},
                   json={"disease_code": "Tomato___Late_blight", "confidence": 0.91, "farmer_id": fid})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["display_name"] == "Tomato late blight" and not d["is_healthy"]
    skus = [p["sku"] for p in d["recommended_products"]]
    assert "PST-MANC" in skus
    mancozeb = next(p for p in d["recommended_products"] if p["sku"] == "PST-MANC")
    shops = {x["shop_name"] for x in mancozeb["dealers"]}
    assert shops == {"Karim Krishi Bitan", "Rahima Sar O Beej Ghar"}   # authorized, same zone, in stock
    assert all(x["in_stock"] > 0 for x in mancozeb["dealers"])
    # case/space-insensitive labels, farmer token works too
    r = api.c.post("/ai/diagnoses", headers=api.h(FARMER_A),
                   json={"disease_code": "tomato___late_blight", "confidence": 0.8, "notify_sms": True})
    assert r.status_code == 200 and api.sms(FARMER_A, "DISEASE")
    r = api.c.get("/ai/remedies/Corn_(maize)___Cercospora_leaf_spot Gray_leaf_spot", headers=api.h(FARMER_A))
    assert r.status_code == 200


def test_ai_hook_respects_stock_and_auth(api):
    # Dhamrai dealer has no Tricyclazole -> no dealer offered for rice blast in Dhamrai
    fid = api.farmer("01811000005")["id"]
    d = api.c.post("/ai/diagnoses", headers={"X-Service-Key": "test-ai-key"},
                   json={"disease_code": "Rice___Leaf_blast", "confidence": 0.7, "farmer_id": fid}).json()
    assert all(p["dealers"] == [] for p in d["recommended_products"]) and d["note"]
    assert api.c.post("/ai/diagnoses", headers={"X-Service-Key": "nope"},
                      json={"disease_code": "Rice___Leaf_blast", "confidence": 0.7, "farmer_id": fid}).status_code == 401
    r = api.c.post("/ai/diagnoses", headers={"X-Service-Key": "test-ai-key"},
                   json={"disease_code": "Banana___Unknown", "confidence": 0.7, "farmer_id": fid})
    assert r.status_code == 404 and r.json()["error"]["code"] == "UNKNOWN_DISEASE"
    labels = api.c.get("/ai/diseases", headers={"X-Service-Key": "test-ai-key"}).json()
    assert len(labels) >= 44


def test_weather_broadcast_reaches_feature_phones(api):
    r = api.c.post("/ai/broadcast", headers={"X-Service-Key": "test-ai-key"},
                   json={"zone_id": 1, "kind": "WEATHER", "message": "Heavy rain in 24h. Delay urea application."})
    assert r.status_code == 200 and r.json()["recipients"] >= 5
    assert api.sms(FARMER_B, "WEATHER")  # feature-phone farmer got it


def test_card_is_scheme_only_no_withdrawal(api):
    paths = api.c.get("/openapi.json").json()["paths"]
    assert not [p for p in paths if "withdraw" in p or "cash" in p]
    from conftest import cbs_http
    assert cbs_http.post("/withdraw", json={}).status_code in (404, 405)


def test_admin_onboarding_round_trip(api):
    h = api.h("admin")
    d = api.c.post("/admin/dealers", headers=h, json={
        "name": "Test Dealer", "shop_name": "Test Shop", "phone": "01711999999", "license_no": "DAE-T-1",
        "zone_id": 1, "authorization_status": "AUTHORIZED"})
    assert d.status_code == 201, d.text
    assert api.c.post("/admin/dealers", headers=h, json={
        "name": "Dup", "shop_name": "Dup", "phone": "01711999999", "license_no": "DAE-T-2",
        "zone_id": 1}).status_code == 409
    api.login("01711999999", "dealer123")
    bad = api.c.post("/admin/farmers", headers=h, json={"nid": "x", "name": "x", "phone": "123", "zone_id": 1,
                                                        "scheme_id": 1})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "VALIDATION_ERROR"
