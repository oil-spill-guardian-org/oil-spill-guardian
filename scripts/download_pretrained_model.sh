#!/usr/bin/env bash
# Download the pretrained SAR oil-spill segmentation checkpoint (Task 3.3).
#
# Strategy (in priority order):
#   1. kagglehub model download for a Kaggle 'Oil Spill Detection' U-Net
#      checkpoint handle (requires ~/.kaggle/kaggle.json or KAGGLE_USERNAME/
#      KAGGLE_KEY). Set KAGGLE_MODEL_HANDLE to your checkpoint's handle.
#   2. Manual fallback: download the known open-source 5-class U-Net checkpoint
#      (Hugging Face 'sahilvishwa2108/oil-spill-detection-models') with curl.
#
# Results land in ai/models/oil_spill_unet.pt and are git-ignored.
#
# Notes on the .h5/.keras -> .pt step
# -----------------------------------
# The community checkpoints for this domain ship as TensorFlow Keras (.h5/
# .keras, 256x256 RGB input). The repo's Segmenter loads PyTorch .pt weight
# files, so after a manual download you must convert the weights once. See
# ai/model_card.md ("Swap-in playbook") for the snippet.
#
# Usage:
#   scripts/download_pretrained_model.sh                     # manual fallback
#   KAGGLE_MODEL_HANDLE="user/model/handle" \
#     scripts/download_pretrained_model.sh                   # kagglehub path
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODELS_DIR="$REPO_ROOT/ai/models"
TARGET="$MODELS_DIR/oil_spill_unet.pt"
KEEP_RAW_DIR="$MODELS_DIR/sources"

mkdir -p "$MODELS_DIR" "$KEEP_RAW_DIR"

log() { printf '[download] %s\n' "$*"; }

if [[ -f "$TARGET" ]]; then
  log "checkpoint already present: $TARGET (skipping)"
  exit 0
fi

# --- Path 1: kagglehub -----------------------------------------------------
HANDLE="${KAGGLE_MODEL_HANDLE:-}"
if [[ -n "$HANDLE" ]]; then
  log "downloading model '$HANDLE' via kagglehub"
  python - <<PY
import kagglehub
handle = "$HANDLE"
try:
    p = kagglehub.model_download(handle)
except AttributeError:
    p = kagglehub.dataset_download(handle)
print("downloaded to:", p)
PY
  # kagglehub prints its cache path to stdout; pick the newest candidate file.
  RAW="$(find "$HOME/.cache/kagglehub" -type f \( -name '*.pt' -o -name '*.pth' \
    -o -name '*.h5' -o -name '*.keras' \) -printf '%T@ %p\n' 2>/dev/null \
    | sort -nr | head -n1 | cut -d' ' -f2-)"
  if [[ -z "$RAW" ]]; then
    log "kagglehub cached no weight file; falling back to manual download"
  else
    cp "$RAW" "$KEEP_RAW_DIR/$(basename "$RAW")"
    if [[ "$RAW" == *.pt || "$RAW" == *.pth ]]; then
      cp "$RAW" "$TARGET"
      log "installed checkpoint -> $TARGET"
      exit 0
    fi
    log "downloaded Keras weights: $RAW"
    log "conversion to .pt required - see ai/model_card.md 'Swap-in playbook'"
    exit 0
  fi
fi

# --- Path 2: manual fallback (Hugging Face, MIT-licensed) -------------------
if ! command -v curl >/dev/null 2>&1; then
  log "curl not found and no KAGGLE_MODEL_HANDLE set; nothing downloaded."
  log "Place a .pt weights file at $TARGET and the Segmenter will use it."
  exit 0
fi

BASE_URL="https://huggingface.co/sahilvishwa2108/oil-spill-detection-models/resolve/main"
# Known checkpoint files in that repo: unet_final_model.h5 / deeplab_final_model.h5
for f in unet_final_model.h5 deeplab_final_model.h5; do
  log "fetching $f from Hugging Face..."
  if curl -fL --retry 3 -o "$KEEP_RAW_DIR/$f" "$BASE_URL/$f"; then
    log "saved $KEEP_RAW_DIR/$f"
  else
    log "failed to fetch $f"
    continue
  fi
done

if compgen -G "$KEEP_RAW_DIR/*.h5" > /dev/null; then
  log "Keras checkpoints downloaded to $KEEP_RAW_DIR"
  log "Convert one of them to 'ai/models/oil_spill_unet.pt' with the snippet"
  log "in ai/model_card.md, then Segmenter.load() will stop using the fallback."
else
  log "manual download produced no weights (offline?) - the heuristic fallback"
  log "still drives the demo. Place a .pt checkpoint at $TARGET when available."
fi