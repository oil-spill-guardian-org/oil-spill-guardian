#!/usr/bin/env python3
"""Task 3.4 — Evaluation harness for the Task 3.3 oil-spill segmenter.

Runs the **existing** Task 3.3 segmenter (`Segmenter.load()`) **as-is** on the
held-out **TEST** split only — no retraining, no weight modification.

The script is *asset-aware*: if the pretrained checkpoint and/or the labeled
evaluation dataset are absent, it exits cleanly with a clear BLOCKED status and
writes a machine-readable `docs/evaluation_results.json` describing exactly which
assets are missing. It never fabricates metrics.

Expected dataset layout (documented contract):

    ai/models/eval/
      images/             # {id}.tif   uint8 VV tiles (512x512, Task 3.2 pipeline)
      masks/              # {id}.png   uint8 ground-truth spill mask {0, 255}
      split.json          # {"train": [...], "val": [...], "test": [...]}

Checkpoint:

    ai/models/oil_spill_unet.pt   (torch state dict, U-Net key layout)

Usage:

    python scripts/evaluate_model.py
    python scripts/evaluate_model.py --checkpoint ai/models/oil_spill_unet.pt
    python scripts/evaluate_model.py --eval-dir ai/models/eval
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

# ---------------------------------------------------------------------------
# Path resolution — works from repo root or from scripts/
# ---------------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parent.parent
if not (REPO_ROOT / "ai").is_dir():
    # Walk up until we find the repo root.
    for parent in Path(__file__).resolve().parents:
        if (parent / "ai").is_dir() and (parent / "backend").is_dir():
            REPO_ROOT = parent
            break

DEFAULT_CHECKPOINT = REPO_ROOT / "ai" / "models" / "oil_spill_unet.pt"
DEFAULT_EVAL_DIR = REPO_ROOT / "ai" / "models" / "eval"
RESULTS_PATH = REPO_ROOT / "docs" / "evaluation_results.json"
GRID_PATH = REPO_ROOT / "docs" / "evaluation_grid.png"


# ---------------------------------------------------------------------------
# Dependency guard — clear message if the ML stack is missing
# ---------------------------------------------------------------------------
def _check_deps() -> list[str]:
    """Return a list of missing optional dependencies (empty if all present)."""
    missing = []
    for mod in ("numpy", "cv2", "shapely", "rasterio"):
        try:
            __import__(mod)
        except ImportError:
            missing.append(mod)
    return missing


# ---------------------------------------------------------------------------
# Metrics (spill class, foreground = 1)
# ---------------------------------------------------------------------------
def compute_metrics(mask_pred: np.ndarray, mask_gt: np.ndarray) -> dict[str, float]:
    """Spill-class IoU, Dice/F1, precision, recall, pixel accuracy, FPR.

    Inputs are (H, W) with foreground = 1 (any nonzero = positive).
    """
    pred = (np.asarray(mask_pred) > 0).astype(np.uint8)
    gt = (np.asarray(mask_gt) > 0).astype(np.uint8)
    tp = int(np.logical_and(pred == 1, gt == 1).sum())
    fp = int(np.logical_and(pred == 1, gt == 0).sum())
    fn = int(np.logical_and(pred == 0, gt == 1).sum())
    tn = int(np.logical_and(pred == 0, gt == 0).sum())

    total = tp + fp + fn + tn
    union = tp + fp + fn
    iou = tp / union if union else 1.0  # empty-vs-empty => perfect
    dice = 2 * tp / (2 * tp + fp + fn) if (2 * tp + fp + fn) else 1.0
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    pixel_acc = (tp + tn) / total if total else 0.0
    fpr = fp / (fp + tn) if (fp + tn) else 0.0  # false alarm rate
    return {
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "iou": float(iou), "dice": float(dice),
        "precision": float(prec), "recall": float(rec),
        "pixel_accuracy": float(pixel_acc),
        "false_alarm_rate": float(fpr),
    }


def average_metrics(rows: list[dict[str, float]]) -> dict[str, float]:
    """Macro-average across tiles (each tile weighted equally)."""
    keys = ("iou", "dice", "precision", "recall", "pixel_accuracy", "false_alarm_rate")
    out: dict[str, float] = {}
    for k in keys:
        vals = [r[k] for r in rows]
        out[k] = float(np.mean(vals)) if vals else 0.0
    out["n_tiles"] = float(len(rows))
    return out


# ---------------------------------------------------------------------------
# Dataset / checkpoint validation
# ---------------------------------------------------------------------------
@dataclass
class AssetStatus:
    checkpoint_ok: bool = False
    dataset_ok: bool = False
    missing: list[str] = field(default_factory=list)
    checkpoint_path: str = ""
    eval_dir: str = ""
    test_ids: list[str] = field(default_factory=list)
    train_count: int = 0
    val_count: int = 0
    test_count: int = 0
    valid_test_pairs: int = 0
    invalid_test: list[str] = field(default_factory=list)
    model_name: str = ""
    uses_fallback: bool = False
    error: str = ""


def validate_assets(checkpoint: Path, eval_dir: Path) -> AssetStatus:
    """Check that the checkpoint and labeled dataset exist and are well-formed."""
    status = AssetStatus(
        checkpoint_path=str(checkpoint),
        eval_dir=str(eval_dir),
    )

    # --- Checkpoint ---
    if not checkpoint.is_file():
        status.missing.append(f"checkpoint: {checkpoint}")
    else:
        status.checkpoint_ok = True

    # --- Dataset ---
    split_path = eval_dir / "split.json"
    imgs = eval_dir / "images"
    masks = eval_dir / "masks"
    if not split_path.is_file():
        status.missing.append(f"split.json: {split_path}")
    if not imgs.is_dir():
        status.missing.append(f"images dir: {imgs}")
    if not masks.is_dir():
        status.missing.append(f"masks dir: {masks}")

    if split_path.is_file() and imgs.is_dir() and masks.is_dir():
        status.dataset_ok = True
        try:
            split = json.loads(split_path.read_text())
            status.train_count = len(split.get("train", []))
            status.val_count = len(split.get("val", []))
            status.test_count = len(split.get("test", []))
            status.test_ids = list(split.get("test", []))
        except (json.JSONDecodeError, KeyError) as exc:
            status.missing.append(f"split.json parse error: {exc}")
            status.dataset_ok = False

    return status


def validate_test_pairs(test_ids: list[str], imgs: Path, masks: Path) -> tuple[int, list[str]]:
    """Return (valid_count, invalid_ids) for the test split."""
    invalid = []
    valid = 0
    for tid in test_ids:
        if not (imgs / f"{tid}.tif").is_file():
            invalid.append(f"{tid} (missing image)")
            continue
        if not (masks / f"{tid}.png").is_file():
            invalid.append(f"{tid} (missing mask)")
            continue
        valid += 1
    return valid, invalid


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------
def run_evaluation(
    checkpoint: Path,
    eval_dir: Path,
    threshold: float = 0.5,
) -> dict[str, Any]:
    """Run the real Task 3.3 segmenter on the TEST split only.

    Returns a results dict. If assets are missing, returns a BLOCKED result.
    """
    # --- Asset validation (checked first so missing-data is reported
    #     even when the ML runtime is not installed) ---
    status = validate_assets(checkpoint, eval_dir)
    if not status.checkpoint_ok or not status.dataset_ok:
        return {
            "status": "BLOCKED",
            "reason": "evaluation assets unavailable",
            "missing_assets": status.missing,
            "checkpoint": str(checkpoint),
            "eval_dir": str(eval_dir),
            "checkpoint_exists": status.checkpoint_ok,
            "dataset_exists": status.dataset_ok,
            "metrics": {},
            "per_tile": [],
            "note": (
                "No metrics are reported because the pretrained checkpoint and/or "
                "labeled evaluation dataset are not present. Per the task rules, "
                "no metrics are fabricated."
            ),
        }

    # --- Validate test pairs ---
    imgs = eval_dir / "images"
    masks = eval_dir / "masks"
    valid_count, invalid = validate_test_pairs(status.test_ids, imgs, masks)
    status.valid_test_pairs = valid_count
    status.invalid_test = invalid

    if valid_count == 0:
        return {
            "status": "BLOCKED",
            "reason": "no valid test image/mask pairs",
            "checkpoint": str(checkpoint),
            "eval_dir": str(eval_dir),
            "test_count": status.test_count,
            "valid_test_pairs": 0,
            "invalid_test": status.invalid_test,
            "metrics": {},
            "per_tile": [],
        }

    # --- Dependency check (only needed when we are about to run inference) ---
    missing_deps = _check_deps()
    if missing_deps:
        return {
            "status": "BLOCKED",
            "reason": "missing Python dependencies",
            "missing_dependencies": missing_deps,
            "install_command": "pip install -r ai/requirements.txt && pip install torch jupyter matplotlib",
            "metrics": {},
            "per_tile": [],
            "checkpoint": str(checkpoint),
            "eval_dir": str(eval_dir),
        }

    # --- Load the real Task 3.3 segmenter (as-is, no retraining) ---
    from ai.inference.oil_spill_segmenter import Segmenter

    segmenter = Segmenter.load(str(checkpoint), require_checkpoint=True)
    status.model_name = segmenter.model_name
    status.uses_fallback = segmenter.uses_fallback

    # --- Run on TEST split only ---
    import rasterio
    from PIL import Image

    per_tile: list[dict[str, Any]] = []
    grid_samples: list[dict[str, Any]] = []

    for tid in status.test_ids:
        tile_path = imgs / f"{tid}.tif"
        gt_path = masks / f"{tid}.png"
        if not tile_path.is_file() or not gt_path.is_file():
            continue

        pred = segmenter.predict(None, None, tile_path=str(tile_path), scene_id=tid)
        with rasterio.open(str(tile_path)) as ds:
            image = np.asarray(ds.read(1))
        gt = (np.asarray(Image.open(gt_path).convert("L")) > 0).astype(np.uint8)
        pm = (pred.mask > 0).astype(np.uint8)

        m = compute_metrics(pm, gt)
        m["tile_id"] = tid
        m["confidence"] = float(pred.confidence)
        m["used_fallback"] = bool(pred.used_fallback)
        per_tile.append(m)

        if len(grid_samples) < 6:
            grid_samples.append({
                "tile_id": tid,
                "image": image,
                "gt": gt,
                "pred": pm,
                "confidence": float(pred.confidence),
                "metrics": m,
            })

    agg = average_metrics(per_tile)

    # --- Generate evaluation grid ---
    grid_path = None
    if grid_samples:
        grid_path = _render_grid(grid_samples, GRID_PATH)

    return {
        "status": "COMPLETE",
        "checkpoint": str(checkpoint),
        "model_name": status.model_name,
        "uses_fallback": status.uses_fallback,
        "eval_dir": str(eval_dir),
        "dataset": {
            "train_count": status.train_count,
            "val_count": status.val_count,
            "test_count": status.test_count,
            "valid_test_pairs": valid_count,
            "invalid_test": status.invalid_test,
        },
        "preprocessing": "Task 3.3 Segmenter.load() + preprocess_sar.prepare() (VV→3-channel z-score, 512x512)",
        "threshold": threshold,
        "metrics": {
            "iou": agg["iou"],
            "dice": agg["dice"],
            "precision": agg["precision"],
            "recall": agg["recall"],
            "pixel_accuracy": agg["pixel_accuracy"],
            "false_alarm_rate": agg["false_alarm_rate"],
            "n_test_tiles": int(agg["n_tiles"]),
        },
        "per_tile": per_tile,
        "evaluation_grid": str(grid_path) if grid_path else None,
    }


def _render_grid(samples: list[dict[str, Any]], out_path: Path) -> Path | None:
    """Render a 4–6 tile grid: SAR input | GT | prediction | overlay."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return None

    n = len(samples)
    fig, axes = plt.subplots(n, 4, figsize=(16, 4 * n))
    if n == 1:
        axes = axes[None, :]
    for i, s in enumerate(samples):
        img = s["image"]
        gt = s["gt"]
        pred = s["pred"]
        # Overlay: GT in green, prediction in red (alpha blend on the SAR tile)
        overlay = np.stack([pred.astype(float), gt.astype(float), np.zeros_like(pred, dtype=float)], axis=-1)
        overlay = np.clip(overlay, 0, 1)

        axes[i, 0].imshow(img, cmap="gray")
        axes[i, 0].set_title(f"{s['tile_id']} · SAR input")
        axes[i, 1].imshow(gt, cmap="gray")
        axes[i, 1].set_title("Ground truth")
        axes[i, 2].imshow(pred, cmap="gray")
        axes[i, 2].set_title(f"Prediction (conf {s['confidence']:.2f})")
        axes[i, 3].imshow(img, cmap="gray")
        axes[i, 3].imshow(overlay, alpha=0.4)
        axes[i, 3].set_title("Overlay (GT=green, pred=red)")
        for ax in axes[i]:
            ax.axis("off")
    plt.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(out_path, dpi=110, bbox_inches="tight")
    plt.close(fig)
    return out_path


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main() -> int:
    parser = argparse.ArgumentParser(description="Task 3.4 — evaluate the Task 3.3 oil-spill segmenter")
    parser.add_argument("--checkpoint", type=Path, default=DEFAULT_CHECKPOINT,
                        help="Path to the pretrained checkpoint (default: ai/models/oil_spill_unet.pt)")
    parser.add_argument("--eval-dir", type=Path, default=DEFAULT_EVAL_DIR,
                        help="Path to the labeled eval dataset (default: ai/models/eval)")
    parser.add_argument("--threshold", type=float, default=0.5,
                        help="Prediction threshold for the model's positive class (default: 0.5)")
    parser.add_argument("--results", type=Path, default=RESULTS_PATH,
                        help="Where to write machine-readable results JSON")
    args = parser.parse_args()

    results = run_evaluation(args.checkpoint, args.eval_dir, threshold=args.threshold)

    # Always write results JSON (even when BLOCKED, so the status is machine-readable)
    args.results.parent.mkdir(parents=True, exist_ok=True)
    args.results.write_text(json.dumps(results, indent=2, default=str))
    print(f"Results written to: {args.results}")

    if results["status"] == "BLOCKED":
        print("\n=== EVALUATION BLOCKED ===")
        print(f"Reason: {results['reason']}")
        if "missing_assets" in results:
            for a in results["missing_assets"]:
                print(f"  - missing: {a}")
        if "missing_dependencies" in results:
            print(f"  - missing deps: {results['missing_dependencies']}")
            print(f"  - install: {results['install_command']}")
        print("\nNo metrics are reported (would be fabricated).")
        print("See docs/MODEL_EVALUATION.md for the full blocker report.")
        return 2  # non-zero exit signals blocked, not an error

    print("\n=== EVALUATION COMPLETE ===")
    print(f"Checkpoint: {results['checkpoint']} ({results['model_name']})")
    print(f"Test tiles: {results['dataset']['valid_test_pairs']}")
    m = results["metrics"]
    print(f"IoU:              {m['iou']:.4f}")
    print(f"Dice/F1:          {m['dice']:.4f}")
    print(f"Precision:        {m['precision']:.4f}")
    print(f"Recall:           {m['recall']:.4f}")
    print(f"Pixel Accuracy:   {m['pixel_accuracy']:.4f}")
    print(f"False Alarm Rate: {m['false_alarm_rate']:.4f}")
    if results.get("evaluation_grid"):
        print(f"Grid: {results['evaluation_grid']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
