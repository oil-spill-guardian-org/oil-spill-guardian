"""Tests for the Task 3.4 evaluation harness (scripts/evaluate_model.py).

These tests exercise the evaluation *logic* — metric math, dataset validation,
split selection, and the BLOCKED path — using tiny synthetic arrays ONLY for
verifying the mathematical functions. They do NOT require a real checkpoint or
real labeled data, and they do NOT produce fake Task 3.4 evaluation results.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

# Make scripts/ importable.
REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from scripts.evaluate_model import (
    average_metrics,
    compute_metrics,
    run_evaluation,
    validate_assets,
    validate_test_pairs,
)


# ---------------------------------------------------------------------------
# Metric math (tiny synthetic arrays — testing the functions, not real data)
# ---------------------------------------------------------------------------
def test_compute_metrics_perfect_match():
    gt = np.array([[1, 1, 0], [1, 1, 0], [0, 0, 0]], dtype=np.uint8)
    pred = gt.copy()
    m = compute_metrics(pred, gt)
    assert m["tp"] == 4
    assert m["fp"] == 0
    assert m["fn"] == 0
    assert m["tn"] == 5
    assert m["iou"] == 1.0
    assert m["dice"] == 1.0
    assert m["precision"] == 1.0
    assert m["recall"] == 1.0
    assert m["pixel_accuracy"] == 1.0
    assert m["false_alarm_rate"] == 0.0


def test_compute_metrics_all_wrong():
    gt = np.array([[1, 1], [0, 0]], dtype=np.uint8)
    pred = np.array([[0, 0], [1, 1]], dtype=np.uint8)
    m = compute_metrics(pred, gt)
    assert m["tp"] == 0
    assert m["fp"] == 2
    assert m["fn"] == 2
    assert m["tn"] == 0
    assert m["iou"] == 0.0
    assert m["dice"] == 0.0
    assert m["precision"] == 0.0
    assert m["recall"] == 0.0
    assert m["pixel_accuracy"] == 0.0
    assert m["false_alarm_rate"] == 1.0


def test_compute_metrics_partial_overlap():
    # 2x2: gt=[1,1;0,0], pred=[1,0;1,0]
    gt = np.array([[1, 1], [0, 0]], dtype=np.uint8)
    pred = np.array([[1, 0], [1, 0]], dtype=np.uint8)
    m = compute_metrics(pred, gt)
    assert m["tp"] == 1  # top-left
    assert m["fp"] == 1  # bottom-left
    assert m["fn"] == 1  # top-right
    assert m["tn"] == 1  # bottom-right
    assert m["iou"] == pytest.approx(1 / 3)
    assert m["dice"] == pytest.approx(0.5)
    assert m["precision"] == pytest.approx(0.5)
    assert m["recall"] == pytest.approx(0.5)


def test_compute_metrics_empty_vs_empty():
    gt = np.zeros((4, 4), dtype=np.uint8)
    pred = np.zeros((4, 4), dtype=np.uint8)
    m = compute_metrics(pred, gt)
    assert m["iou"] == 1.0  # no spill, no false positive => perfect
    assert m["dice"] == 1.0
    assert m["precision"] == 0.0  # no TP, no FP => 0
    assert m["recall"] == 0.0  # no TP, no FN => 0


def test_compute_metrics_accepts_255_values():
    """The segmenter outputs {0, 255} masks; any nonzero must count as foreground."""
    gt = np.array([[255, 255], [0, 0]], dtype=np.uint8)
    pred = np.array([[255, 0], [255, 0]], dtype=np.uint8)
    m = compute_metrics(pred, gt)
    assert m["tp"] == 1
    assert m["fp"] == 1
    assert m["fn"] == 1
    assert m["tn"] == 1


def test_average_metrics_macro():
    rows = [
        {"iou": 1.0, "dice": 1.0, "precision": 1.0, "recall": 1.0,
         "pixel_accuracy": 1.0, "false_alarm_rate": 0.0},
        {"iou": 0.0, "dice": 0.0, "precision": 0.0, "recall": 0.0,
         "pixel_accuracy": 0.5, "false_alarm_rate": 1.0},
    ]
    agg = average_metrics(rows)
    assert agg["iou"] == pytest.approx(0.5)
    assert agg["dice"] == pytest.approx(0.5)
    assert agg["precision"] == pytest.approx(0.5)
    assert agg["recall"] == pytest.approx(0.5)
    assert agg["n_tiles"] == 2.0


def test_average_metrics_empty():
    agg = average_metrics([])
    assert agg["n_tiles"] == 0.0
    assert agg["iou"] == 0.0


# ---------------------------------------------------------------------------
# Dataset / checkpoint validation
# ---------------------------------------------------------------------------
def test_validate_assets_missing_everything(tmp_path):
    status = validate_assets(tmp_path / "nonexistent.pt", tmp_path / "nonexistent_eval")
    assert not status.checkpoint_ok
    assert not status.dataset_ok
    assert len(status.missing) >= 3  # checkpoint + split + images + masks


def test_validate_assets_checkpoint_only(tmp_path):
    ckpt = tmp_path / "model.pt"
    ckpt.write_bytes(b"fake")
    status = validate_assets(ckpt, tmp_path / "eval")
    assert status.checkpoint_ok
    assert not status.dataset_ok
    assert any("checkpoint" not in m for m in status.missing)  # checkpoint is OK


def test_validate_assets_full_dataset(tmp_path):
    ckpt = tmp_path / "model.pt"
    ckpt.write_bytes(b"fake")
    eval_dir = tmp_path / "eval"
    (eval_dir / "images").mkdir(parents=True)
    (eval_dir / "masks").mkdir(parents=True)
    (eval_dir / "split.json").write_text(json.dumps({
        "train": ["t1", "t2"],
        "val": ["v1"],
        "test": ["s1", "s2", "s3"],
    }))
    status = validate_assets(ckpt, eval_dir)
    assert status.checkpoint_ok
    assert status.dataset_ok
    assert status.train_count == 2
    assert status.val_count == 1
    assert status.test_count == 3
    assert status.test_ids == ["s1", "s2", "s3"]


def test_validate_test_pairs(tmp_path):
    imgs = tmp_path / "images"
    masks = tmp_path / "masks"
    imgs.mkdir()
    masks.mkdir()
    (imgs / "s1.tif").write_bytes(b"x")
    (masks / "s1.png").write_bytes(b"x")
    (imgs / "s2.tif").write_bytes(b"x")
    # s2 has no mask
    (imgs / "s3.tif").write_bytes(b"x")
    (masks / "s3.png").write_bytes(b"x")
    valid, invalid = validate_test_pairs(["s1", "s2", "s3"], imgs, masks)
    assert valid == 2
    assert len(invalid) == 1
    assert "s2" in invalid[0]


# ---------------------------------------------------------------------------
# run_evaluation BLOCKED paths (no real checkpoint/data needed)
# ---------------------------------------------------------------------------
def test_run_evaluation_blocked_missing_checkpoint(tmp_path):
    """No checkpoint and no dataset → BLOCKED, no metrics fabricated."""
    result = run_evaluation(tmp_path / "nope.pt", tmp_path / "nope_eval")
    assert result["status"] == "BLOCKED"
    assert result["metrics"] == {}
    assert result["per_tile"] == []
    assert "missing_assets" in result


def test_run_evaluation_blocked_missing_dataset(tmp_path):
    """Checkpoint present but no dataset → BLOCKED."""
    ckpt = tmp_path / "model.pt"
    ckpt.write_bytes(b"fake")
    result = run_evaluation(ckpt, tmp_path / "nope_eval")
    assert result["status"] == "BLOCKED"
    assert result["metrics"] == {}
    assert result["per_tile"] == []


def test_run_evaluation_blocked_no_valid_test_pairs(tmp_path):
    """Dataset structure present but no actual test image/mask pairs → BLOCKED."""
    ckpt = tmp_path / "model.pt"
    ckpt.write_bytes(b"fake")
    eval_dir = tmp_path / "eval"
    (eval_dir / "images").mkdir(parents=True)
    (eval_dir / "masks").mkdir(parents=True)
    (eval_dir / "split.json").write_text(json.dumps({
        "train": [], "val": [], "test": ["missing1", "missing2"],
    }))
    result = run_evaluation(ckpt, eval_dir)
    assert result["status"] == "BLOCKED"
    assert result["valid_test_pairs"] == 0
    assert result["metrics"] == {}


def test_run_evaluation_results_json_schema(tmp_path):
    """The BLOCKED result has a stable, machine-readable schema."""
    result = run_evaluation(tmp_path / "nope.pt", tmp_path / "nope_eval")
    assert "status" in result
    assert "checkpoint" in result
    assert "eval_dir" in result
    assert "metrics" in result
    assert "per_tile" in result
    # Must be JSON-serializable
    json.dumps(result)
