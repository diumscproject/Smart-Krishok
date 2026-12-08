# Smart Krishok AI service

Python (FastAPI) service with two advisory features. It never moves money and never writes
transaction data: the backend owns every business rule. Port **8002**.

| Feature | What it really is |
|---|---|
| Crop disease detection | A trained CNN: MobileNetV2 transfer learning, 14 classes, served as a 2.5 MB TFLite model |
| Weather alerts | **Threshold rules over a live forecast API.** Not a trained model and not a prediction model |

## Run it

```bash
docker compose up --build ai-service        # from the repo root, or:
cd ai-service && pip install -r requirements.txt && uvicorn app.main:app --host 0.0.0.0 --port 8002
```
Open `http://<laptop-ip>:8002/docs`. Configuration is in `.env.example` (copy to `.env`); no key is
needed for the default weather source.

Try it:
```bash
curl -F image=@samples/potato_late_blight.jpg http://localhost:8002/disease/predict
curl "http://localhost:8002/weather/alerts?district=rajshahi"                       # live forecast
curl "http://localhost:8002/weather/alerts?district=rajshahi&demo_scenario=storm"   # canned demo data, works offline
```

## 1. Crop disease detection

`POST /disease/predict` (multipart field `image`, JPEG/PNG up to 8 MB). Optional: farmer's
`Authorization: Bearer <jwt>` header, or form field `farmer_id`, and `notify_sms=true`.

Response (shortened):
```json
{
  "label": "potato_late_blight",
  "disease_code": "Potato___Late_blight",
  "crop": "potato", "disease": "Late blight", "disease_bn": "আলুর নাবি ধসা রোগ",
  "is_healthy": false,
  "confidence": 0.9982, "low_confidence": false,
  "top_k": [{"label": "potato_late_blight", "confidence": 0.9982}, "..."],
  "remedy": {
    "treatment_types": ["fungicide"],
    "active_ingredients": ["mancozeb", "metalaxyl", "cymoxanil", "dimethomorph"],
    "product_tags": ["ai:cymoxanil", "ai:dimethomorph", "ai:mancozeb", "ai:metalaxyl", "treats:fungicide"],
    "advice_en": "...", "advice_bn": "...", "cultural_practices": ["..."]
  },
  "backend": { "...backend DiagnosisOut: recommended_products with dealers..." },
  "backend_error": null
}
```

**How it ties to the transaction.** The service returns the backend's `disease_code`. When a farmer
token or `farmer_id` is sent and `BACKEND_URL` is set, it calls backend `POST /ai/diagnoses`, which
records the diagnosis and answers with the products that treat it **and** are approved under the
farmer's scheme **and** are stocked by an authorized dealer in the farmer's own zone. That answer is
returned as `backend`. Safety rule: below 60% confidence (`low_confidence: true`) we do not record
the diagnosis or recommend products; the farmer is asked to retake the photo. If the backend is down
the diagnosis is still returned, with `backend: null` and the reason in `backend_error`.

Other endpoints: `GET /disease/classes` (all classes with remedies and backend codes),
`GET /disease/model-info` (the real test metrics below).

### Data, training and the accuracy we actually got

* **Classes (14):** potato early blight / late blight / healthy; tomato early blight / late blight /
  bacterial spot / leaf mold / healthy; maize common rust / northern leaf blight / healthy;
  rice bacterial leaf blight / brown spot / leaf smut. Chosen for crops grown in Bangladesh.
* **Data:** PlantVillage (up to 400 images per class, 11 classes) and the Rice Leaf Diseases dataset
  (UCI 486, the same 120 images as the Kaggle "rice leaf diseases" dataset, 40 per class). Kaggle
  was blocked from the build machine, so the identical datasets were taken from public GitHub
  mirrors (pinned commits in `training/prepare_data.py`). With Kaggle access, point the script at
  the Kaggle downloads instead; nothing else changes.
* **Split:** 70 / 15 / 15 per class, fixed seed. 2,990 train, 641 validation, 641 test images.
  The test images were never used for training (`model/split.json` lists every file).
* **Training:** MobileNetV2 with ImageNet weights. 10 epochs training a new head on the frozen
  backbone, then 10 epochs fine-tuning the top 40 layers (lr 1e-4), with augmentation, class weights,
  and rice training images repeated up to 150 per class. About 13 minutes on a 4-core CPU.
* **Result on the 641 held-out test images: 96.3% accuracy** (TFLite model as served; 96.6% before
  quantisation; 95.0% on validation). Re-checked through the service's own code path:
  identical 96.26%. Full per-class numbers and the confusion matrix are in `model/metrics.json`.

| Class | Test images | Recall |
|---|---|---|
| corn common rust / healthy / northern leaf blight | 60 / 60 / 60 | 100% / 100% / 97% |
| potato early blight / healthy / late blight | 60 / 23 / 60 | 98% / 100% / 90% |
| tomato bacterial spot / early blight / healthy / late blight / leaf mold | 60 each | 98% / 92% / 100% / 95% / 92% |
| rice bacterial leaf blight / brown spot / leaf smut | **6 each** | 83% / 100% / 100% |

We trained two configurations and kept the better one on this test set (the first scored 93.6%),
which makes 96.3% slightly optimistic. The validation figure (95.0%) is the more neutral estimate.

### Limitations, stated openly

* **PlantVillage photos are lab photos**: one leaf, plain background, good light. Accuracy on real
  field photos will be clearly lower than 96%. This is a known, published limitation of the dataset.
* **Rice has only 40 images per class**, so the rice test numbers rest on 6 images per class and
  are not statistically strong. There is no "healthy rice" class, so a healthy rice leaf will be
  forced into one of the three diseases (usually with low confidence).
* The model only knows these 14 classes. Any other crop or disease gets the nearest of the 14; the
  `low_confidence` flag catches many such cases, not all.
* Remedies are general extension guidance (active ingredients, no doses). They are advisory, not a
  prescription: follow the label and the local agriculture officer.

### Retrain

```bash
pip install -r training/requirements-train.txt
python training/prepare_data.py --fetch --per-class 400          # or --plantvillage-dir/--rice-dir for Kaggle
python training/train.py --data training/data --out model --epochs-head 10 --epochs-finetune 10 \
       --finetune-layers 40 --lr-finetune 1e-4 --oversample-to 150
python training/pick_samples.py --data training/data --model-dir model --out samples
```

### Sample images (`samples/`)

One held-out test image per class that the model classifies correctly, plus
`MISCLASSIFIED_tomato_early_blight.jpg`, a real failure from the test set kept on purpose: the model
says bacterial spot at 39% confidence, so the response is flagged `low_confidence` and asks for a
new photo. `samples/manifest.json` lists the true label, prediction and confidence of each.

## 2. Weather alerts (rules over a live forecast)

`GET /weather/alerts?lat=..&lon=..&zone=<name>` (or `?district=rajshahi`, see `/weather/districts`),
optional `days` (1-5), `lang=bn|en`.

* **Forecast source:** [Open-Meteo](https://open-meteo.com) by default (free, no key), or
  OpenWeatherMap with `WEATHER_PROVIDER=openweathermap` and `OPENWEATHER_API_KEY`.
  BMD has no public JSON forecast API, so it is not a source; its warning categories set the
  thresholds.
* **Rules** (per day, highest level wins, all changeable in `.env`):

| Risk | Advisory | Warning | Severe | Basis |
|---|---|---|---|---|
| Rain (mm/day) | ≥ 23 | ≥ 44 | ≥ 89 | BMD moderately heavy / heavy / very heavy |
| Heat (max °C) | ≥ 36 | ≥ 38 | ≥ 40 | BMD mild / moderate / severe heatwave |
| Storm (gust km/h) | ≥ 40 or thunderstorm | ≥ 62 or hail | ≥ 89 | squall / gale / storm |

* The response has `alerts` (type, severity, date, value, threshold, English and Bangla text, advice)
  and a ready `sms_text` for feature phones.
* **When the forecast API is unreachable**, the last good forecast for that place is served for up
  to 6 hours marked `"status": "stale"`; after that the answer is HTTP 503 with
  `"status": "unavailable"` and no alerts. The service never invents a forecast.
* **`demo_scenario=`** `calm`, `heavy_rain`, `heatwave`, `storm`, `mixed` returns canned data,
  labelled as such in `source`, so the alert flow can be shown without internet or bad weather.
  `WEATHER_PROVIDER=mock` makes canned data the default (offline laptop).

**SMS to farmers:** `POST /weather/run-zone-alerts` (header `X-Service-Key`) reads every zone from
backend `GET /ai/zones`, applies the rules, and calls backend `POST /ai/broadcast` so every active
farmer in a zone with an alert gets an SMS, feature phones included. Each alert is sent once.
`?dry_run=true` previews, `?demo_scenario=storm` uses demo data. Set
`WEATHER_JOB_INTERVAL_MINUTES` to run it automatically.

## Tests

```bash
pip install -r requirements-dev.txt && python -m pytest -q
```
81 tests: rule thresholds at every boundary, Open-Meteo and OpenWeatherMap parsing, API down /
timeout / HTTP 500 / bad JSON, stale-cache fallback, inference on every sample image through the
HTTP API, bad uploads (400/413/422), farmer-token forwarding to the backend, backend down, low
confidence never recommending products, and the weather SMS job with deduplication. The backend and
the forecast API are mocked in tests. The live Open-Meteo call was not reachable from the build
machine, so it is covered by a fixture in Open-Meteo's documented response format.

**End-to-end check with the real backend** (`docker compose up`, seeded data): farmer Rafiqul (Savar)
uploaded `samples/potato_late_blight.jpg` with his token; the backend recorded the diagnosis and
returned Mancozeb 80 WP and Azoxystrobin 25 SC, each with only the two authorized Savar dealers that
stock them, and sent him an SMS. The low-confidence sample was not recorded and got no products.
`POST /weather/run-zone-alerts?demo_scenario=storm` sent a Bangla SMS to every farmer in all 6 zones;
running it again sent nothing (deduplicated).
