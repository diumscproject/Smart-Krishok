"""Unit tests with the backend API MOCKED (no backend needed).

They cover the portal's own logic: role checks, error surfacing, the payment idempotency key,
money handling without floats, and that the app has no database of its own.
"""
from decimal import Decimal
from unittest import mock

import requests
from django.conf import settings
from django.test import SimpleTestCase, override_settings

from portal.api import ApiClient, ApiError, ApiResponse, to_decimal
from portal.templatetags.sk import money


def _fake_response(status, payload, headers=None):
    r = mock.Mock()
    r.status_code = status
    r.content = b"x" if payload is not None else b""
    r.json.return_value = payload
    r.headers = headers or {}
    return r


def login_as(client, role, dealer_id=None):
    payload = {"access_token": "tok", "role": role, "user_id": 9, "farmer_id": None,
               "dealer_id": dealer_id, "full_name": f"Test {role}"}
    with mock.patch("portal.views_common.ApiClient.login", return_value=payload):
        resp = client.post("/login/", {"username": "u", "password": "p"})
    return resp


class NoDatabaseTests(SimpleTestCase):
    def test_no_database_and_no_django_admin(self):
        self.assertEqual(settings.DATABASES["default"]["ENGINE"], "django.db.backends.dummy")
        self.assertNotIn("django.contrib.admin", settings.INSTALLED_APPS)
        self.assertNotIn("django.contrib.auth", settings.INSTALLED_APPS)

    def test_portal_defines_no_models(self):
        from django.apps import apps
        self.assertEqual(list(apps.get_app_config("portal").get_models()), [])


class ApiClientTests(SimpleTestCase):
    def test_error_envelope_becomes_api_error(self):
        body = {"error": {"code": "DEALER_OUT_OF_ZONE", "message": "Dealer is not in the farmer's zone",
                          "check": 3, "checks": [{"check": 3, "result": "FAIL"}]}}
        with mock.patch("portal.api.requests.request", return_value=_fake_response(422, body)):
            with self.assertRaises(ApiError) as cm:
                ApiClient(token="t", base_url="http://x").post("/orders", {})
        e = cm.exception
        self.assertEqual((e.status, e.code), (422, "DEALER_OUT_OF_ZONE"))
        self.assertEqual(e.message, "Dealer is not in the farmer's zone")
        self.assertEqual(e.checks, [{"check": 3, "result": "FAIL"}])

    def test_validation_fields_are_readable(self):
        body = {"error": {"code": "VALIDATION_ERROR", "message": "invalid",
                          "fields": [{"loc": ["body", "phone"], "msg": "String should match pattern"}]}}
        with mock.patch("portal.api.requests.request", return_value=_fake_response(422, body)):
            with self.assertRaises(ApiError) as cm:
                ApiClient(base_url="http://x").post("/admin/farmers", {})
        self.assertEqual(cm.exception.field_errors(), ["phone: String should match pattern"])

    def test_network_failure_is_clear(self):
        with mock.patch("portal.api.requests.request", side_effect=requests.ConnectionError()):
            with self.assertRaises(ApiError) as cm:
                ApiClient(base_url="http://nowhere:8000").get("/zones")
        self.assertEqual(cm.exception.code, "BACKEND_UNREACHABLE")
        self.assertIn("http://nowhere:8000", cm.exception.message)

    def test_bearer_token_and_empty_params_dropped(self):
        with mock.patch("portal.api.requests.request", return_value=_fake_response(200, [])) as req:
            ApiClient(token="abc", base_url="http://x").get("/admin/farmers", zone_id="", q="rafiq")
        kwargs = req.call_args.kwargs
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer abc")
        self.assertEqual(kwargs["params"], {"q": "rafiq"})


class MoneyTests(SimpleTestCase):
    def test_money_is_exact_decimal(self):
        self.assertEqual(money("1350.00"), "৳ 1,350.00")
        self.assertEqual(money("0.10"), "৳ 0.10")
        self.assertEqual(money(None), "—")
        total = sum((to_decimal(x) for x in ["0.10", "0.20", "1349.70"]), Decimal("0"))
        self.assertEqual(f"{total:.2f}", "1350.00")  # 0.1 + 0.2 in float would not be exact


class LoginAndRoleTests(SimpleTestCase):
    def test_login_page_renders(self):
        self.assertEqual(self.client.get("/login/").status_code, 200)

    def test_farmer_login_refused(self):
        resp = login_as(self.client, "farmer")
        self.assertEqual(resp.status_code, 403)
        self.assertContains(resp, "farmer app", status_code=403)

    def test_bad_credentials_show_backend_message(self):
        err = ApiError(401, "INVALID_CREDENTIALS", "Wrong username or password")
        with mock.patch("portal.views_common.ApiClient.login", side_effect=err):
            resp = self.client.post("/login/", {"username": "x", "password": "y"})
        self.assertContains(resp, "Wrong username or password", status_code=401)

    def test_admin_redirect_and_role_guard(self):
        resp = login_as(self.client, "admin")
        self.assertRedirects(resp, "/admin/", fetch_redirect_response=False)
        resp = self.client.get("/dealer/stock/")
        self.assertEqual(resp.status_code, 403)

    def test_anonymous_redirected_to_login(self):
        resp = self.client.get("/admin/farmers/")
        self.assertRedirects(resp, "/login/?next=/admin/farmers/", fetch_redirect_response=False)

    def test_expired_token_logs_out(self):
        login_as(self.client, "admin")
        with mock.patch("portal.api.ApiClient.request", side_effect=ApiError(401, "TOKEN_EXPIRED", "expired")):
            resp = self.client.get("/admin/zones/")
        self.assertRedirects(resp, "/login/", fetch_redirect_response=False)
        self.assertRedirects(self.client.get("/admin/zones/"), "/login/?next=/admin/zones/",
                             fetch_redirect_response=False)

    def test_backend_down_shows_message_not_traceback(self):
        login_as(self.client, "admin")
        err = ApiError(0, "BACKEND_UNREACHABLE", "Cannot reach the Smart Krishok server at http://x.")
        with mock.patch("portal.api.ApiClient.request", side_effect=err):
            resp = self.client.get("/admin/zones/")
        self.assertContains(resp, "Cannot reach the Smart Krishok server", status_code=502)

    def test_logout_requires_post(self):
        login_as(self.client, "admin")
        self.assertEqual(self.client.get("/logout/").status_code, 405)
        self.assertRedirects(self.client.post("/logout/"), "/login/", fetch_redirect_response=False)

    def test_next_cannot_redirect_off_site(self):
        payload = {"access_token": "t", "role": "admin", "full_name": "A"}
        with mock.patch("portal.views_common.ApiClient.login", return_value=payload):
            resp = self.client.post("/login/", {"username": "u", "password": "p", "next": "https://evil.example/"})
        self.assertRedirects(resp, "/admin/", fetch_redirect_response=False)


ORDER = {"id": 12, "order_no": "ORD-1", "farmer_id": 2, "farmer_name": "Morium Akter",
         "farmer_phone_masked": "019*****002", "dealer_id": 1, "dealer_shop_name": "Karim", "scheme_id": 1,
         "channel": "DEALER_ASSISTED", "status": "PENDING_PAYMENT", "total_amount": "1350.00",
         "rejection_code": None, "rejection_reason": None,
         "items": [{"product_id": 1, "product_name": "Urea", "unit": "bag", "quantity": 1,
                    "unit_price": "1350.00", "line_total": "1350.00"}],
         "created_at": "2026-12-08T10:00:00Z", "paid_at": None, "fulfilled_at": None, "transaction": None}


class PaymentIdempotencyTests(SimpleTestCase):
    def setUp(self):
        login_as(self.client, "dealer", dealer_id=1)

    def test_same_key_reused_on_every_attempt_for_an_order(self):
        keys = []

        def fake(method, path, **kw):
            if path.endswith("/pay"):
                keys.append(kw["headers"]["Idempotency-Key"])
                if len(keys) == 1:
                    raise ApiError(0, "BACKEND_TIMEOUT", "timeout")
                if len(keys) == 2:
                    raise ApiError(422, "OTP_INVALID", "Wrong OTP",
                                   {"checks": [{"check": 8, "name": "OTP_VALID", "result": "FAIL"}],
                                    "attempts_remaining": 2})
                return ApiResponse(200, {"result": "COMPLETED", "message": "Payment successful.",
                                         "idempotent_replay": len(keys) > 3,
                                         "transaction": {"txn_ref": "TXN-1", "amount": "1350.00"}}, {})
            return ApiResponse(200, ORDER, {})

        with mock.patch("portal.api.ApiClient.request", side_effect=fake):
            r1 = self.client.post("/dealer/orders/12/pay/", {"otp": "111111"}, follow=True)
            self.assertContains(r1, "cannot charge twice")
            r2 = self.client.post("/dealer/orders/12/pay/", {"otp": "222222"}, follow=True)
            self.assertContains(r2, "Wrong OTP")
            self.assertContains(r2, "Attempts remaining")
            r3 = self.client.post("/dealer/orders/12/pay/", {"otp": "333333"}, follow=True)
            self.assertContains(r3, "Payment successful")
            r4 = self.client.post("/dealer/orders/12/pay/", {"otp": "333333"}, follow=True)
            self.assertContains(r4, "no second charge")
        self.assertEqual(len(keys), 4)
        self.assertEqual(len(set(keys)), 1, "one key per order, reused on retries")
        self.assertGreaterEqual(len(keys[0]), 8)

    def test_different_orders_get_different_keys(self):
        keys = {}

        def fake(method, path, **kw):
            if path.endswith("/pay"):
                keys[path] = kw["headers"]["Idempotency-Key"]
                return ApiResponse(200, {"result": "COMPLETED", "transaction": {}}, {})
            return ApiResponse(200, dict(ORDER, id=int(path.split("/")[2])), {})

        with mock.patch("portal.api.ApiClient.request", side_effect=fake):
            self.client.post("/dealer/orders/12/pay/", {"otp": "1"})
            self.client.post("/dealer/orders/13/pay/", {"otp": "1"})
        self.assertNotEqual(keys["/orders/12/pay"], keys["/orders/13/pay"])

    def test_pending_bank_result_warns_not_to_pay_again(self):
        def fake(method, path, **kw):
            if path.endswith("/pay"):
                return ApiResponse(202, {"result": "PENDING", "message": "Bank result unknown. Do not pay again.",
                                         "transaction": {"txn_ref": "TXN-2"}}, {})
            return ApiResponse(200, dict(ORDER, status="PENDING_RECONCILIATION"), {})

        with mock.patch("portal.api.ApiClient.request", side_effect=fake):
            resp = self.client.post("/dealer/orders/12/pay/", {"otp": "123456"}, follow=True)
        self.assertContains(resp, "Do not pay again")
        self.assertContains(resp, "Do not take payment again")

    def test_empty_otp_not_sent(self):
        with mock.patch("portal.api.ApiClient.request", return_value=ApiResponse(200, ORDER, {})) as req:
            resp = self.client.post("/dealer/orders/12/pay/", {"otp": "  "}, follow=True)
        self.assertContains(resp, "Enter the one-time password")
        self.assertFalse(any(c.args[1].endswith("/pay") for c in req.call_args_list))


class SellOrderTests(SimpleTestCase):
    CATALOGUE = [{"product_id": 1, "sku": "U", "name": "Urea", "name_bn": None, "category": "FERTILISER",
                  "unit": "bag", "unit_price": "1350.00", "in_stock": 0, "season_limit": 3,
                  "already_bought": 0, "remaining_limit": 3}]

    def setUp(self):
        login_as(self.client, "dealer", dealer_id=1)

    def test_rejection_shows_reason_trace_and_restock_hint(self):
        err = ApiError(422, "OUT_OF_STOCK", "Dealer is out of stock: Urea (need 1, have 0)",
                       {"order_id": 77, "checks": [{"check": 6, "name": "DEALER_HAS_STOCK", "result": "FAIL",
                                                    "detail": "Urea need 1 have 0"}]})

        def fake(method, path, **kw):
            if path == "/orders":
                self.assertEqual(kw["json"], {"farmer_id": 2, "items": [{"product_id": 1, "quantity": 1}]})
                raise err
            return ApiResponse(200, self.CATALOGUE, {})

        with mock.patch("portal.api.ApiClient.request", side_effect=fake):
            resp = self.client.post("/dealer/sell/2/", {"qty_1": "1", "idempotency_key": "web-order-abc12345"})
        self.assertContains(resp, "OUT_OF_STOCK")
        self.assertContains(resp, "restock alert")
        self.assertContains(resp, "Dealer Has Stock")

    def test_empty_and_bad_quantities_never_reach_the_api(self):
        with mock.patch("portal.api.ApiClient.request",
                        return_value=ApiResponse(200, self.CATALOGUE, {})) as req:
            r1 = self.client.post("/dealer/sell/2/", {"qty_1": ""})
            r2 = self.client.post("/dealer/sell/2/", {"qty_1": "-1"})
            r3 = self.client.post("/dealer/sell/2/", {"qty_1": "abc"})
        self.assertContains(r1, "Choose at least one product")
        self.assertContains(r2, "whole numbers")
        self.assertContains(r3, "whole numbers")
        self.assertFalse(any(c.args[1] == "/orders" for c in req.call_args_list))

    def test_out_of_zone_farmer_redirected_with_message(self):
        err = ApiError(403, "DEALER_OUT_OF_ZONE", "This farmer is not in your zone")
        with mock.patch("portal.api.ApiClient.request", side_effect=err):
            resp = self.client.get("/dealer/sell/9/", follow=True)
        self.assertContains(resp, "This farmer is not in your zone")


@override_settings(DEMO_SHOW_OTP=False)
class DemoPhoneDisabledTests(SimpleTestCase):
    def test_demo_phone_hidden_when_disabled(self):
        login_as(self.client, "dealer", dealer_id=1)
        self.assertEqual(self.client.get("/demo/phone/?phone=01911000002").status_code, 404)
