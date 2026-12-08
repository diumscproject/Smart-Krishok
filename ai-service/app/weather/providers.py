"""Forecast providers. Each returns a list of DayForecast for the next N days.

* OpenMeteoProvider     - api.open-meteo.com, free, no API key. Default.
* OpenWeatherMapProvider - api.openweathermap.org 5-day/3-hour forecast, needs OPENWEATHER_API_KEY.
* MockProvider          - canned scenarios for an offline demo. Clearly labelled as demo data.

BMD (Bangladesh Meteorological Department) publishes bulletins on its website but has no
public JSON forecast API we could call, so it is not a provider here. Its thresholds are
used in the rules (see rules.py).
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone

import httpx

BD_TZ = timezone(timedelta(hours=6))


class ProviderError(Exception):
    """The forecast could not be fetched or understood."""


@dataclass
class DayForecast:
    date: str               # YYYY-MM-DD, Bangladesh local date
    temp_max_c: float | None
    temp_min_c: float | None
    precip_mm: float | None
    wind_max_kmh: float | None
    gust_max_kmh: float | None
    thunderstorm: bool
    hail: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def _get(client: httpx.Client, url: str, params: dict) -> dict:
    try:
        r = client.get(url, params=params)
    except httpx.HTTPError as exc:
        raise ProviderError(f"forecast API unreachable: {type(exc).__name__}: {exc}") from exc
    if r.status_code != 200:
        raise ProviderError(f"forecast API returned HTTP {r.status_code}")
    try:
        return r.json()
    except ValueError as exc:
        raise ProviderError("forecast API returned invalid JSON") from exc


class OpenMeteoProvider:
    name = "open-meteo"
    URL = "https://api.open-meteo.com/v1/forecast"

    def __init__(self, client: httpx.Client):
        self.client = client

    def fetch(self, lat: float, lon: float, days: int) -> list[DayForecast]:
        data = _get(self.client, self.URL, {
            "latitude": lat, "longitude": lon, "forecast_days": days, "timezone": "Asia/Dhaka",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,"
                     "wind_speed_10m_max,wind_gusts_10m_max,weather_code",
        })
        return self.parse(data)

    @staticmethod
    def parse(data: dict) -> list[DayForecast]:
        try:
            d = data["daily"]
            out = []
            for i, day in enumerate(d["time"]):
                code = d.get("weather_code", [None] * len(d["time"]))[i]
                out.append(DayForecast(
                    date=day,
                    temp_max_c=d["temperature_2m_max"][i],
                    temp_min_c=d["temperature_2m_min"][i],
                    precip_mm=d["precipitation_sum"][i],
                    wind_max_kmh=d["wind_speed_10m_max"][i],
                    gust_max_kmh=d["wind_gusts_10m_max"][i],
                    thunderstorm=code is not None and code >= 95,  # WMO 95/96/99
                    hail=code in (96, 99),
                ))
            return out
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"unexpected Open-Meteo response: {exc}") from exc


class OpenWeatherMapProvider:
    name = "openweathermap"
    URL = "https://api.openweathermap.org/data/2.5/forecast"

    def __init__(self, client: httpx.Client, api_key: str):
        if not api_key:
            raise ProviderError("OPENWEATHER_API_KEY is not set")
        self.client = client
        self.api_key = api_key

    def fetch(self, lat: float, lon: float, days: int) -> list[DayForecast]:
        data = _get(self.client, self.URL, {"lat": lat, "lon": lon, "appid": self.api_key, "units": "metric"})
        return self.parse(data)[:days]

    @staticmethod
    def parse(data: dict) -> list[DayForecast]:
        """Aggregate 3-hourly slots into Bangladesh local days."""
        try:
            buckets: dict[str, list[dict]] = defaultdict(list)
            for slot in data["list"]:
                day = datetime.fromtimestamp(slot["dt"], BD_TZ).date().isoformat()
                buckets[day].append(slot)
            out = []
            for day in sorted(buckets):
                slots = buckets[day]
                temps_max = [s["main"]["temp_max"] for s in slots]
                temps_min = [s["main"]["temp_min"] for s in slots]
                rain = sum(s.get("rain", {}).get("3h", 0.0) for s in slots)
                wind = max(s["wind"]["speed"] for s in slots) * 3.6       # m/s -> km/h
                gust = max(s["wind"].get("gust", s["wind"]["speed"]) for s in slots) * 3.6
                ids = [w["id"] for s in slots for w in s.get("weather", [])]
                out.append(DayForecast(
                    date=day, temp_max_c=max(temps_max), temp_min_c=min(temps_min),
                    precip_mm=round(rain, 1), wind_max_kmh=round(wind, 1), gust_max_kmh=round(gust, 1),
                    thunderstorm=any(200 <= i < 300 for i in ids), hail=any(i == 906 for i in ids),
                ))
            return out
        except (KeyError, TypeError, ValueError) as exc:
            raise ProviderError(f"unexpected OpenWeatherMap response: {exc}") from exc


def _day(offset: int, **kw) -> DayForecast:
    base = dict(temp_max_c=31.0, temp_min_c=22.0, precip_mm=2.0, wind_max_kmh=12.0,
                gust_max_kmh=20.0, thunderstorm=False, hail=False)
    base.update(kw)
    d = (datetime.now(BD_TZ).date() + timedelta(days=offset)).isoformat()
    return DayForecast(date=d, **base)


SCENARIOS = {
    "calm": lambda: [_day(0), _day(1), _day(2)],
    "heavy_rain": lambda: [_day(0, precip_mm=12), _day(1, precip_mm=65, gust_max_kmh=35), _day(2, precip_mm=95)],
    "heatwave": lambda: [_day(0, temp_max_c=37.2, precip_mm=0), _day(1, temp_max_c=39.1, precip_mm=0),
                         _day(2, temp_max_c=41.3, precip_mm=0)],
    "storm": lambda: [_day(0, gust_max_kmh=48, thunderstorm=True, precip_mm=18),
                      _day(1, gust_max_kmh=75, wind_max_kmh=50, thunderstorm=True, precip_mm=30, hail=True),
                      _day(2)],
    "mixed": lambda: [_day(0, temp_max_c=38.4, precip_mm=0), _day(1, precip_mm=52, gust_max_kmh=66, thunderstorm=True),
                      _day(2)],
}


class MockProvider:
    name = "demo (canned data, not a real forecast)"

    def __init__(self, scenario: str = "mixed"):
        if scenario not in SCENARIOS:
            raise ProviderError(f"unknown demo scenario '{scenario}', choose from {sorted(SCENARIOS)}")
        self.scenario = scenario

    def fetch(self, lat: float, lon: float, days: int) -> list[DayForecast]:
        return SCENARIOS[self.scenario]()[:days]


def today_bd() -> date:
    return datetime.now(BD_TZ).date()
