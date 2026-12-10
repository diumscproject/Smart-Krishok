"""HTTP client for the Smart Krishok backend API.

The portal never touches a database. Every call goes through :class:`ApiClient`, which adds
the user's bearer token, turns the backend's error envelope
``{"error": {"code", "message", ...}}`` into :class:`ApiError`, and turns network failures
into an ``ApiError`` with code ``BACKEND_UNREACHABLE`` / ``BACKEND_TIMEOUT`` so every screen can
show a clear message instead of a stack trace.

Money stays a string end to end (``"1350.00"``). Where the portal has to add amounts up (the
dealer's daily summary) it uses :class:`decimal.Decimal`, never float.
"""
from __future__ import annotations

import logging
from decimal import Decimal, InvalidOperation
from typing import Any, Optional

import requests
from django.conf import settings

log = logging.getLogger(__name__)


class ApiError(Exception):
    """A failed backend call. ``message`` is safe to show to the user."""

    def __init__(self, status: int, code: str, message: str, data: Optional[dict] = None):
        super().__init__(f"{status} {code}: {message}")
        self.status = status
        self.code = code
        self.message = message
        self.data = data or {}

    @property
    def is_network(self) -> bool:
        return self.code in ("BACKEND_UNREACHABLE", "BACKEND_TIMEOUT")

    @property
    def is_auth(self) -> bool:
        return self.status == 401

    @property
    def checks(self) -> list:
        """Rule-engine trace (one entry per check) on a 422 rejection, else []."""
        return self.data.get("checks") or []

    def field_errors(self) -> list[str]:
        """Readable lines for a VALIDATION_ERROR (``fields`` list from the backend)."""
        out = []
        for f in self.data.get("fields") or []:
            loc = [str(p) for p in f.get("loc", []) if p not in ("body", "query", "path")]
            out.append(f"{'.'.join(loc) or 'request'}: {f.get('msg', 'invalid')}")
        return out


class ApiResponse:
    def __init__(self, status: int, data: Any, headers: dict):
        self.status = status
        self.data = data
        self.headers = headers


class ApiClient:
    def __init__(self, token: Optional[str] = None, base_url: Optional[str] = None,
                 timeout: Optional[float] = None):
        self.token = token
        self.base_url = (base_url or settings.API_BASE_URL).rstrip("/")
        self.timeout = timeout if timeout is not None else settings.API_TIMEOUT_SECONDS

    # -- core ------------------------------------------------------------------------------
    def request(self, method: str, path: str, *, params: Optional[dict] = None, json: Any = None,
                headers: Optional[dict] = None) -> ApiResponse:
        h = {"Accept": "application/json"}
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        if headers:
            h.update(headers)
        if params:
            params = {k: v for k, v in params.items() if v not in (None, "")}
        url = self.base_url + path
        try:
            r = requests.request(method, url, params=params, json=json, headers=h, timeout=self.timeout)
        except requests.Timeout:
            log.warning("backend timeout: %s %s", method, path)
            raise ApiError(0, "BACKEND_TIMEOUT",
                           "The Smart Krishok server did not answer in time. Check the result before retrying.")
        except requests.RequestException as e:
            log.warning("backend unreachable: %s %s (%s)", method, path, e.__class__.__name__)
            raise ApiError(0, "BACKEND_UNREACHABLE",
                           f"Cannot reach the Smart Krishok server at {self.base_url}. Is the backend running?")

        try:
            data = r.json() if r.content else None
        except ValueError:
            data = None

        if r.status_code >= 400:
            err = (data or {}).get("error") if isinstance(data, dict) else None
            if isinstance(err, dict):
                raise ApiError(r.status_code, err.get("code") or "ERROR",
                               err.get("message") or f"Request failed ({r.status_code})", err)
            detail = (data or {}).get("detail") if isinstance(data, dict) else None
            raise ApiError(r.status_code, "ERROR", str(detail or f"Request failed ({r.status_code})"))
        return ApiResponse(r.status_code, data, dict(r.headers))

    def get(self, path: str, **params) -> Any:
        return self.request("GET", path, params=params).data

    def post(self, path: str, json: Any = None, headers: Optional[dict] = None, params=None) -> Any:
        return self.request("POST", path, json=json, headers=headers, params=params).data

    def put(self, path: str, json: Any = None) -> Any:
        return self.request("PUT", path, json=json).data

    def patch(self, path: str, json: Any = None, params: Optional[dict] = None) -> Any:
        return self.request("PATCH", path, json=json, params=params).data

    # -- auth ------------------------------------------------------------------------------
    def login(self, username: str, password: str) -> dict:
        return self.post("/auth/login", {"username": username, "password": password})


def to_decimal(value: Any) -> Decimal:
    """Parse a money string from the API. Never goes through float."""
    if value is None or value == "":
        return Decimal("0.00")
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return Decimal("0.00")
