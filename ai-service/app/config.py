"""Settings, all from environment variables (see .env.example). No secrets in code."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]


def _f(name: str, default: float) -> float:
    return float(os.getenv(name, default))


@dataclass(frozen=True)
class WeatherThresholds:
    # Rain, mm in one day. BMD scale: 23-43 moderately heavy, 44-88 heavy, >=89 very heavy.
    rain_advisory_mm: float = field(default_factory=lambda: _f("RAIN_ADVISORY_MM", 23))
    rain_warning_mm: float = field(default_factory=lambda: _f("RAIN_WARNING_MM", 44))
    rain_severe_mm: float = field(default_factory=lambda: _f("RAIN_SEVERE_MM", 89))
    # Heat, daily max °C. BMD heatwave: 36-37.9 mild, 38-39.9 moderate, >=40 severe.
    heat_advisory_c: float = field(default_factory=lambda: _f("HEAT_ADVISORY_C", 36))
    heat_warning_c: float = field(default_factory=lambda: _f("HEAT_WARNING_C", 38))
    heat_severe_c: float = field(default_factory=lambda: _f("HEAT_SEVERE_C", 40))
    # Storm, max wind gust km/h. ~40 strong wind (nor'wester squall), 62 gale, 89 storm.
    wind_advisory_kmh: float = field(default_factory=lambda: _f("WIND_ADVISORY_KMH", 40))
    wind_warning_kmh: float = field(default_factory=lambda: _f("WIND_WARNING_KMH", 62))
    wind_severe_kmh: float = field(default_factory=lambda: _f("WIND_SEVERE_KMH", 89))


@dataclass(frozen=True)
class Settings:
    model_path: Path = field(default_factory=lambda: Path(os.getenv("MODEL_PATH", BASE_DIR / "model" / "disease_model.tflite")))
    labels_path: Path = field(default_factory=lambda: Path(os.getenv("LABELS_PATH", BASE_DIR / "model" / "labels.json")))
    metrics_path: Path = field(default_factory=lambda: Path(os.getenv("METRICS_PATH", BASE_DIR / "model" / "metrics.json")))
    low_confidence: float = field(default_factory=lambda: _f("LOW_CONFIDENCE_THRESHOLD", 0.6))
    max_upload_bytes: int = field(default_factory=lambda: int(os.getenv("MAX_UPLOAD_BYTES", 8 * 1024 * 1024)))

    # Backend integration (optional). Empty BACKEND_URL = stand-alone mode.
    backend_url: str = field(default_factory=lambda: os.getenv("BACKEND_URL", "").rstrip("/"))
    service_api_key: str = field(default_factory=lambda: os.getenv("SERVICE_API_KEY", ""))
    backend_timeout_s: float = field(default_factory=lambda: _f("BACKEND_TIMEOUT_SECONDS", 8))
    model_version: str = field(default_factory=lambda: os.getenv("MODEL_VERSION", "mobilenetv2-krishok-v1"))
    # Periodic weather SMS job: 0 = off (trigger it with POST /weather/run-zone-alerts).
    weather_job_interval_min: float = field(default_factory=lambda: _f("WEATHER_JOB_INTERVAL_MINUTES", 0))

    # openmeteo (free, no key) | openweathermap (needs OPENWEATHER_API_KEY) | mock (canned demo data)
    weather_provider: str = field(default_factory=lambda: os.getenv("WEATHER_PROVIDER", "openmeteo").lower())
    openweather_api_key: str = field(default_factory=lambda: os.getenv("OPENWEATHER_API_KEY", ""))
    weather_timeout_s: float = field(default_factory=lambda: _f("WEATHER_TIMEOUT_SECONDS", 6))
    weather_cache_ttl_s: float = field(default_factory=lambda: _f("WEATHER_CACHE_TTL_SECONDS", 1800))
    weather_stale_max_s: float = field(default_factory=lambda: _f("WEATHER_STALE_MAX_SECONDS", 6 * 3600))
    forecast_days: int = field(default_factory=lambda: int(os.getenv("FORECAST_DAYS", 3)))
    thresholds: WeatherThresholds = field(default_factory=WeatherThresholds)


def get_settings() -> Settings:
    return Settings()
