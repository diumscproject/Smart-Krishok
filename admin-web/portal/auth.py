"""Login state and role checks.

The backend issues the JWT; the portal only keeps it in the (signed) session and sends it
back. Roles come from the backend's login response. Farmers are refused here: they use the
farmer app.
"""
from __future__ import annotations

from functools import wraps

from django.contrib import messages
from django.shortcuts import redirect, render

from .api import ApiClient, ApiError

SESSION_KEY = "sk_auth"
PORTAL_ROLES = ("admin", "dealer")


def current_user(request) -> dict | None:
    return request.session.get(SESSION_KEY)


def client_for(request) -> ApiClient:
    user = current_user(request) or {}
    return ApiClient(token=user.get("token"))


def store_login(request, data: dict) -> None:
    request.session.cycle_key()
    request.session[SESSION_KEY] = {
        "token": data["access_token"],
        "role": data["role"],
        "user_id": data.get("user_id"),
        "dealer_id": data.get("dealer_id"),
        "full_name": data.get("full_name") or "",
    }


def clear_login(request) -> None:
    request.session.flush()


def role_required(role: str):
    """Allow only a logged-in user with ``role``. Also turns API failures into clean pages:
    401 → back to login, network failure or other error → an error page with the message."""

    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            user = current_user(request)
            if not user:
                return redirect(f"/login/?next={request.path}")
            if user.get("role") != role:
                return render(request, "portal/error.html", {
                    "title": "Not allowed",
                    "message": f"This page is for {role} users. You are logged in as {user.get('role')}.",
                }, status=403)
            request.api = client_for(request)
            try:
                return view(request, *args, **kwargs)
            except ApiError as e:
                if e.is_auth:
                    clear_login(request)
                    messages.warning(request, "Your session has expired. Please log in again.")
                    return redirect("/login/")
                return render(request, "portal/error.html", {
                    "title": "Server unreachable" if e.is_network else "Request failed",
                    "message": e.message, "code": e.code,
                }, status=502 if e.is_network else (e.status if 400 <= e.status < 600 else 500))

        return wrapper

    return decorator


admin_required = role_required("admin")
dealer_required = role_required("dealer")
