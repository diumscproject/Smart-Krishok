"""Provider parsing, and what happens when the forecast API is slow, down or broken."""
import json

import httpx
import pytest

from app.config import Settings
from app.weather.providers import OpenMeteoProvider, OpenWeatherMapProvider, ProviderError
from app.weather.service import WeatherService


def test_parse_openmeteo(openmeteo_json):
    days = OpenMeteoProvider.parse(openmeteo_json)
    assert [d.date for d in days] == ["2026-12-08", "2026-12-09", "2026-12-10"]
    assert days[2].precip_mm == 47.9 and days[2].gust_max_kmh == 64.8
    assert days[2].thunderstorm and not days[0].thunderstorm


def test_parse_owm_aggregates_3h_slots_into_local_days(owm_json):
    days = OpenWeatherMapProvider.parse(owm_json)
    assert [d.date for d in days] == ["2026-12-08", "2026-12-09"]
    d2 = days[1]
    assert d2.precip_mm == 48.0              # 8 slots x 6 mm
    assert d2.temp_max_c == 39.2
    assert d2.gust_max_kmh == 72.0           # 20 m/s -> 72 km/h
    assert d2.thunderstorm and not days[0].thunderstorm


def test_malformed_response_is_provider_error():
    with pytest.raises(ProviderError):
        OpenMeteoProvider.parse({"daily": {"time": ["2026-12-08"]}})
    with pytest.raises(ProviderError):
        OpenWeatherMapProvider.parse({"nope": 1})


def svc(handler, monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, str(v))
    return WeatherService(Settings(), client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_live_path_with_mocked_http(openmeteo_json, monkeypatch):
    seen = {}

    def handler(req):
        seen.update(dict(req.url.params))
        return httpx.Response(200, json=openmeteo_json)

    res = svc(handler, monkeypatch).alerts(23.81, 90.41, zone="Dhaka")
    assert seen["latitude"] == "23.81" and seen["timezone"] == "Asia/Dhaka"
    assert res["status"] == "ok" and res["source"] == "open-meteo"
    kinds = {(a["type"], a["severity"]) for a in res["alerts"]}
    assert kinds == {("heat", "warning"), ("rain", "warning"), ("storm", "warning")}
    assert res["sms_text"] and "Dhaka" in res["sms_text"]
    assert "not a prediction model" in res["method"]


def test_unreachable_api_degrades_gracefully(monkeypatch):
    def handler(req):
        raise httpx.ConnectError("no route to host")

    res = svc(handler, monkeypatch).alerts(23.8, 90.4, zone="Dhaka")
    assert res["status"] == "unavailable"
    assert res["alerts"] == [] and res["sms_text"] is None
    assert "unreachable" in res["error"]


def test_timeout_degrades_gracefully(monkeypatch):
    def handler(req):
        raise httpx.ReadTimeout("slow")

    assert svc(handler, monkeypatch).alerts(23.8, 90.4)["status"] == "unavailable"


def test_http_500_and_bad_json_degrade_gracefully(monkeypatch):
    assert svc(lambda r: httpx.Response(500), monkeypatch).alerts(23.8, 90.4)["status"] == "unavailable"
    bad = svc(lambda r: httpx.Response(200, content=b"<html>"), monkeypatch).alerts(23.8, 90.4)
    assert bad["status"] == "unavailable" and "invalid JSON" in bad["error"]


def test_serves_stale_cache_when_api_goes_down(openmeteo_json, monkeypatch):
    state = {"up": True}

    def handler(req):
        if state["up"]:
            return httpx.Response(200, json=openmeteo_json)
        raise httpx.ConnectError("down")

    s = svc(handler, monkeypatch, WEATHER_CACHE_TTL_SECONDS=0)
    first = s.alerts(23.8, 90.4)
    state["up"] = False
    second = s.alerts(23.8, 90.4)
    assert first["status"] == "ok"
    assert second["status"] == "stale" and second["alerts"] == first["alerts"]
    assert second["error"]


def test_stale_cache_expires(openmeteo_json, monkeypatch):
    state = {"up": True}

    def handler(req):
        if state["up"]:
            return httpx.Response(200, json=openmeteo_json)
        raise httpx.ConnectError("down")

    s = svc(handler, monkeypatch, WEATHER_CACHE_TTL_SECONDS=0, WEATHER_STALE_MAX_SECONDS=0)
    s.alerts(23.8, 90.4)
    state["up"] = False
    assert s.alerts(23.8, 90.4)["status"] == "unavailable"


def test_cache_hit_avoids_second_call(openmeteo_json, monkeypatch):
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(200, json=openmeteo_json)

    s = svc(handler, monkeypatch)
    s.alerts(23.8, 90.4)
    s.alerts(23.8, 90.4)
    assert len(calls) == 1


def test_openweathermap_without_key_is_unavailable_not_a_crash(monkeypatch):
    res = svc(lambda r: httpx.Response(200), monkeypatch, WEATHER_PROVIDER="openweathermap",
              OPENWEATHER_API_KEY="").alerts(23.8, 90.4)
    assert res["status"] == "unavailable" and "OPENWEATHER_API_KEY" in res["error"]


def test_openweathermap_live_path(owm_json, monkeypatch):
    seen = {}

    def handler(req):
        seen.update(dict(req.url.params))
        return httpx.Response(200, json=owm_json)

    res = svc(handler, monkeypatch, WEATHER_PROVIDER="openweathermap", OPENWEATHER_API_KEY="k").alerts(23.8, 90.4)
    assert seen["appid"] == "k" and seen["units"] == "metric"
    assert res["status"] == "ok" and {a["type"] for a in res["alerts"]} == {"rain", "heat", "storm"}


def test_demo_scenarios(monkeypatch):
    def handler(req):
        raise AssertionError("demo data must not call the network")

    s = svc(handler, monkeypatch)
    assert s.alerts(23.8, 90.4, demo_scenario="calm")["alerts"] == []
    storm = s.alerts(23.8, 90.4, demo_scenario="storm")
    assert storm["alerts"][0]["type"] == "storm" and storm["alerts"][0]["severity"] == "warning"
    assert "demo" in storm["source"]
    with pytest.raises(ValueError):
        s.alerts(23.8, 90.4, demo_scenario="tsunami")
