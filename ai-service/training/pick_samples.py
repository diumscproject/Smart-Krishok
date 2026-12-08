"""Check the exported model through the SERVING code path and pick demo sample images.

    python training/pick_samples.py --data training/data --model-dir model --out samples

1. Runs every held-out TEST image (from model/split.json) through app.disease.model,
   i.e. exactly what the API does (PIL decode + letterbox + LiteRT), and prints accuracy.
   This catches any mismatch between training and serving preprocessing.
2. Copies one correctly classified test image per class into samples/, plus (if there is
   one) a misclassified example, so the demo can also show an honest failure.
   samples/manifest.json records the true label, the model's prediction and confidence.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.disease.model import DiseaseModel  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path("training/data"))
    ap.add_argument("--model-dir", type=Path, default=Path("model"))
    ap.add_argument("--out", type=Path, default=Path("samples"))
    a = ap.parse_args()

    m = DiseaseModel(a.model_dir / "disease_model.tflite", a.model_dir / "labels.json")
    test = json.loads((a.model_dir / "split.json").read_text())["test"]
    rows = []
    for rel in test:
        true = rel.split("/")[0]
        p = m.predict_bytes((a.data / rel).read_bytes())
        rows.append((rel, true, p.label, p.confidence))
    acc = sum(t == p for _, t, p, _ in rows) / len(rows)
    print(f"serving-path test accuracy: {acc:.4f} on {len(rows)} images")

    a.out.mkdir(parents=True, exist_ok=True)
    for old in a.out.glob("*.jpg"):
        old.unlink()
    manifest = {}
    for cls in m.labels:
        good = sorted((r for r in rows if r[1] == cls and r[2] == cls), key=lambda r: -r[3])
        if good:
            rel, t, p, c = good[len(good) // 2]  # a typical (median-confidence) correct example
            name = f"{cls}.jpg"
            shutil.copy(a.data / rel, a.out / name)
            manifest[name] = {"true_label": t, "model_prediction": p, "confidence": round(c, 4)}
    wrong = sorted((r for r in rows if r[1] != r[2]), key=lambda r: r[3])
    if wrong:
        rel, t, p, c = wrong[0]
        name = f"MISCLASSIFIED_{t}.jpg"
        shutil.copy(a.data / rel, a.out / name)
        manifest[name] = {"true_label": t, "model_prediction": p, "confidence": round(c, 4),
                          "note": "kept on purpose: an honest failure case from the test set"}
    (a.out / "manifest.json").write_text(json.dumps(
        {"_about": "Held-out TEST images (never used in training). "
                   f"Serving-path test accuracy {acc:.4f} on {len(rows)} images.", **manifest}, indent=2))
    for k, v in manifest.items():
        print(f"  {k:40s} -> {v['model_prediction']} ({v['confidence']:.2f})")


if __name__ == "__main__":
    main()
