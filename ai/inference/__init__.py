"""Task 3.3 - segmentation model integration + fallback.

    from ai.inference import Segmenter, SpillPrediction
    from ai.inference.preprocess_sar import prepare

    segmenter = Segmenter.load()
    prediction = segmenter.predict(tile_vv_band, bounds_wgs84)
    mask, confidence, polygon = (
        prediction.mask,
        prediction.confidence,
        prediction.polygon,
    )
"""
from .oil_spill_segmenter import (
    HeuristicSegmenter,
    Segmenter,
    SpillPrediction,
    load_segmenter,
    mask_to_polygon,
    mask_to_polygons,
)
from .preprocess_sar import prepare, prepare_from_path, raw_vv_band

__all__ = [
    "HeuristicSegmenter",
    "Segmenter",
    "SpillPrediction",
    "load_segmenter",
    "mask_to_polygon",
    "mask_to_polygons",
    "prepare",
    "prepare_from_path",
    "raw_vv_band",
]