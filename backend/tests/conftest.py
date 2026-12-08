"""Test harness.

- Backend runs on TEST_DATABASE_URL (PostgreSQL recommended — that's what the demo runs on)
  or a throwaway SQLite file if unset.
- The real mock-CBS app runs in-process; the backend's CBS client talks to it through
  Starlette's TestClient, so every debit/credit goes through the actual CBS code.
- Every test starts from a freshly seeded dataset (the same seed the demo uses).
"""
import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_tmp = tempfile.mkdtemp(prefix="sk-test-")
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", f"sqlite:///{_tmp}/backend.db")
os.environ["CBS_DATABASE_URL"] = f"sqlite:///{_tmp}/cbs.db"
os.environ["RECONCILE_INTERVAL_SECONDS"] = "0"
os.environ["DEBUG_ENDPOINTS"] = "true"
os.environ["PASSWORD_HASH_ITERATIONS"] = "1000"
os.environ["CBS_API_KEY"] = "test-cbs-key"
os.environ["SERVICE_API_KEY"] = "test-ai-key"

sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "mock-cbs"))

from fastapi.testclient import TestClient  # noqa: E402

from mock_cbs import main as cbs_main  # noqa: E402
from app.main import app  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.services.cbs_client import cbs  # noqa: E402
from app import seed as seed_mod  # noqa: E402

cbs_http = TestClient(cbs_main.app, headers={"X-CBS-Key": "test-cbs-key"})
cbs.set_http(cbs_http)


@pytest.fixture()
def client():
    seed_mod.reset_all()
    with SessionLocal() as db:
        out = seed_mod.seed(db)
    assert out["seeded"], out
    with TestClient(app) as c:
        yield c
    cbs_http.post("/admin/faults", json={"mode": "none"})


@pytest.fixture()
def db():
    s = SessionLocal()
    yield s
    s.close()


class Api:
    """Small helper around the HTTP API, used by tests to read like the demo script."""

    def __init__(self, client: TestClient):
        self.c = client
        self._tokens = {}

    def login(self, username, password=None):
        if password is None:
            password = "admin123" if username == "admin" else ("dealer123" if username.startswith("017") else "farmer123")
        r = self.c.post("/auth/login", json={"username": username, "password": password})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}, r.json()

    def h(self, username):
        if username not in self._tokens:
            self._tokens[username] = self.login(username)[0]
        return self._tokens[username]

    def farmer_id(self, phone):
        return self.login(phone)[1]["farmer_id"] if not phone.startswith("017") else None

    def product_id(self, sku):
        r = self.c.get("/products", headers=self.h("admin"))
        return next(p["id"] for p in r.json() if p["sku"] == sku)

    def dealer_id(self, phone):
        r = self.c.get("/admin/dealers", headers=self.h("admin"))
        return next(d["id"] for d in r.json() if d["phone"] == phone)

    def farmer(self, phone):
        r = self.c.get("/admin/farmers", params={"q": phone}, headers=self.h("admin"))
        return r.json()[0]

    def order(self, actor, items, farmer_phone=None, dealer_phone=None, headers=None):
        body = {"items": [{"product_id": self.product_id(s), "quantity": q} for s, q in items]}
        if farmer_phone:
            body["farmer_id"] = self.farmer(farmer_phone)["id"]
        if dealer_phone:
            body["dealer_id"] = self.dealer_id(dealer_phone)
        return self.c.post("/orders", json=body, headers={**self.h(actor), **(headers or {})})

    def request_otp(self, actor, order_id):
        r = self.c.post(f"/orders/{order_id}/otp", headers=self.h(actor))
        assert r.status_code == 200, r.text
        return r.json()

    def latest_otp(self, phone):
        return self.c.get("/debug/otp/latest", params={"phone": phone}).json()["otp"]

    def pay(self, actor, order_id, otp, key):
        return self.c.post(f"/orders/{order_id}/pay", json={"otp": otp},
                           headers={**self.h(actor), "Idempotency-Key": key})

    def cbs_balance(self, account_no):
        from decimal import Decimal
        return Decimal(cbs_http.get(f"/accounts/{account_no}").json()["balance"])

    def cbs_postings(self, account_no, direction=None):
        rows = cbs_http.get(f"/accounts/{account_no}/statement").json()
        return [r for r in rows if r["status"] == "SUCCESS" and (direction is None or r["direction"] == direction)]

    def card_account(self, phone):
        return f"FC-{self.farmer(phone)['card']['card_number']}"

    def dealer_account(self, phone):
        return f"DL-{self.dealer_id(phone):06d}"

    def stock(self, dealer_phone, sku):
        r = self.c.get(f"/admin/dealers/{self.dealer_id(dealer_phone)}/stock", headers=self.h("admin"))
        return next(s["quantity"] for s in r.json() if s["sku"] == sku)

    def sms(self, phone, kind=None):
        rows = self.c.get("/debug/sms", params={"phone": phone, "limit": 500}).json()
        return [r for r in rows if kind is None or r["kind"] == kind]

    def audit(self, **filters):
        return self.c.get("/admin/audit", params={**filters, "limit": 1000}, headers=self.h("admin")).json()

    def fault(self, mode, operations=("debit",), remaining=1):
        r = cbs_http.post("/admin/faults", json={"mode": mode, "operations": list(operations), "remaining": remaining})
        assert r.status_code == 200, r.text


@pytest.fixture()
def api(client):
    return Api(client)
