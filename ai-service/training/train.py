"""Train the crop disease classifier: MobileNetV2 transfer learning.

    python training/prepare_data.py --fetch          # or point it at Kaggle downloads
    python training/train.py --data training/data --out model

Stage 1 trains a new classification head on top of a frozen ImageNet MobileNetV2.
Stage 2 unfreezes the top of the backbone and fine-tunes with a low learning rate.
The data is split 70/15/15 (train/val/test), stratified, with a fixed seed. The test
split is never seen during training; its accuracy is what we report.

Outputs written to --out:
    disease_model.tflite   the model the service loads (TFLite, dynamic-range quantised)
    labels.json            class order of the model outputs
    metrics.json           real test-set numbers from this run, per class + confusion matrix
    split.json             which files were in train / val / test (reproducibility)
"""
from __future__ import annotations

import argparse
import json
import os
import random
import time
from datetime import datetime, timezone
from pathlib import Path

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
import numpy as np  # noqa: E402
import tensorflow as tf  # noqa: E402
import keras  # noqa: E402
from keras import layers  # noqa: E402

IMG_SIZE = 224


def split_files(data: Path, seed: int):
    classes = sorted(d.name for d in data.iterdir() if d.is_dir())
    rng = random.Random(seed)
    split = {"train": [], "val": [], "test": []}
    for ci, c in enumerate(classes):
        files = sorted(str(p) for p in (data / c).iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"})
        rng.shuffle(files)
        n = len(files)
        n_test = max(2, round(n * 0.15))
        n_val = max(2, round(n * 0.15))
        split["test"] += [(f, ci) for f in files[:n_test]]
        split["val"] += [(f, ci) for f in files[n_test:n_test + n_val]]
        split["train"] += [(f, ci) for f in files[n_test + n_val:]]
    return classes, split


def make_ds(items, batch, shuffle, seed):
    paths = [p for p, _ in items]
    labels = [y for _, y in items]
    ds = tf.data.Dataset.from_tensor_slices((paths, labels))
    if shuffle:
        ds = ds.shuffle(len(items), seed=seed, reshuffle_each_iteration=True)

    def load(path, y):
        img = tf.io.decode_jpeg(tf.io.read_file(path), channels=3)
        img = tf.image.resize(img, (IMG_SIZE, IMG_SIZE))  # already 224 from prepare_data; no-op guard
        return tf.cast(img, tf.float32), y

    return ds.map(load, num_parallel_calls=tf.data.AUTOTUNE).batch(batch).prefetch(tf.data.AUTOTUNE)


def build_models(n_classes: int):
    base = keras.applications.MobileNetV2(include_top=False, weights="imagenet",
                                          input_shape=(IMG_SIZE, IMG_SIZE, 3), pooling="avg")
    base.trainable = False
    # Inference model: raw 0-255 pixels in, class probabilities out.
    inp = keras.Input((IMG_SIZE, IMG_SIZE, 3), name="image")
    x = layers.Rescaling(1 / 127.5, offset=-1.0)(inp)
    x = base(x, training=False)
    x = layers.Dropout(0.3)(x)
    out = layers.Dense(n_classes, activation="softmax", name="probs")(x)
    infer = keras.Model(inp, out, name="krishok_disease")
    # Training model: same layers with augmentation in front.
    aug = keras.Sequential([
        layers.RandomFlip("horizontal_and_vertical"),
        layers.RandomRotation(0.15),
        layers.RandomZoom(0.15),
        layers.RandomBrightness(0.15),
        layers.RandomContrast(0.15),
    ], name="augment")
    t_in = keras.Input((IMG_SIZE, IMG_SIZE, 3))
    train = keras.Model(t_in, infer(aug(t_in)), name="train")
    return base, infer, train


def oversample(items, target: int, seed: int):
    """Repeat images of classes that have fewer than `target` training images.
    Augmentation makes each repeat look different. Val/test are never oversampled."""
    rng = random.Random(seed)
    by_cls: dict[int, list] = {}
    for it in items:
        by_cls.setdefault(it[1], []).append(it)
    out = []
    for c, its in by_cls.items():
        extra = [rng.choice(its) for _ in range(max(0, target - len(its)))]
        out += its + extra
    return out


def class_weights(items, n):
    counts = np.bincount([y for _, y in items], minlength=n)
    w = counts.sum() / (n * np.maximum(counts, 1))
    return {i: float(w[i]) for i in range(n)}


def tflite_predict(model_bytes: bytes, items, batch=32):
    try:
        from ai_edge_litert.interpreter import Interpreter
    except ImportError:
        Interpreter = tf.lite.Interpreter
    it = Interpreter(model_content=model_bytes)
    it.allocate_tensors()
    inp = it.get_input_details()[0]
    out = it.get_output_details()[0]
    preds = []
    for p, _ in items:
        img = tf.image.resize(tf.io.decode_jpeg(tf.io.read_file(p), channels=3), (IMG_SIZE, IMG_SIZE))
        it.set_tensor(inp["index"], tf.cast(img, tf.float32).numpy()[None])
        it.invoke()
        preds.append(it.get_tensor(out["index"])[0])
    return np.array(preds)


def report(probs, items, classes):
    y = np.array([t for _, t in items])
    yhat = probs.argmax(1)
    n = len(classes)
    cm = np.zeros((n, n), dtype=int)
    for a, b in zip(y, yhat):
        cm[a, b] += 1
    per = {}
    for i, c in enumerate(classes):
        tp = cm[i, i]
        prec = tp / cm[:, i].sum() if cm[:, i].sum() else 0.0
        rec = tp / cm[i].sum() if cm[i].sum() else 0.0
        per[c] = {"support": int(cm[i].sum()), "precision": round(float(prec), 4), "recall": round(float(rec), 4)}
    return float((y == yhat).mean()), per, cm.tolist()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path("training/data"))
    ap.add_argument("--out", type=Path, default=Path("model"))
    ap.add_argument("--epochs-head", type=int, default=8)
    ap.add_argument("--epochs-finetune", type=int, default=5)
    ap.add_argument("--finetune-layers", type=int, default=30)
    ap.add_argument("--lr-head", type=float, default=1e-3)
    ap.add_argument("--lr-finetune", type=float, default=1e-4)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--oversample-to", type=int, default=0,
                    help="repeat training images of small classes (e.g. rice) up to this many; 0 = off")
    a = ap.parse_args()

    random.seed(a.seed); np.random.seed(a.seed); keras.utils.set_random_seed(a.seed)
    a.out.mkdir(parents=True, exist_ok=True)
    classes, split = split_files(a.data, a.seed)
    print({k: len(v) for k, v in split.items()}, "classes:", len(classes))
    train_items = oversample(split["train"], a.oversample_to, a.seed) if a.oversample_to else split["train"]
    train_ds = make_ds(train_items, a.batch, True, a.seed)
    val_ds = make_ds(split["val"], a.batch, False, a.seed)
    test_ds = make_ds(split["test"], a.batch, False, a.seed)
    cw = class_weights(train_items, len(classes))

    base, infer, train = build_models(len(classes))
    t0 = time.time()
    train.compile(optimizer=keras.optimizers.Adam(a.lr_head), loss="sparse_categorical_crossentropy", metrics=["accuracy"])
    h1 = train.fit(train_ds, validation_data=val_ds, epochs=a.epochs_head, class_weight=cw, verbose=2)

    if a.epochs_finetune > 0:
        base.trainable = True
        for layer in base.layers[:-a.finetune_layers]:
            layer.trainable = False
        for layer in base.layers:  # keep BatchNorm statistics frozen
            if isinstance(layer, layers.BatchNormalization):
                layer.trainable = False
        train.compile(optimizer=keras.optimizers.Adam(a.lr_finetune), loss="sparse_categorical_crossentropy", metrics=["accuracy"])
        h2 = train.fit(train_ds, validation_data=val_ds, epochs=a.epochs_finetune, class_weight=cw, verbose=2)
    else:
        h2 = None
    train_secs = time.time() - t0

    infer.save(a.out / "disease_model.keras")  # full-precision copy for further fine-tuning (not committed)
    keras_probs = infer.predict(test_ds, verbose=0)
    keras_acc, _, _ = report(keras_probs, split["test"], classes)

    conv = tf.lite.TFLiteConverter.from_keras_model(infer)
    conv.optimizations = [tf.lite.Optimize.DEFAULT]
    tfl = conv.convert()
    (a.out / "disease_model.tflite").write_bytes(tfl)

    probs = tflite_predict(tfl, split["test"])
    acc, per, cm = report(probs, split["test"], classes)
    print(f"TEST accuracy  keras={keras_acc:.4f}  tflite={acc:.4f}")
    for c, m in per.items():
        print(f"  {c:30s} n={m['support']:3d} P={m['precision']:.3f} R={m['recall']:.3f}")

    (a.out / "labels.json").write_text(json.dumps(classes, indent=2))
    (a.out / "split.json").write_text(json.dumps(
        {k: [os.path.relpath(p, a.data) for p, _ in v] for k, v in split.items()}, indent=1))
    metrics = {
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "architecture": "MobileNetV2 (ImageNet weights) + dropout + dense softmax",
        "input": f"{IMG_SIZE}x{IMG_SIZE} RGB, letterboxed, raw 0-255",
        "classes": classes,
        "images": {k: len(v) for k, v in split.items()},
        "epochs": {"head": a.epochs_head, "finetune": a.epochs_finetune, "finetune_layers": a.finetune_layers},
        "learning_rates": {"head": a.lr_head, "finetune": a.lr_finetune},
        "oversample_to": a.oversample_to,
        "train_seconds": round(train_secs),
        "final_val_accuracy": round(float((h2 or h1).history["val_accuracy"][-1]), 4),
        "test_accuracy_keras": round(keras_acc, 4),
        "test_accuracy_tflite": round(acc, 4),
        "per_class_test": per,
        "confusion_matrix_test": {"rows_true_cols_pred": classes, "matrix": cm},
        "model_bytes": len(tfl),
        "note": "Test split = 15% held out per class, never used in training. "
                "PlantVillage images are lab photos on plain backgrounds; field accuracy will be lower.",
    }
    (a.out / "metrics.json").write_text(json.dumps(metrics, indent=2))
    print("wrote", a.out)


if __name__ == "__main__":
    main()
