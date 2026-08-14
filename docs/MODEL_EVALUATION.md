# Model Evaluation — Task 3.4

## Status

**IMPLEMENTATION COMPLETE — EVALUATION BLOCKED by missing external assets.**

The Task 3.4 evaluation pipeline is fully implemented and tested. However, the
actual pretrained checkpoint and labeled evaluation dataset were **never supplied**
to this repository (verified exhaustively in git history, reflog, and fsck — see
§7). Per the task rules, **no metrics are fabricated**. The pipeline reports a
clean BLOCKED status and writes machine-readable results to
`docs/evaluation_results.json`.

---

## 1. Model Evaluated

| Property | Value |
|---|---|
| Architecture | U-Net (Task 3.3 `ai/inference/unet.py` — milesial key layout, 2-class binary) or `KerasConvUNet` (5-class mirror, `ai/inference/keras_unet.py`) |
| Checkpoint path | `ai/models/oil_spill_unet.pt` (torch state dict) |
| Checkpoint format | PyTorch `state_dict` (or `{"state_dict": ...}` wrapper) |
| Input shape | 3-channel (VV replicated to RGB), 512×512 |
| Preprocessing | `ai/inference/preprocess_sar.py`: VV→float[0,1] → replicate to 3 channels → z-score normalise (mean=0.5, std=0.25) |
| Output | per-class softmax; oil class index `1` |
| Prediction threshold | 0.5 (positive class probability ≥ 0.5 → spill) |
| Entry point | `Segmenter.load()` — auto-selects checkpoint or v1 heuristic fallback |

**Important:** In this build, `Segmenter.load()` returns the **v1 heuristic
fallback** (`HeuristicSegmenter`) when no checkpoint exists. The heuristic
thresholds the darkest 8% of the tile, applies a 5×5 elliptical morphological
opening, and keeps connected components ≥ 0.2% of the tile area. It is **not** a
trained model, so its numbers are not reported as "model metrics."

---

## 2. Dataset

| Property | Value |
|---|---|
| Dataset source | **Not supplied** — no labeled oil-spill dataset exists in the repository |
| Expected location | `ai/models/eval/{images/*.tif, masks/*.png, split.json}` |
| Image format | uint8 VV SAR tiles, 512×512 (Task 3.2 pipeline output) |
| Mask format | uint8 PNG, {0, 255} (0=background, 255=oil spill) |
| Split format | `split.json` = `{"train": [...], "val": [...], "test": [...]}` |
| Train count | — (no dataset) |
| Validation count | — (no dataset) |
| Test count | — (no dataset) |
| Valid test pairs | — (no dataset) |

**Test-only evaluation statement:** The evaluation script reads `split.json` and
uses **only** the `test` list. Train/val samples are never touched during
evaluation.

---

## 3. Metrics

The evaluation computes the following spill-class metrics (foreground = 1):

- **IoU** = TP / (TP + FP + FN)
- **Dice / F1** = 2·TP / (2·TP + FP + FN)
- **Precision** = TP / (TP + FP)
- **Recall** = TP / (TP + FN)
- **Pixel Accuracy** = (TP + TN) / (TP + FP + FN + TN)
- **False Alarm Rate** = FP / (FP + TN)

Aggregates are macro-averaged per tile. Empty-vs-empty tiles score 1.0 (no spill,
no false positive).

### Results

| Metric | Result |
|---|---:|
| IoU | BLOCKED — evaluation assets unavailable |
| Dice / F1 | BLOCKED — evaluation assets unavailable |
| Precision | BLOCKED — evaluation assets unavailable |
| Recall | BLOCKED — evaluation assets unavailable |
| Pixel Accuracy | BLOCKED — evaluation assets unavailable |
| False Alarm Rate | BLOCKED — evaluation assets unavailable |

No per-tile results are available (no test data).

---

## 4. Qualitative Results

**Grid:** `docs/evaluation_grid.png` — **not generated** (no real test data +
checkpoint available).

The evaluation grid is rendered by `scripts/evaluate_model.py::_render_grid()`
only when real test samples and a real checkpoint are available. It shows, for
each of 4–6 representative test tiles: SAR input, ground-truth mask, predicted
mask, and a GT/prediction overlay.

---

## 5. Failure Analysis

The following failure modes are **documented** (from `ai/model_card.md` §6) but
**not measured** (no test data available). They are the qualitative expectations
the evaluation grid is designed to surface once real data lands:

| Failure mode | Mechanism | Expected effect on metrics |
|---|---|---|
| **Small slicks / thin sheens** | Low contrast; percentile thresholding may miss them entirely | Recall drops on small-slick tiles |
| **Low-wind / calm sea** | Wind-shadow dark patches classify as slicks | Precision drops (false positives) |
| **Rain cells** | Attenuation produces dark smears in SAR | Precision drops (false positives) |
| **Algae / biogenic films** | Natural surface films match slick tone | Precision drops (false positives) |
| **Coastline / land** | Dark land features are not masked out yet (no land/ocean mask in this build) | Precision drops near coastlines |

Mitigations already in the segmenter: min-area filtering (0.2% of tile),
morphological clean-up, and a confidence score that reports how far the patch
sits below the threshold (low-wind fields score low and can be gated).

---

## 6. Conclusion

**Task 3.4 implementation is COMPLETE.** The evaluation pipeline
(`scripts/evaluate_model.py`), notebook (`ai/notebooks/evaluate_model.ipynb`),
tests (`ai/tests/test_model_evaluation.py`), and this report are all in place and
tested.

**Task 3.4 evaluation is BLOCKED** because the required external assets — the
pretrained checkpoint (`ai/models/oil_spill_unet.pt`) and the labeled evaluation
dataset (`ai/models/eval/`) — were never supplied to the repository. Real
metrics cannot be produced without them, and none are fabricated.

---

## 7. Asset Provenance Investigation (exhaustive)

The Task 3.3 code was added in a single commit (`375827b`) and never modified
since. A full history search confirms the weights/labels were **never supplied**
in any form:

| Check | Result |
|---|---|
| `git log --all -- ai/` | only `375827b` (Task 3.3) ever touched `ai/` |
| `git log --all -- scripts/download_pretrained_model.sh` | **empty** — the download script referenced by the model card was never committed |
| `git reflog --all` | only the initial clone (3 entries) — no local work, no stashes |
| `git fsck --full --no-reflogs --unreachable` | **empty** — no dangling/orphaned objects |
| `git log --all -S "oil_spill_unet.pt"` | only `375827b` (a *code reference*, not the file) |
| `git log --all -S "unet_sar_oil_spill.onnx"` | **empty** |
| `git log --all -S "MODEL_CHECKPOINT_URL"` | **empty** |
| `git log --all -S "KAGGLE_DATASET"` | **empty** |
| `git log --all -S "S1OilSpill"` | **empty** |
| `git log --all -S "ai/models/checkpoints"` | **empty** |
| `git log --all -S "ai/models/eval"` | **empty** |
| `git ls-tree` on all 21 remote branches | no branch contains any `.pt/.pth/.h5/.keras/.npy/.npz/.tif/.tiff` file |

**Verdict:** *"Task 3.3 implementation exists, but the actual pretrained weights
and labeled evaluation data were never supplied."*

---

## 8. Reproduction

```bash
# 1. Install dependencies
pip install -r ai/requirements.txt
pip install torch jupyter matplotlib  # optional, only for model inference + grid

# 2. Run the evaluation (CLI)
python scripts/evaluate_model.py

# 3. Or run the notebook
jupyter notebook ai/notebooks/evaluate_model.ipynb

# 4. Run the tests
python -m pytest ai/tests/test_model_evaluation.py -v
```

When the checkpoint and dataset are supplied, the script/notebook will:
1. Validate the checkpoint + dataset.
2. Read `split.json` and use **only** the `test` list.
3. Load the real Task 3.3 `Segmenter.load()` (no retraining).
4. Compute spill-class IoU / Dice / F1 / precision / recall / pixel accuracy / FPR.
5. Render the 4–6 tile grid to `docs/evaluation_grid.png`.
6. Write machine-readable results to `docs/evaluation_results.json`.

---

## 9. Files Changed (Task 3.4 only)

| File | Purpose |
|---|---|
| `scripts/evaluate_model.py` | Evaluation harness: asset validation, test-only split, real model inference, metrics, grid rendering, BLOCKED handling |
| `ai/notebooks/evaluate_model.ipynb` | Jupyter notebook that delegates to `scripts/evaluate_model.py` |
| `ai/tests/test_model_evaluation.py` | 15 tests: metric math, dataset validation, split selection, BLOCKED paths, JSON schema |
| `docs/MODEL_EVALUATION.md` | This report |
| `docs/evaluation_results.json` | Machine-readable BLOCKED status (generated by the script) |

No Task 3.3, frontend, or backend files were modified. No branch created, committed, pushed, or PR'd.
