from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods, require_POST

from .api import ApiClient, ApiError
from .auth import PORTAL_ROLES, clear_login, current_user, store_login


def home(request):
    user = current_user(request)
    if not user:
        return redirect("/login/")
    return redirect("/admin/" if user["role"] == "admin" else "/dealer/")


@require_http_methods(["GET", "POST"])
def login_view(request):
    nxt = request.GET.get("next") or request.POST.get("next") or ""
    ctx = {"next": nxt, "username": ""}
    if request.method == "POST":
        username = (request.POST.get("username") or "").strip()
        password = request.POST.get("password") or ""
        ctx["username"] = username
        if not username or not password:
            ctx["error"] = "Enter your username (phone number for dealers) and password."
            return render(request, "portal/login.html", ctx, status=400)
        try:
            data = ApiClient().login(username, password)
        except ApiError as e:
            ctx["error"] = e.message
            return render(request, "portal/login.html", ctx, status=401 if e.is_auth else 400)
        if data.get("role") not in PORTAL_ROLES:
            ctx["error"] = "Farmers use the Smart Krishok farmer app. This portal is for administrators and dealers."
            return render(request, "portal/login.html", ctx, status=403)
        store_login(request, data)
        messages.success(request, f"Welcome, {data.get('full_name') or username}.")
        target = "/admin/" if data["role"] == "admin" else "/dealer/"
        if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}) \
                and nxt.startswith(target):
            target = nxt
        return redirect(target)
    return render(request, "portal/login.html", ctx)


@require_POST
def logout_view(request):
    clear_login(request)
    messages.info(request, "You have logged out.")
    return redirect("/login/")


def healthz(request):
    """Liveness of the portal itself, plus whether it can reach the backend."""
    try:
        backend = ApiClient(timeout=3).get("/health")
        ok = True
    except ApiError as e:
        backend, ok = {"error": e.code}, False
    return JsonResponse({"status": "ok", "backend_reachable": ok, "backend": backend})


def demo_phone(request):
    """DEMO ONLY: what a krishok's feature phone would show (the backend's SMS outbox).

    There is no real SMS gateway in the demo. This page reads GET /debug/sms so the presenter
    can show the OTP and the SMS receipt arriving on the farmer's phone. Hidden unless
    DEMO_SHOW_OTP=true, and only for logged-in portal users."""
    from django.conf import settings
    from django.http import Http404

    if not settings.DEMO_SHOW_OTP:
        raise Http404("Demo helper disabled")
    user = current_user(request)
    if not user:
        return redirect(f"/login/?next={request.path}")
    phone = (request.GET.get("phone") or "").strip()
    sms, error = [], None
    if phone:
        try:
            sms = ApiClient(token=user["token"]).get("/debug/sms", phone=phone, limit=15)
        except ApiError as e:
            error = e.message if e.status != 404 else ("Debug endpoints are off on the backend "
                                                       "(DEBUG_ENDPOINTS=false).")
    return render(request, "portal/demo_phone.html", {"phone": phone, "sms": sms, "error": error})
