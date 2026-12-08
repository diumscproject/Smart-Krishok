"""Smart Krishok AI service.

Two features, both advisory. Neither one moves money or touches the transaction tables:
the backend owns all of that.

  POST /disease/predict   leaf photo -> disease, confidence, remedy (treatment types,
                          active ingredients, product tags the backend maps to approved
                          products from a dealer in the farmer's zone)
  GET  /weather/alerts    live forecast + threshold rules -> rain / heat / storm alerts,
                          with a ready-to-send SMS text for feature phones
"""
from __future__ import annotations

import asyncio
import hmac
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .backend_client import BackendClient, BackendError
from .config import get_settings
from .disease.model import DiseaseModel
from .disease.remedies import BACKEND_CODES, REMEDIES, remedy_for
from .weather.districts import DISTRICTS
from .weather.job import WeatherJob
from .weather.providers import SCENARIOS
from .weather.service import WeatherService

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("ai-service")

DISCLAIMER = ("Advisory only. Confirm with your local agriculture officer and follow the product "
              "label. The model was trained mostly on lab photos, so accuracy on field photos is lower.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    app.state.settings = s
    app.state.model = None
    app.state.model_error = None
    try:
        app.state.model = DiseaseModel(s.model_path, s.labels_path, s.metrics_path)
        log.info("disease model loaded: %d classes", len(app.state.model.labels))
    except Exception as exc:  # keep weather working even if the model file is missing
        app.state.model_error = str(exc)
        log.error("disease model NOT loaded: %s", exc)
    app.state.weather = WeatherService(s)
    app.state.backend = BackendClient(s)
    app.state.weather_job = WeatherJob(app.state.weather, app.state.backend)
    task = None
    if s.weather_job_interval_min > 0 and app.state.backend.enabled:
        task = asyncio.create_task(_weather_loop(s.weather_job_interval_min * 60))
    yield
    if task:
        task.cancel()
    app.state.weather.client.close()
    app.state.backend.client.close()


async def _weather_loop(every_s: float):
    await asyncio.sleep(30)  # let the backend finish starting
    while True:
        try:
            out = await run_in_threadpool(app.state.weather_job.run)
            log.info("weather job: %s zones, %s SMS broadcasts", out["zones"], out["sent"])
        except Exception as exc:  # never let the loop die
            log.warning("weather job failed: %s", exc)
        await asyncio.sleep(every_s)


app = FastAPI(title="Smart Krishok AI service", version="1.0.0", lifespan=lifespan,
              description=__doc__)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.get("/health")
def health():
    m = app.state.model
    return {
        "status": "ok" if m else "degraded",
        "disease_model_loaded": m is not None,
        "disease_model_error": app.state.model_error,
        "classes": len(m.labels) if m else 0,
        "weather_provider": app.state.settings.weather_provider,
        "backend_integration": app.state.backend.enabled,
    }


# ---------------------------------------------------------------- disease
@app.get("/disease/classes")
def disease_classes():
    """Every class the model can return, with its remedy. The backend can use this once
    to tag approved products (match on product_tags or active_ingredients)."""
    m = app.state.model
    labels = m.labels if m else list(REMEDIES)
    return {"classes": [{"label": lbl, "disease_code": BACKEND_CODES[lbl], **remedy_for(lbl)} for lbl in labels]}


@app.get("/disease/model-info")
def model_info():
    m = app.state.model
    if not m:
        raise HTTPException(503, f"disease model not loaded: {app.state.model_error}")
    keep = ("trained_at", "architecture", "images", "epochs", "test_accuracy_tflite",
            "per_class_test", "note")
    return {k: m.metrics.get(k) for k in keep}


@app.post("/disease/predict")
async def disease_predict(
    image: UploadFile = File(..., description="leaf photo, JPEG or PNG"),
    farmer_id: int | None = Form(None, description="needed only when no farmer bearer token is sent"),
    notify_sms: bool = Form(False, description="backend also SMSes the diagnosis to the farmer"),
    authorization: str | None = Header(None, description="farmer's 'Bearer <jwt>', forwarded to the backend"),
):
    """Classify a leaf photo. If a farmer token or farmer_id is given and BACKEND_URL is set,
    the diagnosis is recorded in the backend and `backend.recommended_products` lists the
    approved products, from authorized dealers in the farmer's zone, that are in stock."""
    m: DiseaseModel | None = app.state.model
    if not m:
        raise HTTPException(503, f"disease model not loaded: {app.state.model_error}")
    s = app.state.settings
    data = await image.read(s.max_upload_bytes + 1)
    if len(data) > s.max_upload_bytes:
        raise HTTPException(413, f"image larger than {s.max_upload_bytes} bytes")
    if not data:
        raise HTTPException(400, "empty upload")
    try:
        pred = await run_in_threadpool(m.predict_bytes, data)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    rem = remedy_for(pred.label)
    low = pred.confidence < s.low_confidence
    code = BACKEND_CODES[pred.label]

    backend_out, backend_error = None, None
    if authorization or farmer_id is not None:
        if low:
            backend_error = "low confidence: diagnosis not recorded and no products recommended"
        else:
            payload = {"disease_code": code, "confidence": round(pred.confidence, 4), "crop": rem["crop"],
                       "model_version": s.model_version, "notify_sms": notify_sms}
            if farmer_id is not None:
                payload["farmer_id"] = farmer_id
            try:
                backend_out = await run_in_threadpool(app.state.backend.record_diagnosis, payload, authorization)
            except BackendError as exc:
                backend_error = str(exc)
                log.warning("diagnosis not recorded in backend: %s", exc)

    return {
        "label": pred.label,
        "disease_code": code,
        "crop": rem["crop"],
        "disease": rem["disease"],
        "disease_bn": rem["disease_bn"],
        "is_healthy": rem["is_healthy"],
        "confidence": round(pred.confidence, 4),
        "low_confidence": low,
        "top_k": [{"label": lbl, "confidence": round(c, 4)} for lbl, c in pred.top_k],
        "remedy": {
            "treatment_types": rem["treatment_types"],
            "active_ingredients": rem["active_ingredients"],
            "product_tags": rem["product_tags"],
            "advice_en": rem["advice_en"],
            "advice_bn": rem["advice_bn"],
            "cultural_practices": rem["cultural_practices"],
            "severity_hint": rem["severity_hint"],
            "pathogen": rem["pathogen"],
        },
        "message": ("Not sure. Please retake the photo of one leaf in daylight, or ask your agriculture officer."
                    if low else None),
        "disclaimer": DISCLAIMER,
        "backend": backend_out,
        "backend_error": backend_error,
    }


# ---------------------------------------------------------------- weather
def _resolve(lat: float | None, lon: float | None, district: str | None) -> tuple[float, float, str | None]:
    if district:
        key = district.strip().lower()
        if key not in DISTRICTS:
            raise HTTPException(404, f"unknown district '{district}'; see /weather/districts")
        la, lo = DISTRICTS[key]
        return la, lo, key
    if lat is None or lon is None:
        raise HTTPException(422, "give lat and lon, or district")
    return lat, lon, None


def _alerts(lat, lon, zone, days, demo_scenario, lang):
    try:
        res = app.state.weather.alerts(lat, lon, zone=zone, days=days, demo_scenario=demo_scenario, lang=lang)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return res


@app.get("/weather/alerts")
def weather_alerts(
    lat: float | None = Query(None, ge=-90, le=90),
    lon: float | None = Query(None, ge=-180, le=180),
    district: str | None = Query(None, description="alternative to lat/lon, see /weather/districts"),
    zone: str | None = Query(None, description="zone name, echoed back and used in the SMS text"),
    days: int | None = Query(None, ge=1, le=5),
    lang: str = Query("bn", pattern="^(bn|en)$"),
    demo_scenario: str | None = Query(None, description=f"canned demo data: {', '.join(sorted(SCENARIOS))}"),
):
    """Rain / heat / storm alerts for a place. HTTP 200 with status ok|stale, or HTTP 503
    with status unavailable (same body shape, empty alerts) when the forecast API is down."""
    la, lo, dname = _resolve(lat, lon, district)
    res = _alerts(la, lo, zone or (dname.title() if dname else None), days, demo_scenario, lang)
    if res["status"] == "unavailable":
        return JSONResponse(res, status_code=503)
    return res


class ZoneIn(BaseModel):
    zone: str
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class BatchIn(BaseModel):
    zones: list[ZoneIn] = Field(min_length=1, max_length=100)
    days: int | None = Field(None, ge=1, le=5)
    lang: str = Field("bn", pattern="^(bn|en)$")
    demo_scenario: str | None = None


@app.post("/weather/alerts/batch")
def weather_alerts_batch(body: BatchIn):
    """Alerts for many zones in one call (e.g. a daily SMS job in the backend).
    Always HTTP 200; each zone carries its own status."""
    return {"results": [_alerts(z.lat, z.lon, z.zone, body.days, body.demo_scenario, body.lang)
                        for z in body.zones]}


@app.get("/weather/districts")
def weather_districts():
    return {"districts": {k: {"lat": v[0], "lon": v[1]} for k, v in DISTRICTS.items()},
            "demo_scenarios": sorted(SCENARIOS)}


@app.post("/weather/run-zone-alerts")
def run_zone_alerts(
    x_service_key: str | None = Header(None),
    demo_scenario: str | None = Query(None, description="send canned demo alerts instead of the live forecast"),
    dry_run: bool = Query(False, description="compute the SMS texts but do not send them"),
    lang: str = Query("bn", pattern="^(bn|en)$"),
):
    """Run the weather SMS job now: every backend zone -> forecast -> rules -> backend /ai/broadcast.
    Sends real SMS through the backend, so it needs the shared X-Service-Key."""
    s = app.state.settings
    if not s.service_api_key or not x_service_key or not hmac.compare_digest(x_service_key, s.service_api_key):
        raise HTTPException(401, "missing or invalid X-Service-Key")
    try:
        return app.state.weather_job.run(demo_scenario=demo_scenario, dry_run=dry_run, lang=lang)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except BackendError as exc:
        raise HTTPException(502, f"could not reach backend: {exc}") from exc
