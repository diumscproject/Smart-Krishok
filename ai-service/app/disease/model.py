"""Loads the TFLite disease model and runs inference.

The service only needs the small LiteRT runtime (ai-edge-litert), not full TensorFlow,
so the Docker image stays small and the model loads in well under a second on a laptop.
"""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .preprocess import IMG_SIZE, load_image_bytes, to_model_input
from .remedies import REMEDIES

try:  # small runtime used in Docker
    from ai_edge_litert.interpreter import Interpreter
except ImportError:  # pragma: no cover - fall back to full TensorFlow if that is what is installed
    from tensorflow.lite import Interpreter  # type: ignore


@dataclass
class Prediction:
    label: str
    confidence: float
    top_k: list[tuple[str, float]]


class DiseaseModel:
    def __init__(self, model_path: Path, labels_path: Path, metrics_path: Path | None = None):
        self.labels: list[str] = json.loads(Path(labels_path).read_text())
        missing = [lbl for lbl in self.labels if lbl not in REMEDIES]
        if missing:
            raise RuntimeError(f"labels without a remedy entry: {missing}")
        self._interp = Interpreter(model_path=str(model_path))
        self._interp.allocate_tensors()
        self._in = self._interp.get_input_details()[0]
        self._out = self._interp.get_output_details()[0]
        n_out = int(self._out["shape"][-1])
        if n_out != len(self.labels):
            raise RuntimeError(f"model has {n_out} outputs but labels.json has {len(self.labels)}")
        self._lock = threading.Lock()  # a TFLite interpreter is not thread-safe
        self.metrics: dict = {}
        if metrics_path and Path(metrics_path).exists():
            self.metrics = json.loads(Path(metrics_path).read_text())

    def predict_bytes(self, data: bytes, k: int = 3) -> Prediction:
        x = to_model_input(load_image_bytes(data), IMG_SIZE)
        with self._lock:
            self._interp.set_tensor(self._in["index"], x)
            self._interp.invoke()
            probs = np.array(self._interp.get_tensor(self._out["index"])[0], dtype=np.float64)
        order = np.argsort(probs)[::-1]
        top = [(self.labels[i], float(probs[i])) for i in order[:k]]
        return Prediction(label=top[0][0], confidence=top[0][1], top_k=top)
