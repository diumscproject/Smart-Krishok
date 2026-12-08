import os
import sys
import tempfile
from pathlib import Path

os.environ["CBS_DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/cbs.db"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from mock_cbs.main import app  # noqa: E402

c = TestClient(app)


@pytest.fixture(autouse=True)
def fresh():
    c.post("/admin/reset")
    c.post("/accounts", json={"account_no": "FC-1", "holder_name": "F", "kind": "FARMER_CARD", "opening_balance": "100"})
    c.post("/accounts", json={"account_no": "DL-1", "holder_name": "D", "kind": "DEALER"})


def post(path, ref, amount="40", acct="FC-1"):
    return c.post(path, json={"account_no": acct, "amount": amount, "reference": ref})


def test_debit_credit_and_idempotent_reference():
    r = post("/debit", "REF-1")
    assert r.json()["status"] == "SUCCESS" and r.json()["balance_after"] == "60.00"
    again = post("/debit", "REF-1")
    assert again.json()["duplicate"] is True
    assert c.get("/accounts/FC-1").json()["balance"] == "60.00"   # not debited twice
    assert post("/debit", "REF-1", amount="41").status_code == 409     # same ref, different posting
    assert post("/credit", "REF-2", acct="DL-1").json()["balance_after"] == "40.00"


def test_business_failures():
    assert post("/debit", "REF-3", amount="1000").json()["reason"] == "INSUFFICIENT_FUNDS"
    assert post("/debit", "REF-4", acct="NOPE").json()["reason"] == "ACCOUNT_NOT_FOUND"
    c.patch("/accounts/FC-1", json={"status": "BLOCKED"})
    assert post("/debit", "REF-5").json()["reason"] == "ACCOUNT_BLOCKED"
    assert c.get("/transactions/REF-3").json()["status"] == "FAILED"


def test_unknown_after_commit_then_status_lookup():
    c.post("/admin/faults", json={"mode": "unknown_after_commit", "operations": ["debit"], "remaining": 1})
    assert post("/debit", "REF-6").status_code == 504
    assert c.get("/transactions/REF-6").json()["status"] == "SUCCESS"
    assert c.get("/accounts/FC-1").json()["balance"] == "60.00"
    assert post("/debit", "REF-7").status_code == 200  # fault consumed


def test_unknown_before_commit_then_not_found():
    c.post("/admin/faults", json={"mode": "unknown_before_commit", "operations": ["debit"], "remaining": 1})
    assert post("/debit", "REF-8").status_code == 504
    r = c.get("/transactions/REF-8")
    assert r.status_code == 404 and r.json()["status"] == "NOT_FOUND"
    assert c.get("/accounts/FC-1").json()["balance"] == "100.00"


def test_no_withdrawal_endpoint():
    assert c.post("/withdraw", json={}).status_code in (404, 405)
