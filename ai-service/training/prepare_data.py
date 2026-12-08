"""Build the training image folder for the crop disease model.

Output layout (one folder per class, images already letterboxed to 224x224):

    <out>/<class_label>/<image>.jpg

Two ways to get the raw images:

1. From Kaggle (preferred when you have Kaggle access): download
   - PlantVillage:      https://www.kaggle.com/datasets/abdallahalidev/plantvillage-dataset
   - Rice leaf disease: https://www.kaggle.com/datasets/vbookshelf/rice-leaf-diseases
   unzip them, then run
       python training/prepare_data.py --plantvillage-dir <.../color> --rice-dir <.../rice_leaf_diseases>

2. From public GitHub mirrors of the same datasets (what was used for the committed
   model, because Kaggle was not reachable from the build machine):
       python training/prepare_data.py --fetch
   This does a sparse git checkout of only the images needed.

--per-class limits how many images are taken per PlantVillage class (subset training).
"""
from __future__ import annotations

import argparse
import random
import subprocess
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.disease.preprocess import letterbox  # noqa: E402

# PlantVillage folder name -> our class label. Chosen for crops grown in Bangladesh.
PLANTVILLAGE_CLASSES = {
    "Potato___Early_blight": "potato_early_blight",
    "Potato___Late_blight": "potato_late_blight",
    "Potato___healthy": "potato_healthy",
    "Tomato___Early_blight": "tomato_early_blight",
    "Tomato___Late_blight": "tomato_late_blight",
    "Tomato___Bacterial_spot": "tomato_bacterial_spot",
    "Tomato___Leaf_Mold": "tomato_leaf_mold",
    "Tomato___healthy": "tomato_healthy",
    "Corn_(maize)___Common_rust_": "corn_common_rust",
    "Corn_(maize)___Northern_Leaf_Blight": "corn_northern_leaf_blight",
    "Corn_(maize)___healthy": "corn_healthy",
}
# Rice leaf diseases (UCI 486 / Kaggle vbookshelf), folder name -> label.
RICE_CLASSES = {
    "Bacterial leaf blight": "rice_bacterial_leaf_blight",
    "Brown spot": "rice_brown_spot",
    "Leaf smut": "rice_leaf_smut",
}

PV_REPO = "https://github.com/spMohanty/PlantVillage-Dataset.git"
PV_COMMIT = "7f7ecc7e1eaca78107e3affe7cb5abd9427e139a"
RICE_REPO = "https://github.com/PawarMukesh/RiceLeaf-Disease-Detector.git"
RICE_COMMIT = "4bd0b1edd229fd8c5ba2abc80bd6c1f9d4fde353"
IMG_EXT = {".jpg", ".jpeg", ".png"}


def _git(args: list[str], cwd: Path | None = None, stdin: str | None = None) -> str:
    return subprocess.run(["git", *args], cwd=cwd, input=stdin, text=True,
                          check=True, capture_output=True).stdout


def fetch_from_github(cache: Path, per_class: int) -> tuple[Path, Path]:
    """Sparse-checkout only the needed images. Returns (plantvillage_dir, rice_dir)."""
    cache.mkdir(parents=True, exist_ok=True)
    pv = cache / "plantvillage"
    if not (pv / ".git").exists():
        _git(["clone", "--filter=blob:none", "--no-checkout", "--sparse", PV_REPO, str(pv)])
    paths = []
    for folder in PLANTVILLAGE_CLASSES:
        names = sorted(_git(["ls-tree", "--name-only", f"{PV_COMMIT}:raw/color/{folder}"], cwd=pv).split("\n"))
        names = [n for n in names if n][:per_class]
        paths += [f"/raw/color/{folder}/{n}" for n in names]
    _git(["sparse-checkout", "set", "--no-cone", "--stdin"], cwd=pv, stdin="\n".join(paths))
    _git(["checkout", "-q", PV_COMMIT], cwd=pv)

    rice = cache / "rice"
    if not (rice / ".git").exists():
        _git(["clone", "--filter=blob:none", "--no-checkout", "--sparse", RICE_REPO, str(rice)])
    _git(["sparse-checkout", "set", "--no-cone", "*.jpg", "*.JPG", "*.png"], cwd=rice)
    _git(["checkout", "-q", RICE_COMMIT], cwd=rice)
    return pv / "raw" / "color", rice


def _find_class_dir(root: Path, name: str) -> Path | None:
    hits = [p for p in root.rglob("*") if p.is_dir() and p.name == name]
    return hits[0] if hits else None


def build(pv_dir: Path, rice_dir: Path, out: Path, per_class: int, seed: int) -> dict[str, int]:
    rng = random.Random(seed)
    counts: dict[str, int] = {}
    sources = [(pv_dir, PLANTVILLAGE_CLASSES), (rice_dir, RICE_CLASSES)]
    for root, mapping in sources:
        for folder, label in mapping.items():
            src = _find_class_dir(root, folder)
            if src is None:
                raise SystemExit(f"class folder '{folder}' not found under {root}")
            files = sorted(p for p in src.iterdir() if p.suffix.lower() in IMG_EXT)
            rng.shuffle(files)
            files = files[:per_class]
            dst = out / label
            dst.mkdir(parents=True, exist_ok=True)
            for i, f in enumerate(files):
                with Image.open(f) as im:
                    letterbox(im).save(dst / f"{label}_{i:04d}.jpg", quality=92)
            counts[label] = len(files)
            print(f"{label:30s} {len(files):5d}  <- {src}")
    return counts


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fetch", action="store_true", help="download images from public GitHub mirrors")
    ap.add_argument("--cache", type=Path, default=Path("training/.cache"))
    ap.add_argument("--plantvillage-dir", type=Path)
    ap.add_argument("--rice-dir", type=Path)
    ap.add_argument("--out", type=Path, default=Path("training/data"))
    ap.add_argument("--per-class", type=int, default=200)
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    if a.fetch:
        pv, rice = fetch_from_github(a.cache, a.per_class)
    elif a.plantvillage_dir and a.rice_dir:
        pv, rice = a.plantvillage_dir, a.rice_dir
    else:
        ap.error("use --fetch, or give both --plantvillage-dir and --rice-dir")
    counts = build(pv, rice, a.out, a.per_class, a.seed)
    print(f"done: {sum(counts.values())} images in {len(counts)} classes -> {a.out}")


if __name__ == "__main__":
    main()
