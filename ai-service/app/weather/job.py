"""Weather SMS job: for every zone the backend knows, fetch the forecast, apply the rules,
and ask the backend to SMS the zone's farmers (feature phones included) when there is an
alert. The same alert (zone, date, type, severity) is never sent twice by this process.
"""
from __future__ import annotations

import logging
import threading

from ..backend_client import BackendClient, BackendError
from .service import WeatherService

log = logging.getLogger("ai-service.weather-job")


class WeatherJob:
    def __init__(self, weather: WeatherService, backend: BackendClient):
        self.weather = weather
        self.backend = backend
        self._sent: set[tuple] = set()
        self._lock = threading.Lock()

    def run(self, demo_scenario: str | None = None, dry_run: bool = False, lang: str = "bn") -> dict:
        zones = self.backend.zones()  # BackendError propagates: nothing to do without zones
        results = []
        for z in zones:
            lat, lon = z.get("latitude"), z.get("longitude")
            entry = {"zone_id": z["id"], "zone": z.get("name"), "sent": False}
            if lat is None or lon is None:
                entry["skipped"] = "zone has no coordinates"
                results.append(entry)
                continue
            res = self.weather.alerts(lat, lon, zone=z.get("name"), demo_scenario=demo_scenario, lang=lang)
            entry.update(status=res["status"], alerts=len(res["alerts"]), sms_text=res["sms_text"])
            keys = {(z["id"], a["date"], a["type"], a["severity"]) for a in res["alerts"]}
            with self._lock:
                new = keys - self._sent
            if not res["sms_text"] or not new:
                entry["skipped"] = "no alerts" if not res["alerts"] else "already sent"
                results.append(entry)
                continue
            if dry_run:
                entry["skipped"] = "dry run"
                results.append(entry)
                continue
            try:
                out = self.backend.broadcast(z["id"], res["sms_text"])
                entry.update(sent=True, recipients=out.get("recipients"))
                with self._lock:
                    self._sent |= keys
            except BackendError as exc:
                entry["error"] = str(exc)
                log.warning("broadcast failed for zone %s: %s", z["id"], exc)
            results.append(entry)
        return {"zones": len(zones), "sent": sum(r["sent"] for r in results), "results": results}
