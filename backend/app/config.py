"""Runtime settings, all overridable by environment variables."""
import os


def _bool(name: str, default: str) -> bool:
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "on")


class Settings:
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./smartkrishok.db")
    cbs_url: str = os.getenv("CBS_URL", "http://localhost:8001")
    cbs_api_key: str = os.getenv("CBS_API_KEY", "")
    cbs_timeout_seconds: float = float(os.getenv("CBS_TIMEOUT_SECONDS", "5"))
    jwt_secret: str = os.getenv("JWT_SECRET", "dev-only-change-me-smart-krishok-secret")
    jwt_expire_minutes: int = int(os.getenv("JWT_EXPIRE_MINUTES", "720"))
    # Debug endpoints expose the SMS outbox (incl. OTPs). Demo only.
    debug_endpoints: bool = _bool("DEBUG_ENDPOINTS", "true")
    otp_ttl_seconds: int = int(os.getenv("OTP_TTL_SECONDS", "180"))
    otp_max_attempts: int = int(os.getenv("OTP_MAX_ATTEMPTS", "3"))
    otp_length: int = int(os.getenv("OTP_LENGTH", "6"))
    # Key the AI service uses to call the backend (X-Service-Key header).
    service_api_key: str = os.getenv("SERVICE_API_KEY", "dev-ai-service-key")
    # Background reconciliation of unknown CBS results. 0 disables the loop.
    reconcile_interval_seconds: int = int(os.getenv("RECONCILE_INTERVAL_SECONDS", "30"))
    sms_gateway: str = os.getenv("SMS_GATEWAY", "console")
    currency: str = "BDT"


settings = Settings()
