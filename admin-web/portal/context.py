from django.conf import settings

from .auth import current_user


def portal_context(request):
    return {
        "sk_user": current_user(request),
        "api_base_url": settings.API_BASE_URL,
        "demo_show_otp": settings.DEMO_SHOW_OTP,
    }
