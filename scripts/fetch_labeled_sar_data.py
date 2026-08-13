"""Fetch a labeled SAR oil-spill segmentation dataset and build the Task 3.4
evaluation layout (IoU, Dice, precision, recall, example grid).

This script:
1. Uses the Kaggle API token (``KAGGLE_API_TOKEN`` env var, KGAT_...) to
   download the *Mediterranean SAR oil-spill benchmark* (a 5-class, 1250x650
   GRD, VV-polarised SAR segmentation set; Kaggle mirror ``nabilsherif/oil-spill``).
2. Uses its **test split** (110 tiles, untouched by training here) to build the
   canonical eval layout the 3.4 notebook consumes:

       ai/models/eval/
           images/        # 512x512 grayscale uint8 (model-input aligned)
           masks/         # 512x512 binary uint8, 255 = oil class (cyan in source)
           split.json     # test split + semantics metadata

3. Falls back gracefully if the token is missing or the download fails.

Notes
-----
- The source masks are 5-class colour-coded maps with the Krestininis et al.
  palette: oil = cyan, look-alike = red, land = green, ship = brown, sea = black.
  Only the oil class is extracted (matches the segmenter's ``OIL_CLASS_INDEX=1``).
- Class-index 1 == oil is the shared contract with the pretrained U-Net and the
  v1 heuristic, so the metrics computed by the 3.4 notebook are directly
  comparable between detector paths.
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile

# The Kaggle mirror of the Mediterranean SAR oil-spill segmentation benchmark.
# (The original ``oil-spill-detection`` competition handle requires accepting
# its rules in the browser; this public dataset mirror does not.)
DATASET_HANDLE = "nabilsherif/oil-spill"

# Only the test split is used for evaluation (no train leakage).
SPLIT = "test"

# Model-aligned tile size (matches ai/inference/preprocess_sar.MODEL_INPUT_SIZE).
TILE_SIZE = 512

# Oil class colour in the 5-class mask palette (BGR, cv2 convention).
OIL_BGR = (255, 255, 0)

EVAL_DIR = pathlib.Path("ai/models/eval")
IMAGES_DIR = EVAL_DIR / "images"
MASKS_DIR = EVAL_DIR / "masks"


def _token() -> str | None:
    """Return the Kaggle API token from env, or ``None``."""
    return os.environ.get("KAGGLE_API_TOKEN")


def _run_kaggle(args: list[str]) -> subprocess.CompletedProcess:
    """Run the ``kaggle`` CLI with the active access token inherited from env.

    Deliberately does NOT set KAGGLE_USERNAME/KAGGLE_KEY: the modern KGAT_ token
    is passed straight through as ``KAGGLE_API_TOKEN``, which the CLI resolves
    via its access-token auth path.
    """
    return subprocess.run(
        ["kaggle"] + args,
        env=os.environ.copy(),
        capture_output=True,
        text=True,
    )


def download_dataset(workdir: pathlib.Path) -> bool:
    """Download + extract the dataset into ``workdir``. Returns success."""
    print(f"[fetch_labeled_sar_data] Downloading {DATASET_HANDLE} ...")
    result = _run_kaggle(["datasets", "download", "-d", DATASET_HANDLE, "-p", str(workdir)])
    if result.returncode != 0:
        print(f"[fetch_labeled_sar_data] Kaggle download failed:\n{result.stderr}")
        return False
    zips = sorted(workdir.glob("*.zip"))
    if not zips:
        print("[fetch_labeled_sar_data] No .zip produced by the download.")
        return False
    print(f"[fetch_labeled_sar_data] Extracting {zips[0].name} ...")
    extract = subprocess.run(
        ["python", "-c",
         "import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])",
         str(zips[0]), str(workdir)],
        capture_output=True,
        text=True,
    )
    if extract.returncode != 0:
        print(f"[fetch_labeled_sar_data] Extraction failed:\n{extract.stderr}")
        return False
    zips[0].unlink()
    return True


def _split_dirs(workdir: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
    """Return ``(images_dir, masks_dir)`` for the eval split."""
    for root in workdir.rglob("*"):
        if root.name == "images" and SPLIT in str(root):
            images = root
            masks = root.parent / "labels"
            if masks.is_dir():
                return images, masks
    raise FileNotFoundError(
        f"could not locate {SPLIT}/images + {SPLIT}/labels under {workdir}"
    )


def _oil_mask(mask_path: pathlib.Path) -> "object":
    """Load a 5-class colour mask and return the binary oil-class mask (0/255)."""
    import cv2
    import numpy as np

    msk = cv2.imread(str(mask_path), cv2.IMREAD_COLOR)
    if msk is None:
        raise ValueError(f"unreadable mask: {mask_path}")
    return np.all(msk == np.array(OIL_BGR, dtype=np.uint8), axis=2).astype(np.uint8) * 255


def build_eval_layout(workdir: pathlib.Path) -> list[str]:
    """Convert the extracted test split into the canonical eval layout."""
    import cv2

    images_src, masks_src = _split_dirs(workdir)
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    MASKS_DIR.mkdir(parents=True, exist_ok=True)

    pairs = sorted(images_src.glob("*.jpg"))
    built: list[str] = []
    for i, ip in enumerate(pairs, 1):
        mp = masks_src / (ip.stem + ".png")
        if not mp.exists():
            print(f"[fetch_labeled_sar_data] no mask for {ip.name}; skipping")
            continue
        img = cv2.imread(str(ip), cv2.IMREAD_GRAYSCALE)
        oil = _oil_mask(mp)
        img512 = cv2.resize(img, (TILE_SIZE, TILE_SIZE), interpolation=cv2.INTER_AREA)
        oil512 = cv2.resize(oil, (TILE_SIZE, TILE_SIZE), interpolation=cv2.INTER_NEAREST)
        name = f"{i:04d}.png"
        cv2.imwrite(str(IMAGES_DIR / name), img512)
        cv2.imwrite(str(MASKS_DIR / name), oil512)
        built.append(name)

    split = {
        "name": "mediterranean-sar-oil-spill-krestininis",
        "source": f"kaggle:{DATASET_HANDLE}",
        "split": SPLIT,
        "size": TILE_SIZE,
        "oil_bgr": list(OIL_BGR),
        "image_ext": "png",
        "mask_ext": "png",
        "mask_semantics": "oil class only (cyan in source 5-class map), 0/255",
        "test": built,
    }
    (EVAL_DIR / "split.json").write_text(json.dumps(split, indent=2), encoding="utf-8")
    return built


def main() -> None:
    if not _token():
        print("[fetch_labeled_sar_data] No KAGGLE_API_TOKEN set; skipping dataset fetch.")
        print("[fetch_labeled_sar_data]   set KAGGLE_API_TOKEN=<KGAT_...> then re-run.")
        sys.exit(0)

    try:
        import cv2  # noqa: F401 - hard dependency for the conversion
    except ImportError:
        print("[fetch_labeled_sar_data] opencv (cv2) is required; "
              "install with: pip install -r ai/requirements.txt")
        sys.exit(0)

    with tempfile.TemporaryDirectory(prefix="oil-spill-ds-") as td:
        workdir = pathlib.Path(td)
        if not download_dataset(workdir):
            print("[fetch_labeled_sar_data] Dataset download skipped (offline / token?).")
            sys.exit(0)
        try:
            built = build_eval_layout(workdir)
        except FileNotFoundError as exc:
            print(f"[fetch_labeled_sar_data] {exc}")
            sys.exit(0)

    if not built:
        print("[fetch_labeled_sar_data] No tiles built.")
        sys.exit(0)
    print(f"[fetch_labeled_sar_data] Built {len(built)} test tiles -> {EVAL_DIR}")
    print(f"[fetch_labeled_sar_data] Layout ready for ai/notebooks/evaluate_model.ipynb")


if __name__ == "__main__":
    main()
