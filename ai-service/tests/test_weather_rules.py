"""Rules must fire exactly at the thresholds (>=), not one step later or earlier."""
import pytest

from app.config import WeatherThresholds
from app.weather.providers import DayForecast
from app.weather.rules import evaluate, evaluate_day, sms_text

T = WeatherThresholds()


def day(**kw):
    base = dict(date="2026-12-09", temp_max_c=30.0, temp_min_c=20.0, precip_mm=0.0,
                wind_max_kmh=10.0, gust_max_kmh=15.0, thunderstorm=False, hail=False)
    base.update(kw)
    return DayForecast(**base)


def only(alerts, kind):
    found = [a for a in alerts if a.type == kind]
    assert len(found) <= 1
    return found[0] if found else None


def test_calm_day_has_no_alerts():
    assert evaluate_day(day(), T) == []


@pytest.mark.parametrize("mm,expected", [
    (22.9, None), (23.0, "advisory"), (43.9, "advisory"), (44.0, "warning"),
    (88.9, "warning"), (89.0, "severe"), (150.0, "severe"),
])
def test_rain_thresholds(mm, expected):
    a = only(evaluate_day(day(precip_mm=mm), T), "rain")
    assert (a.severity if a else None) == expected


@pytest.mark.parametrize("c,expected", [
    (35.9, None), (36.0, "advisory"), (37.9, "advisory"), (38.0, "warning"),
    (39.9, "warning"), (40.0, "severe"), (43.0, "severe"),
])
def test_heat_thresholds(c, expected):
    a = only(evaluate_day(day(temp_max_c=c), T), "heat")
    assert (a.severity if a else None) == expected


@pytest.mark.parametrize("gust,expected", [
    (39.9, None), (40.0, "advisory"), (61.9, "advisory"), (62.0, "warning"),
    (88.9, "warning"), (89.0, "severe"),
])
def test_storm_wind_thresholds(gust, expected):
    a = only(evaluate_day(day(gust_max_kmh=gust), T), "storm")
    assert (a.severity if a else None) == expected


def test_thunderstorm_alone_is_advisory():
    assert only(evaluate_day(day(thunderstorm=True), T), "storm").severity == "advisory"


def test_hail_lifts_to_warning():
    assert only(evaluate_day(day(thunderstorm=True, hail=True), T), "storm").severity == "warning"


def test_thunder_does_not_lower_a_severe_wind():
    assert only(evaluate_day(day(gust_max_kmh=95, thunderstorm=True), T), "storm").severity == "severe"


def test_missing_values_do_not_crash_or_fire():
    d = day(temp_max_c=None, precip_mm=None, gust_max_kmh=None)
    assert evaluate_day(d, T) == []


def test_alert_carries_value_and_threshold():
    a = only(evaluate_day(day(precip_mm=50), T), "rain")
    assert a.value == 50 and a.threshold == 44 and a.unit == "mm"
    assert "50 mm" in a.message_en and a.message_bn


def test_sorted_most_severe_first():
    alerts = evaluate([day(date="2026-12-09", temp_max_c=36.5), day(date="2026-12-10", precip_mm=95)], T)
    assert [a.severity for a in alerts] == ["severe", "advisory"]


def test_thresholds_from_env(monkeypatch):
    monkeypatch.setenv("RAIN_WARNING_MM", "30")
    t = WeatherThresholds()
    assert only(evaluate_day(day(precip_mm=31), t), "rain").severity == "warning"


def test_sms_text():
    assert sms_text([], "Rajshahi") is None
    alerts = evaluate([day(precip_mm=60)], T)
    bn = sms_text(alerts, "Rajshahi")
    en = sms_text(alerts, "Rajshahi", lang="en")
    assert "Rajshahi" in bn and "ভারী বৃষ্টি" in bn
    assert en.startswith("Smart Krishok weather alert for Rajshahi") and "Heavy rain" in en
