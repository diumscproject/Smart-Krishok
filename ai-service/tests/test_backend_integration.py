"""AI service <-> backend: diagnosis forwarding and the weather SMS job, with the backend mocked."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.backend_client import BackendClient
from app.config import Settings
from app.main import app
from app.weather.job import WeatherJob
from app.weather.service import WeatherService
from tests.test_api import MANIFEST, ROOT

CONFIDENT = next(n for n, m in MANIFEST.items()
                 if m["true_label"] == m["model_prediction"] and m["confidence"] >= 0.9
                 and not m["true_label"].endswith("healthy"))

BACKEND_DIAG = {"diagnosis_id": 7, "disease_code": "X", "display_name": "X", "crop": "x", "is_healthy": False,
                "confidence": 0.9, "remedy": "spray", "remedy_bn": None, "note": None,
                "recommended_products": [{"product_id": 1, "sku": "PST-MANC", "name": "Mancozeb", "dealers": []}]}


class FakeBackend:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def __call__(self, req: httpx.Request):
        body = json.loads(req.content) if req.content else None
        self.calls.append((req.method, req.url.path, dict(req.headers), body))
        if self.fail:
            raise httpx.ConnectError("backend down")
        if req.url.path == "/ai/diagnoses":
            return httpx.Response(200, json={**BACKEND_DIAG, "disease_code": body["disease_code"]})
        if req.url.path == "/ai/zones":
            return httpx.Response(200, json=[
                {"id": 1, "code": "DHK-SAV", "name": "Savar", "district": "Dhaka", "division": "Dhaka",
                 "latitude": 23.86, "longitude": 90.27},
                {"id": 2, "code": "NOCOORD", "name": "Nowhere", "district": "x", "division": "x",
                 "latitude": None, "longitude": None}])
        if req.url.path == "/ai/broadcast":
            return httpx.Response(200, json={"zone_id": body["zone_id"], "recipients": 5})
        return httpx.Response(404)


@pytest.fixture
def wired(monkeypatch):
    monkeypatch.setenv("BACKEND_URL", "http://backend:8000")
    monkeypatch.setenv("SERVICE_API_KEY", "svc-key")
    fake = FakeBackend()
    with TestClient(app) as c:
        app.state.backend.client = httpx.Client(transport=httpx.MockTransport(fake))
        yield c, fake


def post_sample(c, name, **kw):
    with (ROOT / "samples" / name).open("rb") as f:
        return c.post("/disease/predict", files={"image": (name, f, "image/jpeg")}, **kw)


def test_farmer_token_is_forwarded_and_products_returned(wired):
    c, fake = wired
    r = post_sample(c, CONFIDENT, headers={"Authorization": "Bearer farmer-jwt"}, data={"notify_sms": "true"})
    body = r.json()
    assert r.status_code == 200 and body["backend_error"] is None
    method, path, headers, sent = fake.calls[-1]
    assert (method, path) == ("POST", "/ai/diagnoses")
    assert headers["authorization"] == "Bearer farmer-jwt" and "x-service-key" not in headers
    assert sent["disease_code"] == body["disease_code"] and sent["notify_sms"] is True
    assert body["backend"]["recommended_products"][0]["sku"] == "PST-MANC"


def test_service_key_used_with_farmer_id(wired):
    c, fake = wired
    post_sample(c, CONFIDENT, data={"farmer_id": "3"})
    _, _, headers, sent = fake.calls[-1]
    assert headers["x-service-key"] == "svc-key" and sent["farmer_id"] == 3


def test_no_farmer_means_no_backend_call(wired):
    c, fake = wired
    body = post_sample(c, CONFIDENT).json()
    assert fake.calls == [] and body["backend"] is None and body["backend_error"] is None


def test_backend_down_still_returns_diagnosis(wired):
    c, fake = wired
    fake.fail = True
    r = post_sample(c, CONFIDENT, headers={"Authorization": "Bearer t"})
    assert r.status_code == 200
    assert r.json()["label"] and r.json()["backend"] is None and "unreachable" in r.json()["backend_error"]


def test_low_confidence_never_recommends_products(monkeypatch):
    monkeypatch.setenv("BACKEND_URL", "http://backend:8000")
    monkeypatch.setenv("SERVICE_API_KEY", "svc-key")
    monkeypatch.setenv("LOW_CONFIDENCE_THRESHOLD", "1.01")  # every prediction counts as uncertain
    fake = FakeBackend()
    with TestClient(app) as c:
        app.state.backend.client = httpx.Client(transport=httpx.MockTransport(fake))
        body = post_sample(c, CONFIDENT, headers={"Authorization": "Bearer t"}).json()
    assert body["low_confidence"] is True and body["message"]
    assert body["backend"] is None and "low confidence" in body["backend_error"] and fake.calls == []


def test_codes_match_backend_naming():
    from app.disease.remedies import BACKEND_CODES, REMEDIES
    assert set(BACKEND_CODES) == set(REMEDIES)
    for code in BACKEND_CODES.values():
        assert "___" in code


# ------------------------------------------------------------------ weather job
def job(fake, monkeypatch):
    monkeypatch.setenv("BACKEND_URL", "http://backend:8000")
    monkeypatch.setenv("SERVICE_API_KEY", "svc-key")
    s = Settings()
    def no_net(req):
        raise AssertionError("demo scenario must not hit the forecast API")
    w = WeatherService(s, client=httpx.Client(transport=httpx.MockTransport(no_net)))
    return WeatherJob(w, BackendClient(s, client=httpx.Client(transport=httpx.MockTransport(fake))))


def test_weather_job_broadcasts_once_per_alert(monkeypatch):
    fake = FakeBackend()
    j = job(fake, monkeypatch)
    out = j.run(demo_scenario="storm")
    assert out["zones"] == 2 and out["sent"] == 1
    sav, nowhere = out["results"]
    assert sav["sent"] and sav["recipients"] == 5 and nowhere["skipped"] == "zone has no coordinates"
    bc = [c for c in fake.calls if c[1] == "/ai/broadcast"]
    assert len(bc) == 1 and bc[0][3]["kind"] == "WEATHER" and "Savar" in bc[0][3]["message"]
    assert bc[0][2]["x-service-key"] == "svc-key"
    again = j.run(demo_scenario="storm")
    assert again["sent"] == 0 and again["results"][0]["skipped"] == "already sent"


def test_weather_job_calm_and_dry_run(monkeypatch):
    fake = FakeBackend()
    j = job(fake, monkeypatch)
    assert j.run(demo_scenario="calm")["sent"] == 0
    dry = j.run(demo_scenario="heatwave", dry_run=True)
    assert dry["sent"] == 0 and dry["results"][0]["sms_text"]
    assert not [c for c in fake.calls if c[1] == "/ai/broadcast"]


def test_run_zone_alerts_endpoint_needs_key(wired):
    c, fake = wired
    assert c.post("/weather/run-zone-alerts").status_code == 401
    assert c.post("/weather/run-zone-alerts", headers={"X-Service-Key": "wrong"}).status_code == 401
    r = c.post("/weather/run-zone-alerts", params={"demo_scenario": "heavy_rain"},
               headers={"X-Service-Key": "svc-key"})
    assert r.status_code == 200 and r.json()["sent"] == 1


def test_run_zone_alerts_backend_down_is_502(wired):
    c, fake = wired
    fake.fail = True
    r = c.post("/weather/run-zone-alerts", params={"demo_scenario": "storm"}, headers={"X-Service-Key": "svc-key"})
    assert r.status_code == 502
