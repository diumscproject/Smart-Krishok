"""Fetch forecast -> apply rules -> alerts. With a short cache and a stale fallback.

If the provider is down we serve the last good forecast for that place (marked stale)
for up to WEATHER_STALE_MAX_SECONDS; after that we say plainly that it is unavailable.
We never invent a forecast.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone

import httpx

from ..config import Settings
from . import rules
from .providers import (DayForecast, MockProvider, OpenMeteoProvider, OpenWeatherMapProvider,
                        ProviderError)

log = logging.getLogger("ai-service.weather")


class WeatherService:
    def __init__(self, settings: Settings, client: httpx.Client | None = None):
        self.s = settings
        self.client = client or httpx.Client(timeout=settings.weather_timeout_s)
        self._cache: dict[tuple, tuple[float, list[DayForecast], str]] = {}
        self._lock = threading.Lock()

    def _provider(self, demo_scenario: str | None):
        if demo_scenario:
            return MockProvider(demo_scenario)
        p = self.s.weather_provider
        if p == "openmeteo":
            return OpenMeteoProvider(self.client)
        if p == "openweathermap":
            return OpenWeatherMapProvider(self.client, self.s.openweather_api_key)
        if p == "mock":
            return MockProvider("mixed")
        raise ProviderError(f"unknown WEATHER_PROVIDER '{p}'")

    def alerts(self, lat: float, lon: float, zone: str | None = None, days: int | None = None,
               demo_scenario: str | None = None, lang: str = "bn") -> dict:
        days = days or self.s.forecast_days
        now = time.time()
        status, error = "ok", None
        try:
            provider = self._provider(demo_scenario)
            source = provider.name
        except ProviderError as exc:
            if demo_scenario:  # bad scenario name is a client error, not an outage
                raise ValueError(str(exc)) from exc
            provider, source = None, self.s.weather_provider
            error = str(exc)
        key = (round(lat, 2), round(lon, 2), days, demo_scenario)
        forecast: list[DayForecast] | None = None
        fetched_at = now

        with self._lock:
            cached = self._cache.get(key)
        if cached and now - cached[0] < self.s.weather_cache_ttl_s and not demo_scenario:
            fetched_at, forecast, source = cached
        elif provider is not None:
            try:
                forecast = provider.fetch(lat, lon, days)
                if not demo_scenario:
                    with self._lock:
                        self._cache[key] = (now, forecast, source)
            except ProviderError as exc:
                error = str(exc)
                log.warning("weather provider failed: %s", exc)

        if forecast is None:
            if cached and now - cached[0] < self.s.weather_stale_max_s:
                fetched_at, forecast, source = cached
                status = "stale"
            else:
                return {
                    "status": "unavailable", "zone": zone, "lat": lat, "lon": lon, "source": source,
                    "error": error, "alerts": [], "forecast": [], "sms_text": None,
                    "note": "Forecast could not be fetched. No alerts are generated without data; retry later.",
                }

        alerts = rules.evaluate(forecast, self.s.thresholds)
        return {
            "status": status,
            "zone": zone, "lat": lat, "lon": lon,
            "source": source,
            "fetched_at": datetime.fromtimestamp(fetched_at, timezone.utc).isoformat(timespec="seconds"),
            "error": error,
            "method": "threshold rules over a live forecast (not a prediction model)",
            "forecast": [d.to_dict() for d in forecast],
            "alerts": [a.to_dict() for a in alerts],
            "highest_severity": alerts[0].severity if alerts else None,
            "sms_text": rules.sms_text(alerts, zone, lang),
        }
