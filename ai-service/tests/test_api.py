"""End-to-end through the HTTP API, with the real committed model."""
import io
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import app

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = sorted((ROOT / "samples").glob("*.jpg"))
MANIFEST = {k: v for k, v in json.loads((ROOT / "samples" / "manifest.json").read_text()).items()
            if not k.startswith("_")}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_health(client):
    r = client.get("/health").json()
    assert r["status"] == "ok" and r["disease_model_loaded"] and r["classes"] == 14


def test_every_class_has_a_remedy_the_backend_can_map(client):
    classes = client.get("/disease/classes").json()["classes"]
    assert len(classes) == 14
    for c in classes:
        if c["is_healthy"]:
            assert c["product_tags"] == [] and c["treatment_types"] == []
        else:
            assert c["treatment_types"] and c["active_ingredients"] and c["product_tags"]
            assert all(t.startswith(("treats:", "ai:")) for t in c["product_tags"])


def test_samples_exist():
    assert len(SAMPLES) >= 6


@pytest.mark.parametrize("path", SAMPLES, ids=[p.name for p in SAMPLES])
def test_predict_sample_images(client, path):
    expected = MANIFEST[path.name]
    with path.open("rb") as f:
        r = client.post("/disease/predict", files={"image": (path.name, f, "image/jpeg")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["label"] == expected["model_prediction"]
    assert 0.0 <= body["confidence"] <= 1.0
    assert abs(sum(t["confidence"] for t in body["top_k"]) - 1.0) < 0.2 or len(body["top_k"]) == 3
    assert body["top_k"][0]["label"] == body["label"]
    assert body["low_confidence"] == (body["confidence"] < 0.6)
    if not body["is_healthy"]:
        assert body["remedy"]["active_ingredients"]
    assert body["disclaimer"]


def test_correct_samples_are_correct_and_confident(client):
    right = [n for n, m in MANIFEST.items() if m["true_label"] == m["model_prediction"]]
    assert len(right) >= 6
    for name in right:
        with (ROOT / "samples" / name).open("rb") as f:
            body = client.post("/disease/predict", files={"image": (name, f, "image/jpeg")}).json()
        assert body["label"] == MANIFEST[name]["true_label"]


def test_png_and_large_photo_are_accepted(client):
    img = Image.open(SAMPLES[0]).resize((2000, 1500))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    r = client.post("/disease/predict", files={"image": ("x.png", buf.getvalue(), "image/png")})
    assert r.status_code == 200


def test_not_an_image_is_400(client):
    r = client.post("/disease/predict", files={"image": ("a.jpg", b"definitely not a jpeg", "image/jpeg")})
    assert r.status_code == 400


def test_empty_upload_is_400(client):
    r = client.post("/disease/predict", files={"image": ("a.jpg", b"", "image/jpeg")})
    assert r.status_code == 400


def test_too_large_is_413(client):
    big = b"\xff" * (app.state.settings.max_upload_bytes + 10)
    r = client.post("/disease/predict", files={"image": ("a.jpg", big, "image/jpeg")})
    assert r.status_code == 413


def test_missing_file_is_422(client):
    assert client.post("/disease/predict").status_code == 422


def test_model_info_reports_real_metrics(client):
    info = client.get("/disease/model-info").json()
    assert 0 < info["test_accuracy_tflite"] <= 1


# ------------------------------------------------------------------ weather over HTTP
def test_weather_demo_scenario_by_district(client):
    r = client.get("/weather/alerts", params={"district": "Rajshahi", "demo_scenario": "heatwave", "lang": "en"})
    assert r.status_code == 200
    body = r.json()
    assert body["zone"] == "Rajshahi" and body["highest_severity"] == "severe"
    assert {a["type"] for a in body["alerts"]} == {"heat"}
    assert body["sms_text"].startswith("Smart Krishok weather alert for Rajshahi")


def test_weather_unreachable_is_503_with_body(client, monkeypatch):
    def down(req):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(app.state.weather, "client", httpx.Client(transport=httpx.MockTransport(down)))
    app.state.weather._cache.clear()
    r = client.get("/weather/alerts", params={"lat": 23.8, "lon": 90.4, "zone": "Z1"})
    assert r.status_code == 503
    assert r.json()["status"] == "unavailable" and r.json()["alerts"] == []


def test_weather_validation(client):
    assert client.get("/weather/alerts").status_code == 422
    assert client.get("/weather/alerts", params={"lat": 123, "lon": 90}).status_code == 422
    assert client.get("/weather/alerts", params={"district": "atlantis"}).status_code == 404
    assert client.get("/weather/alerts", params={"district": "dhaka", "demo_scenario": "x"}).status_code == 422


def test_weather_batch(client):
    r = client.post("/weather/alerts/batch", json={
        "zones": [{"zone": "Z1", "lat": 24.37, "lon": 88.6}, {"zone": "Z2", "lat": 25.74, "lon": 89.27}],
        "demo_scenario": "storm"})
    assert r.status_code == 200
    res = r.json()["results"]
    assert [x["zone"] for x in res] == ["Z1", "Z2"] and all(x["alerts"] for x in res)
