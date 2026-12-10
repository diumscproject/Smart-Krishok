"""Calls into the Smart Krishok backend (which owns all data and business rules).

* record_diagnosis -> POST /ai/diagnoses : backend stores the diagnosis and returns the
  approved products under the farmer's scheme, from authorized dealers in HIS zone, in stock.
* zones           -> GET  /ai/zones      : zones with coordinates, for the weather job.
* broadcast       -> POST /ai/broadcast  : SMS every active farmer in a zone.

Every failure becomes BackendError with a readable message; callers decide how to degrade.
"""
from __future__ import annotations

import httpx

from .config import Settings


class BackendError(Exception):
    pass


class BackendClient:
    def __init__(self, settings: Settings, client: httpx.Client | None = None):
        self.s = settings
        self.client = client or httpx.Client(timeout=settings.backend_timeout_s)

    @property
    def enabled(self) -> bool:
        return bool(self.s.backend_url)

    def _call(self, method: str, path: str, headers: dict, **kw):
        if not self.enabled:
            raise BackendError("BACKEND_URL is not configured")
        try:
            r = self.client.request(method, f"{self.s.backend_url}{path}", headers=headers, **kw)
        except httpx.HTTPError as exc:
            raise BackendError(f"backend unreachable: {type(exc).__name__}") from exc
        if r.status_code >= 400:
            try:
                detail = r.json()
            except ValueError:
                detail = r.text[:200]
            raise BackendError(f"backend HTTP {r.status_code}: {detail}")
        return r.json()

    def _service_headers(self) -> dict:
        if not self.s.service_api_key:
            raise BackendError("SERVICE_API_KEY is not configured")
        return {"X-Service-Key": self.s.service_api_key}

    def record_diagnosis(self, payload: dict, bearer: str | None) -> dict:
        """With a farmer bearer token the backend ties it to that farmer; otherwise we use the
        service key and payload must carry farmer_id."""
        headers = {"Authorization": bearer} if bearer else self._service_headers()
        return self._call("POST", "/ai/diagnoses", headers, json=payload)

    def zones(self) -> list[dict]:
        return self._call("GET", "/ai/zones", self._service_headers())

    def broadcast(self, zone_id: int, message: str, kind: str = "WEATHER") -> dict:
        return self._call("POST", "/ai/broadcast", self._service_headers(),
                          json={"zone_id": zone_id, "kind": kind, "message": message[:480]})
