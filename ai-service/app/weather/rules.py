"""Threshold rules over a forecast. This is plain rules, not a trained model.

Each day of the forecast is checked for three risks. The highest level reached is
reported (one alert per risk per day):

  rain   daily precipitation (mm)        advisory / warning / severe
  heat   daily maximum temperature (°C)  advisory / warning / severe
  storm  maximum wind gust (km/h), plus thunderstorm / hail flags from the provider

Default thresholds follow Bangladesh Meteorological Department (BMD) categories and
can be changed with environment variables (see app/config.py).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

from ..config import WeatherThresholds
from .providers import DayForecast

SEVERITY_RANK = {"advisory": 1, "warning": 2, "severe": 3}


@dataclass
class Alert:
    type: str          # rain | heat | storm
    severity: str      # advisory | warning | severe
    date: str
    value: float | None
    threshold: float | None
    unit: str
    message_en: str
    message_bn: str
    advice_en: str

    def to_dict(self) -> dict:
        return asdict(self)


def _level(value: float | None, advisory: float, warning: float, severe: float) -> tuple[str | None, float | None]:
    if value is None:
        return None, None
    if value >= severe:
        return "severe", severe
    if value >= warning:
        return "warning", warning
    if value >= advisory:
        return "advisory", advisory
    return None, None


RAIN_TEXT = {
    "advisory": ("Moderately heavy rain expected", "মাঝারি ভারী বৃষ্টির সম্ভাবনা"),
    "warning": ("Heavy rain expected", "ভারী বৃষ্টির সম্ভাবনা"),
    "severe": ("Very heavy rain expected, flooding risk", "অতি ভারী বৃষ্টি, বন্যার ঝুঁকি"),
}
HEAT_TEXT = {
    "advisory": ("Mild heatwave", "মৃদু তাপপ্রবাহ"),
    "warning": ("Moderate heatwave", "মাঝারি তাপপ্রবাহ"),
    "severe": ("Severe heatwave", "তীব্র তাপপ্রবাহ"),
}
STORM_TEXT = {
    "advisory": ("Strong wind or thunderstorm likely", "দমকা হাওয়া বা বজ্রঝড়ের সম্ভাবনা"),
    "warning": ("Gale-force storm likely", "ঝড়ো হাওয়ার সতর্কতা"),
    "severe": ("Severe storm likely", "তীব্র ঝড়ের সতর্কতা"),
}
ADVICE = {
    "rain": "Clear field drains, delay fertiliser and pesticide spraying, harvest ripe crops early.",
    "heat": "Irrigate in the early morning or evening, mulch the soil, avoid field work at midday.",
    "storm": "Harvest mature crops, stake tall plants, keep livestock and people indoors during lightning.",
}


def evaluate_day(day: DayForecast, t: WeatherThresholds) -> list[Alert]:
    alerts: list[Alert] = []

    lvl, thr = _level(day.precip_mm, t.rain_advisory_mm, t.rain_warning_mm, t.rain_severe_mm)
    if lvl:
        en, bn = RAIN_TEXT[lvl]
        alerts.append(Alert("rain", lvl, day.date, day.precip_mm, thr, "mm",
                            f"{en}: {day.precip_mm:.0f} mm on {day.date}",
                            f"{bn}: {day.date} তারিখে {day.precip_mm:.0f} মিমি", ADVICE["rain"]))

    lvl, thr = _level(day.temp_max_c, t.heat_advisory_c, t.heat_warning_c, t.heat_severe_c)
    if lvl:
        en, bn = HEAT_TEXT[lvl]
        alerts.append(Alert("heat", lvl, day.date, day.temp_max_c, thr, "°C",
                            f"{en}: up to {day.temp_max_c:.1f}°C on {day.date}",
                            f"{bn}: {day.date} তারিখে সর্বোচ্চ {day.temp_max_c:.1f}°সে", ADVICE["heat"]))

    lvl, thr = _level(day.gust_max_kmh, t.wind_advisory_kmh, t.wind_warning_kmh, t.wind_severe_kmh)
    # A thunderstorm forecast is at least an advisory; hail lifts it to at least a warning.
    floor = "warning" if day.hail else ("advisory" if day.thunderstorm else None)
    if floor and (lvl is None or SEVERITY_RANK[floor] > SEVERITY_RANK[lvl]):
        lvl, thr = floor, None
    if lvl:
        en, bn = STORM_TEXT[lvl]
        extra = " with hail" if day.hail else (" with thunderstorm" if day.thunderstorm else "")
        gust = f", gusts {day.gust_max_kmh:.0f} km/h" if day.gust_max_kmh is not None else ""
        alerts.append(Alert("storm", lvl, day.date, day.gust_max_kmh, thr, "km/h",
                            f"{en}{extra}{gust} on {day.date}",
                            f"{bn}: {day.date}" + (f", দমকা {day.gust_max_kmh:.0f} কিমি/ঘণ্টা" if day.gust_max_kmh is not None else ""),
                            ADVICE["storm"]))
    return alerts


def evaluate(days: list[DayForecast], t: WeatherThresholds) -> list[Alert]:
    alerts = [a for d in days for a in evaluate_day(d, t)]
    return sorted(alerts, key=lambda a: (-SEVERITY_RANK[a.severity], a.date, a.type))


def sms_text(alerts: list[Alert], zone: str | None, lang: str = "bn", limit: int = 3) -> str | None:
    """Short SMS body for a feature phone. None when there is nothing to send."""
    if not alerts:
        return None
    top = alerts[:limit]
    if lang == "en":
        head = f"Smart Krishok weather alert{' for ' + zone if zone else ''}:"
        body = "; ".join(a.message_en for a in top)
    else:
        head = f"স্মার্ট কৃষক আবহাওয়া সতর্কতা{' (' + zone + ')' if zone else ''}:"
        body = "; ".join(a.message_bn for a in top)
    return f"{head} {body}"
