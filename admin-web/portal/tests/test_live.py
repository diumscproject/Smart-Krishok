"""End-to-end tests through the portal against a RUNNING backend + mock CBS (no mocks).

Skipped unless ``SK_LIVE_API_URL`` is set, e.g.::

    SK_LIVE_API_URL=http://localhost:8000 python manage.py test portal.tests.test_live

Each run onboards its own zone, dealer, krishok, product and scheme through the admin screens,
so it does not depend on (or disturb) the seeded demo data, and can be repeated.

Covers: admin onboarding and disbursement, Flow B (dealer-assisted order + OTP) end to end, the
idempotent payment retry, and the rule-engine rejection matrix as seen from the dealer portal,
with every rejection visible in the admin audit log.
"""
import os
import random
import re
import unittest
from decimal import Decimal

from django.test import Client, SimpleTestCase, override_settings

from portal.api import ApiClient, ApiError

LIVE = os.getenv("SK_LIVE_API_URL")
RUN = f"{random.randint(0, 99999):05d}"


def _phone(prefix):
    return prefix + f"{random.randint(0, 99999999):08d}"


def _msgs(resp):
    return [str(m) for m in resp.context["messages"]] if resp.context and "messages" in resp.context else []


@unittest.skipUnless(LIVE, "set SK_LIVE_API_URL to run against a live backend")
@override_settings(API_BASE_URL=(LIVE or "").rstrip("/"), DEMO_SHOW_OTP=True)
class LivePortalTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.api = ApiClient(base_url=LIVE)
        cls.api.token = cls.api.login("admin", "admin123")["access_token"]
        cls.admin = Client()
        r = cls.admin.post("/login/", {"username": "admin", "password": "admin123"})
        assert r.status_code == 302 and r["Location"] == "/admin/", r

        # --- onboarding through the admin screens
        cls.zone_code = f"TST-{RUN}"
        cls._post(cls.admin, "/admin/zones/", {"code": cls.zone_code, "name": f"Test Zone {RUN}",
                                               "district": "Dhaka", "division": "Dhaka"})
        cls.zone2_code = f"TSB-{RUN}"
        cls._post(cls.admin, "/admin/zones/", {"code": cls.zone2_code, "name": f"Other Zone {RUN}",
                                               "district": "Gazipur", "division": "Dhaka"})
        zones = {z["code"]: z for z in cls.api.get("/zones")}
        cls.zone_id, cls.zone2_id = zones[cls.zone_code]["id"], zones[cls.zone2_code]["id"]

        cls.sku = f"TST-{RUN}"
        cls._post(cls.admin, "/admin/products/", {"sku": cls.sku, "name": f"Test Urea {RUN}", "category": "FERTILISER",
                                                  "unit": "bag (50 kg)", "unit_price": "400.00"})
        cls.product_id = next(p["id"] for p in cls.api.get("/products") if p["sku"] == cls.sku)
        cls.sku2 = f"TSN-{RUN}"  # a product NOT approved under the scheme
        cls._post(cls.admin, "/admin/products/", {"sku": cls.sku2, "name": f"Unapproved {RUN}",
                                                  "category": "PESTICIDE", "unit": "bottle", "unit_price": "50.00"})
        cls.product2_id = next(p["id"] for p in cls.api.get("/products") if p["sku"] == cls.sku2)

        cls.scheme_code = f"TST-{RUN}"
        r = cls._post(cls.admin, "/admin/schemes/new/", {
            "code": cls.scheme_code, "name": f"Test scheme {RUN}", "season": "Test", "start_date": "2026-01-01",
            "end_date": "2027-12-31", "subsidy_amount": "1000.00", "status": "ACTIVE",
            f"approve_{cls.product_id}": "1", f"max_{cls.product_id}": "3"})
        cls.scheme_id = int(re.search(r"/admin/schemes/(\d+)/", r.redirect_chain[-1][0]).group(1))

        cls.dealer_phone = _phone("017")
        cls._post(cls.admin, "/admin/dealers/new/", {
            "name": "Test Dealer", "shop_name": f"Test Shop {RUN}", "phone": cls.dealer_phone,
            "license_no": f"LIC-{RUN}", "zone_id": cls.zone_id, "authorization_status": "AUTHORIZED",
            "password": "dealerpass1"})
        cls.dealer_id = next(d["id"] for d in cls.api.get("/admin/dealers") if d["phone"] == cls.dealer_phone)

        cls.farmer_phone = _phone("019")
        r = cls._post(cls.admin, "/admin/farmers/new/", {
            "nid": f"99{random.randint(0, 10**11):011d}", "name": f"Test Krishok {RUN}", "phone": cls.farmer_phone,
            "zone_id": cls.zone_id, "land_acres": "1.25", "crops": "rice, jute", "scheme_id": cls.scheme_id})
        cls.farmer_id = int(re.search(r"/admin/farmers/(\d+)/", r.redirect_chain[-1][0]).group(1))

        cls.farmer2_phone = _phone("019")  # same scheme, OTHER zone
        r = cls._post(cls.admin, "/admin/farmers/new/", {
            "nid": f"98{random.randint(0, 10**11):011d}", "name": f"Far Krishok {RUN}", "phone": cls.farmer2_phone,
            "zone_id": cls.zone2_id, "land_acres": "2", "crops": "rice", "scheme_id": cls.scheme_id})
        cls.farmer2_id = int(re.search(r"/admin/farmers/(\d+)/", r.redirect_chain[-1][0]).group(1))

        # --- disburse the fixed subsidy through the scheme screen (all eligible under this scheme)
        r = cls._post(cls.admin, f"/admin/schemes/{cls.scheme_id}/", {"action": "disburse"})
        assert any("Disbursed 1000.00 to 2 card(s)" in m for m in _msgs(r)), _msgs(r)

        cls.dealer = Client()
        r = cls.dealer.post("/login/", {"username": cls.dealer_phone, "password": "dealerpass1"})
        assert r.status_code == 302 and r["Location"] == "/dealer/", r

    @classmethod
    def _post(cls, client, url, data):
        r = client.post(url, data, follow=True)
        assert r.status_code == 200, (url, r.status_code)
        for m in r.context["messages"]:
            assert m.level_tag != "error", (url, str(m))
        return r

    # ----------------------------------------------------------------------------- helpers
    def farmer(self, fid=None):
        return self.api.get(f"/admin/farmers/{fid or self.farmer_id}")

    def set_stock(self, qty, pid=None):
        r = self.dealer.post("/dealer/stock/", {"product_id": pid or self.product_id, "mode": "set", "value": qty},
                             follow=True)
        self.assertContains(r, f"stock is now {qty}")

    def place(self, qty, pid=None, fid=None):
        return self.dealer.post(f"/dealer/sell/{fid or self.farmer_id}/",
                                {f"qty_{pid or self.product_id}": str(qty),
                                 "idempotency_key": f"web-order-{random.getrandbits(64):x}"}, follow=True)

    def latest_otp(self, phone=None):
        return self.api.get("/debug/otp/latest", phone=phone or self.farmer_phone)

    def order_id_from(self, resp):
        return int(re.search(r"/dealer/orders/(\d+)/", resp.redirect_chain[-1][0]).group(1))

    def assert_rejected(self, resp, code):
        self.assertContains(resp, code)
        self.assertContains(resp, "Rejected by check")

    def assert_audited(self, code, farmer_id=None):
        rows = self.api.get("/admin/audit", reason_code=code, farmer_id=farmer_id or self.farmer_id, limit=5)
        self.assertTrue(rows, f"no audit entry for {code}")
        r = self.admin.get(f"/admin/audit/?reason_code={code}&farmer_id={farmer_id or self.farmer_id}")
        self.assertContains(r, code)
        return rows[0]

    # ----------------------------------------------------------------------------- tests
    def test_01_admin_pages_render(self):
        for url in ["/admin/", "/admin/zones/", "/admin/dealers/", f"/admin/dealers/{self.dealer_id}/stock/",
                    "/admin/farmers/", f"/admin/farmers/{self.farmer_id}/", "/admin/products/", "/admin/schemes/",
                    f"/admin/schemes/{self.scheme_id}/", "/admin/schemes/new/", "/admin/farmers/new/",
                    "/admin/dealers/new/", "/admin/orders/", "/admin/transactions/", "/admin/audit/",
                    "/admin/rejections/", "/admin/sms/", f"/admin/farmers/?zone_id={self.zone_id}"]:
            with self.subTest(url=url):
                self.assertEqual(self.admin.get(url).status_code, 200, url)
        r = self.admin.get("/admin/")
        self.assertContains(r, "Hash chain valid")

    def test_02_onboarded_data_is_in_the_backend(self):
        f = self.farmer()
        self.assertEqual(f["zone_id"], self.zone_id)
        self.assertFalse(f["has_smartphone"])
        self.assertEqual(f["crops"], ["rice", "jute"])
        self.assertEqual(f["card"]["balance"], "1000.00")
        scheme = next(s for s in self.api.get("/schemes") if s["id"] == self.scheme_id)
        self.assertEqual([(p["product_id"], p["max_qty_per_season"]) for p in scheme["products"]],
                         [(self.product_id, 3)])
        # disbursing again pays nobody twice
        r = self.admin.post(f"/admin/schemes/{self.scheme_id}/", {"action": "disburse"}, follow=True)
        self.assertContains(r, "Disbursed 1000.00 to 0 card(s). Already received: 2")
        self.assertEqual(self.farmer()["card"]["balance"], "1000.00")

    def test_03_dealer_pages_render(self):
        for url in ["/dealer/", "/dealer/stock/", "/dealer/orders/", "/dealer/sell/", "/dealer/notifications/",
                    "/dealer/settlement/", f"/dealer/sell/?q={self.farmer_phone}"]:
            with self.subTest(url=url):
                self.assertEqual(self.dealer.get(url).status_code, 200, url)
        self.assertEqual(self.dealer.get("/admin/").status_code, 403)
        self.assertEqual(self.admin.get("/dealer/").status_code, 403)

    def test_10_flow_b_full_purchase_with_otp_and_idempotent_retry(self):
        self.set_stock(5)
        r = self.dealer.get(f"/dealer/sell/?q={self.farmer_phone}")
        self.assertContains(r, f"Test Krishok {RUN}")
        self.assertContains(r, "my zone")
        before = Decimal(self.farmer()["card"]["balance"])

        r = self.place(1)
        oid = self.order_id_from(r)
        self.assertContains(r, "One-time password sent")
        self.assertContains(r, "PENDING_PAYMENT")
        self.assertContains(r, "Open phone")  # demo helper, prefilled from the phone lookup
        otp = self.latest_otp()
        self.assertEqual(otp["order_id"], oid)
        # the demo "farmer's phone" page shows the SMS
        self.assertContains(self.dealer.get(f"/demo/phone/?phone={self.farmer_phone}"), otp["otp"])

        wrong = "000000" if otp["otp"] != "000000" else "111111"
        r = self.dealer.post(f"/dealer/orders/{oid}/pay/", {"otp": wrong}, follow=True)
        self.assertContains(r, "OTP_INVALID")
        self.assertContains(r, "Attempts remaining")
        self.assertEqual(Decimal(self.farmer()["card"]["balance"]), before)

        r = self.dealer.post(f"/dealer/orders/{oid}/pay/", {"otp": otp["otp"]}, follow=True)
        self.assertContains(r, "Payment successful")
        self.assertContains(r, "Goods handed over")
        after = Decimal(self.farmer()["card"]["balance"])
        self.assertEqual(before - after, Decimal("400.00"))

        # retry of the same payment (double click / network retry): replayed, never debited twice
        r = self.dealer.post(f"/dealer/orders/{oid}/pay/", {"otp": otp["otp"]}, follow=True)
        self.assertContains(r, "no second charge")
        self.assertEqual(Decimal(self.farmer()["card"]["balance"]), after)
        purchases = self.api.get("/admin/transactions", farmer_id=self.farmer_id, type="PURCHASE")
        self.assertEqual(len([t for t in purchases if t["order_id"] == oid]), 1)

        r = self.dealer.post(f"/dealer/orders/{oid}/fulfil/", follow=True)
        self.assertContains(r, "marked as handed over")
        self.assertEqual(self.api.get(f"/orders/{oid}")["status"], "FULFILLED")
        # stock went down, SMS receipt went to the farmer's own phone
        stock = {s["product_id"]: s["quantity"] for s in self.api.get(f"/admin/dealers/{self.dealer_id}/stock")}
        self.assertEqual(stock[self.product_id], 4)
        sms = self.api.get("/admin/notifications", phone=self.farmer_phone, kind="RECEIPT")
        self.assertTrue(sms, "no SMS receipt")
        # settlement summary shows it
        r = self.dealer.get("/dealer/settlement/")
        self.assertContains(r, "৳ 400.00")
        self.assertContains(r, f"Test Urea {RUN}")
        # admin views show the transaction
        self.assertContains(self.admin.get(f"/admin/transactions/?farmer_id={self.farmer_id}"), "PURCHASE")

    def test_20_reject_season_limit(self):
        self.set_stock(10)
        r = self.place(4)  # limit 3
        self.assert_rejected(r, "SEASON_LIMIT_EXCEEDED")
        self.assert_audited("SEASON_LIMIT_EXCEEDED")

    def test_21_reject_insufficient_balance(self):
        self.set_stock(10)
        # 1000 subsidy; after test_10 the card has 600; 2 bags = 800
        bal = Decimal(self.farmer()["card"]["available_balance"])
        qty = int(bal // Decimal("400.00")) + 1
        if qty > 3:  # test_10 did not run: cannot exceed balance within the season limit; still check
            self.skipTest("needs test_10 to have spent part of the balance")
        r = self.place(qty)
        self.assert_rejected(r, "INSUFFICIENT_BALANCE")
        self.assert_audited("INSUFFICIENT_BALANCE")

    def test_22_reject_out_of_stock_sends_restock_alert(self):
        self.set_stock(0)
        r = self.place(1)
        self.assert_rejected(r, "OUT_OF_STOCK")
        self.assertContains(r, "restock alert")
        self.assert_audited("OUT_OF_STOCK")
        r = self.dealer.get("/dealer/")
        self.assertContains(r, "Restock alerts")
        self.assertContains(self.dealer.get("/dealer/notifications/?kind=RESTOCK"), "RESTOCK")
        self.set_stock(10)

    def test_23_reject_product_not_approved(self):
        self.set_stock(10, pid=self.product2_id)
        # not in the catalogue for this farmer, so post the form field directly
        r = self.place(1, pid=self.product2_id)
        self.assertNotContains(r, "Order ORD-")
        self.assertContains(r, "Choose at least one product")  # the portal only offers approved products
        # and the backend itself rejects it if someone bypasses the form
        with self.assertRaises(ApiError) as cm:
            ApiClient(token=self._dealer_token()).post(
                "/orders", {"farmer_id": self.farmer_id, "items": [{"product_id": self.product2_id, "quantity": 1}]})
        self.assertEqual(cm.exception.code, "PRODUCT_NOT_APPROVED")
        self.assert_audited("PRODUCT_NOT_APPROVED")

    def test_24_reject_out_of_zone(self):
        r = self.dealer.get(f"/dealer/sell/?q={self.farmer2_phone}")
        self.assertContains(r, "other zone")
        self.assertNotContains(r, f'href="/dealer/sell/{self.farmer2_id}/"')
        r = self.dealer.get(f"/dealer/sell/{self.farmer2_id}/", follow=True)
        self.assertEqual(r.redirect_chain[-1][0], "/dealer/sell/")
        self.assertTrue(any("zone" in m.lower() for m in _msgs(r)), _msgs(r))
        with self.assertRaises(ApiError) as cm:
            ApiClient(token=self._dealer_token()).post(
                "/orders", {"farmer_id": self.farmer2_id, "items": [{"product_id": self.product_id, "quantity": 1}]})
        self.assertEqual(cm.exception.code, "DEALER_OUT_OF_ZONE")
        self.assert_audited("DEALER_OUT_OF_ZONE", farmer_id=self.farmer2_id)

    def test_25_reject_farmer_suspended(self):
        self.set_stock(10)
        r = self.admin.post(f"/admin/farmers/{self.farmer_id}/",
                            {"action": "update", "status": "SUSPENDED", "land_acres": "1.25", "crops": "rice, jute"},
                            follow=True)
        self.assertContains(r, "SUSPENDED")
        try:
            r = self.place(1)
            self.assert_rejected(r, "FARMER_INACTIVE")
            self.assert_audited("FARMER_INACTIVE")
        finally:
            self.admin.post(f"/admin/farmers/{self.farmer_id}/",
                            {"action": "update", "status": "ACTIVE", "land_acres": "1.25", "crops": "rice, jute"})
        self.assertEqual(self.farmer()["status"], "ACTIVE")

    def test_26_reject_card_blocked(self):
        self.set_stock(10)
        card_id = self.farmer()["card"]["id"]
        self.admin.post(f"/admin/farmers/{self.farmer_id}/",
                        {"action": "card", "card_id": card_id, "card_status": "BLOCKED"})
        try:
            r = self.place(1)
            self.assert_rejected(r, "CARD_BLOCKED")
        finally:
            self.admin.post(f"/admin/farmers/{self.farmer_id}/",
                            {"action": "card", "card_id": card_id, "card_status": "ACTIVE"})
        self.assertEqual(self.farmer()["card"]["status"], "ACTIVE")

    def test_27_reject_dealer_not_authorized(self):
        self.set_stock(10)
        r = self.admin.post(f"/admin/dealers/{self.dealer_id}/status/", {"authorization_status": "SUSPENDED"},
                            follow=True)
        self.assertContains(r, "is now SUSPENDED")
        try:
            r = self.place(1)
            self.assertContains(r, "DEALER_NOT_AUTHORIZED")
            self.assert_audited("DEALER_NOT_AUTHORIZED")
        finally:
            self.admin.post(f"/admin/dealers/{self.dealer_id}/status/", {"authorization_status": "AUTHORIZED"})

    def test_28_otp_lockout_after_three_failures(self):
        self.set_stock(10)
        r = self.place(1)
        oid = self.order_id_from(r)
        good = self.latest_otp()["otp"]
        wrong = [c for c in ("000000", "111111", "222222", "333333") if c != good]
        for i in range(3):
            r = self.dealer.post(f"/dealer/orders/{oid}/pay/", {"otp": wrong[i]}, follow=True)
        self.assertContains(r, "OTP_LOCKED")
        self.assertEqual(self.api.get(f"/orders/{oid}")["status"], "REJECTED")
        # even the correct code cannot pay a locked order
        r = self.dealer.post(f"/dealer/orders/{oid}/pay/", {"otp": good}, follow=True)
        self.assertNotContains(r, "Payment successful")
        self.assert_audited("OTP_LOCKED")

    def test_29_cancel_pending_order_takes_no_money(self):
        self.set_stock(10)
        before = self.farmer()["card"]["balance"]
        r = self.place(1)
        oid = self.order_id_from(r)
        r = self.dealer.post(f"/dealer/orders/{oid}/cancel/", follow=True)
        self.assertContains(r, "No money was taken")
        self.assertEqual(self.farmer()["card"]["balance"], before)

    def test_30_admin_sees_rejections_with_reasons(self):
        r = self.admin.get("/admin/rejections/")
        self.assertContains(r, "Rule-engine trace")
        r = self.admin.get(f"/admin/orders/?farmer_id={self.farmer_id}&status=REJECTED")
        self.assertContains(r, "REJECTED")
        # OTP codes are not shown to staff in the SMS outbox
        otp = self.latest_otp()["otp"]
        r = self.admin.get(f"/admin/sms/?phone={self.farmer_phone}&kind=OTP")
        self.assertContains(r, "code hidden from staff")
        self.assertNotContains(r, f"OTP {otp}")

    def test_31_validation_errors_are_shown(self):
        r = self.admin.post("/admin/farmers/new/", {"nid": "1", "name": "X", "phone": "12345", "zone_id": self.zone_id,
                                                    "land_acres": "1", "scheme_id": self.scheme_id}, follow=True)
        self.assertContains(r, "phone")
        self.assertContains(r, "Onboard krishok")  # stayed on the form
        r = self.admin.post("/admin/zones/", {"code": self.zone_code, "name": "Dup", "district": "D", "division": "D"},
                            follow=True)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(any(m.level_tag == "error" for m in r.context["messages"]))

    def _dealer_token(self):
        return ApiClient(base_url=LIVE).login(self.dealer_phone, "dealerpass1")["access_token"]
