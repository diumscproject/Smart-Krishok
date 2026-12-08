"""Image preprocessing shared by training (training/prepare_data.py) and serving.

Keeping one function for both paths means the model sees exactly the same kind of
input in production as it saw in training.

Steps: fix EXIF rotation -> RGB -> letterbox to a square on a white background
(rice leaf photos are long and thin, ~3.4:1, and squashing them would distort the
lesions) -> resize to IMG_SIZE x IMG_SIZE.
Pixel scaling to [-1, 1] happens inside the model itself (a Rescaling layer), so
callers pass raw 0-255 values.
"""
from __future__ import annotations

import io

import numpy as np
from PIL import Image, ImageOps

IMG_SIZE = 224
PAD_COLOUR = (255, 255, 255)


def letterbox(img: Image.Image, size: int = IMG_SIZE) -> Image.Image:
    img = ImageOps.exif_transpose(img).convert("RGB")
    w, h = img.size
    side = max(w, h)
    canvas = Image.new("RGB", (side, side), PAD_COLOUR)
    canvas.paste(img, ((side - w) // 2, (side - h) // 2))
    return canvas.resize((size, size), Image.Resampling.BILINEAR)


def load_image_bytes(data: bytes) -> Image.Image:
    """Decode bytes into a PIL image. Raises ValueError if it is not an image."""
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception as exc:  # PIL raises several different types
        raise ValueError(f"not a readable image: {exc}") from exc
    return img


def to_model_input(img: Image.Image, size: int = IMG_SIZE) -> np.ndarray:
    """PIL image -> float32 array of shape (1, size, size, 3), values 0-255."""
    arr = np.asarray(letterbox(img, size), dtype=np.float32)
    return arr[np.newaxis, ...]
