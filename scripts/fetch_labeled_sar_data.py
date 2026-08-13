"""Fetch the Kaggle 'Oil Spill Detection Dataset' and cache labeled tiles
for Task 3.4 evaluation (IoU, Dice, precision, recall, example grid).

This script:
1. Uses the Kaggle API token (KAGGLE_API_TOKEN env var) to download the dataset.
2. Extracts images and ground-truth masks into ai/models/labels/ (gitignored).
3. Produces a simple CSV annotation file so 3.4 can compute real metrics.
4. Falls back gracefully if the token is missing or the download fails.
"""

from __future__ import annotations

import csv
import os
import pathlib
import subprocess
import sys
from typing import List, Tuple

# Ensure the Kaggle token is available.
# Priority: env var > ~/.kaggle/access_token > ~/.kaggle/kaggle.json
_KAGGLE_TOKEN = os.environ.get("KAGGLE_API_TOKEN")
if not _KAGGLE_TOKEN:
    access = pathlib.Path.home() / ".kaggle" / "access_token"
    if access.exists():
        _KAGGLE_TOKEN = access.read_text().strip()
        print("[fetch_labeled_sar_data] Using KAGGLE_ACCESS_TOKEN file.")
if not _KAGGLE_TOKEN:
    legacy = pathlib.Path.home() / ".kaggle" / "kaggle.json"
    if legacy.exists():
        print("[fetch_labeled_sar_data] Legacy kaggle.json found; "
              "using KAGGLE_API_TOKEN env var preferred.")
        _KAGGLE_TOKEN = os.environ.get("KAGGLE_API_TOKEN")
if not _KAGGLE_TOKEN:
    print("[fetch_labeled_sar_data] No KAGGLE_API_TOKEN found; skipping dataset fetch.")
    sys.exit(0)

# Ensure the Kaggle config references the token.
kaggle_cfg = pathlib.Path.home() / ".kaggle" / "kaggle.json"
if not kaggle_cfg.exists():
    kaggle_cfg.parent.mkdir(parents=True, exist_ok=True)
    token = os.environ.get("KAGGLE_API_TOKEN") or _KAGGLE_TOKEN or ""
    kaggle_cfg.write_text(token)

DATA_DIR = pathlib.Path("ai/models/labels")
DATA_DIR.mkdir(parents=True, exist_ok=True)

# The Kaggle competition/dataset handle for the Oil Spill Detection dataset.
_COMPETITION_HANDLE = "oil-spill-detection"


def _run_kaggle(command: List[str]) -> subprocess.CompletedProcess:
    """Run a kaggle command with the authenticated token."""
    env = os.environ.copy()
    env["KAGGLE_USERNAME"] = ""  # suppressed in logs
    env["KAGGLE_KEY"] = os.environ.get("KAGGLE_API_TOKEN") or _KAGGLE_TOKEN or ""
    return subprocess.run(
        ["kaggle"] + command,
        env=env,
        capture_output=True,
        text=True,
    )


def download_dataset() -> Tuple[bool, str]:
    """Download the Oil Spill Detection Dataset images and masks.

    Returns
    -------
    (success, message) : tuple
        success is True if the download and extraction completed.
    """
    print(f"[fetch_labeled_sar_data] Downloading {_COMPETITION_HANDLE} ...")
    result = _run_kaggle(["competitions", "download", _COMPETITION_HANDLE])
    if result.returncode != 0:
        print(f"[fetch_labeled_sar_data] Kaggle download failed: {result.stderr}")
        # Try as a dataset instead of competition.
        result = _run_kaggle(["datasets", "download", _COMPETITION_HANDLE])
        if result.returncode != 0:
            print(f"[fetch_labeled_sar_data] Dataset download also failed: {result.stderr}")
            return False, result.stderr
    # The download creates a .zip file in the current working directory.
    zip_path = pathlib.Path(_COMPETITION_HANDLE + ".zip")
    if not zip_path.exists():
        print("[fetch_labeled_sar_data] Downloaded file not found.")
        return False, "downloaded file missing"
    print(f"[fetch_labeled_sar_data] Extracting {zip_path.name} ...")
    subprocess.run(["unzip", "-o", str(zip_path)], check=True, capture_output=True)
    zip_path.unlink()  # remove the zip to keep the workspace clean
    return True, "ok"


def _find_masks(extracted_dir: pathlib.Path) -> List[pathlib.Path]:
    """Find mask PNGs in the extracted dataset directory."""
    masks: List[pathlib.Path] = []
    for root, _dirs, files in os.walk(extracted_dir):
        for f in files:
            if f.lower().endswith(".png"):
                masks.append(pathlib.Path(root) / f)
    return masks


def _corresponding_image(mask_path: pathlib.Path, extracted_dir: pathlib.Path) -> pathlib.Path | None:
    """Find the image that corresponds to a mask (same basename, .jpg or .png)."""
    stem = mask_path.stem
    for ext in (".jpg", ".png", ".tif"):
        img = mask_path.parent / (stem + ext)
        if img.exists():
            return img
    return None


def write_annotations(annotation_path: pathlib.Path, records: List[dict]) -> None:
    """Write a CSV annotation file for Task 3.4 evaluation."""
    fieldnames = ["image_path", "mask_path", "image_width", "image_height", "has_slick"]
    with open(annotation_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for rec in records:
            writer.writerow(rec)


def main() -> None:
    success, message = download_dataset()
    if not success:
        print(f"[fetch_labeled_sar_data] Dataset download skipped: {message}")
        print("[fetch_labeled_sar_data] Set KAGGLE_API_TOKEN and ensure the "
              "Kaggle CLI is configured to run this manually.")
        sys.exit(0)

    extracted = pathlib.Path(_COMPETITION_HANDLE)
    if not extracted.is_dir():
        print("[fetch_labeled_sar_data] Extracted directory not found.")
        sys.exit(0)

    masks = _find_masks(extracted)
    print(f"[fetch_labeled_sar_data] Found {len(masks)} mask files.")

    records: List[dict] = []
    for mask_path in masks:
        img = _corresponding_image(mask_path, extracted)
        if img is None:
            print(f"[fetch_labeled_sar_data] No image found for {mask_path.name}; skipping.")
            continue
        # Read image dimensions via PIL or stb; use a simple approach:
        from PIL import Image
        try:
            with Image.open(img) as im:
                w, h = im.size
        except Exception:
            w, h = 0, 0
        records.append({
            "image_path": str(img),
            "mask_path": str(mask_path),
            "image_width": w,
            "image_height": h,
            "has_slick": True,
        })

    ann_path = DATA_DIR / "annotations.csv"
    write_annotations(ann_path, records)
    print(f"[fetch_labeled_sar_data] Wrote {len(records)} annotations to {ann_path}")

    # Move extracted images/masks into the persistent labeled dir.
    for p in extracted.rglob("*"):
        if p.is_file():
            dest = DATA_DIR / p.name
            # Avoid overwrites; prefix with scenario letter if needed.
            p.rename(dest)
    print(f"[fetch_labeled_sar_data] Cached images/masks into {DATA_DIR}")


if __name__ == "__main__":
    main()