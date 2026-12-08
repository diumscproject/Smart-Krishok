"""Client for the (mock) core banking system.

Every call is classified into one of four outcomes:
  SUCCESS    – posting applied
  FAILED     – CBS refused it (insufficient funds, blocked account…). Nothing moved.
  NOT_FOUND  – status lookup: CBS never applied this reference.
  UNKNOWN    – timeout / 5xx / connection error. Money MAY have moved. Must reconcile.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional

import httpx

from ..config import settings


@dataclass
class CbsResult:
    outcome: str
    data: dict = field(default_factory=dict)
    reason: Optional[str] = None

    @property
    def balance_after(self) -> Optional[Decimal]:
        v = self.data.get("balance_after")
        return Decimal(v) if v is not None else None


class CbsClient:
    def __init__(self, http: Optional[httpx.Client] = None):
        self._http = http

    @property
    def http(self) -> httpx.Client:
        if self._http is None:
            headers = {"X-CBS-Key": settings.cbs_api_key} if settings.cbs_api_key else {}
            self._http = httpx.Client(base_url=settings.cbs_url, timeout=settings.cbs_timeout_seconds,
                                      headers=headers)
        return self._http

    def set_http(self, http: httpx.Client) -> None:
        self._http = http

    def _call(self, method: str, path: str, **kw) -> tuple[Optional[httpx.Response], Optional[str]]:
        try:
            return self.http.request(method, path, **kw), None
        except httpx.HTTPError as e:  # timeouts, connection refused, etc.
            return None, f"{type(e).__name__}: {e}"

    def _posting(self, path: str, account_no: str, amount: Decimal, reference: str, narration: str) -> CbsResult:
        resp, err = self._call("POST", path, json={"account_no": account_no, "amount": str(amount),
                                                    "reference": reference, "narration": narration})
        if resp is None:
            return CbsResult("UNKNOWN", reason=err)
        if resp.status_code >= 500:
            return CbsResult("UNKNOWN", reason=f"CBS HTTP {resp.status_code}")
        if resp.status_code != 200:
            return CbsResult("FAILED", reason=f"CBS HTTP {resp.status_code}: {resp.text[:200]}")
        data = resp.json()
        if data.get("status") == "SUCCESS":
            return CbsResult("SUCCESS", data)
        return CbsResult("FAILED", data, reason=data.get("reason"))

    def debit(self, account_no: str, amount: Decimal, reference: str, narration: str = "") -> CbsResult:
        return self._posting("/debit", account_no, amount, reference, narration)

    def credit(self, account_no: str, amount: Decimal, reference: str, narration: str = "") -> CbsResult:
        return self._posting("/credit", account_no, amount, reference, narration)

    def status(self, reference: str) -> CbsResult:
        resp, err = self._call("GET", f"/transactions/{reference}")
        if resp is None:
            return CbsResult("UNKNOWN", reason=err)
        if resp.status_code == 404:
            return CbsResult("NOT_FOUND", resp.json() if resp.content else {})
        if resp.status_code != 200:
            return CbsResult("UNKNOWN", reason=f"CBS HTTP {resp.status_code}")
        data = resp.json()
        return CbsResult("SUCCESS" if data.get("status") == "SUCCESS" else "FAILED", data, data.get("reason"))

    def open_account(self, account_no: str, holder_name: str, kind: str, opening_balance: Decimal = Decimal("0")) -> CbsResult:
        resp, err = self._call("POST", "/accounts", json={"account_no": account_no, "holder_name": holder_name,
                                                           "kind": kind, "opening_balance": str(opening_balance)})
        if resp is None or resp.status_code != 200:
            return CbsResult("UNKNOWN", reason=err or f"CBS HTTP {resp.status_code}")
        return CbsResult("SUCCESS", resp.json())

    def balance(self, account_no: str) -> CbsResult:
        resp, err = self._call("GET", f"/accounts/{account_no}")
        if resp is None or resp.status_code >= 500:
            return CbsResult("UNKNOWN", reason=err or f"CBS HTTP {resp.status_code}")
        if resp.status_code == 404:
            return CbsResult("NOT_FOUND")
        return CbsResult("SUCCESS", resp.json())


cbs = CbsClient()

TREASURY_ACCOUNT = "GOV-TREASURY-001"
