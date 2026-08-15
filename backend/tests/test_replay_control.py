"""Unit tests for the demo replay transport knobs (Task 6.7).

Pins the pure value-parsers of ``app.services.replay`` (no DB required): the
``app_settings`` JSONB value may arrive as a plain scalar (``4.0`` / ``true``)
or as a bucket dict (``{"REPLAY_SPEED": 4.0}``), exactly like the confidence
cutoff in ``app.services.confidence``.
"""
from __future__ import annotations

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.services.replay import (  # noqa: E402
    DEFAULT_REPLAY_PAUSED,
    DEFAULT_REPLAY_SPEED,
    REPLAY_PAUSED_KEY,
    REPLAY_SPEED_KEY,
    _bool_from_value,
    _speed_from_value,
)


def test_speed_plain_scalar() -> None:
    assert _speed_from_value(4.0) == 4.0


def test_speed_bucket_dict() -> None:
    assert _speed_from_value({REPLAY_SPEED_KEY: 8.0}) == 8.0


def test_speed_none_when_missing_or_garbage() -> None:
    assert _speed_from_value(None) is None
    assert _speed_from_value("n/a") is None
    assert _speed_from_value(0) is None
    assert _speed_from_value(-3.0) is None


def test_speed_clamped_to_sane_bounds() -> None:
    assert _speed_from_value(0.001) == 0.1
    assert _speed_from_value(10_000.0) == 64.0


def test_paused_true_variants() -> None:
    assert _bool_from_value(True) is True
    assert _bool_from_value(1) is True
    assert _bool_from_value("true") is True
    assert _bool_from_value({REPLAY_PAUSED_KEY: True}) is True


def test_paused_false_variants() -> None:
    assert _bool_from_value(False) is False
    assert _bool_from_value(0) is False
    assert _bool_from_value("no") is False
    assert _bool_from_value({REPLAY_PAUSED_KEY: False}) is False


def test_defaults_match_replay_script_cadence() -> None:
    # The settings API reports the script's historical default speed so an
    # un-touched replay keeps its pre-Task-6.7 pacing.
    assert DEFAULT_REPLAY_SPEED == 10.0
    assert DEFAULT_REPLAY_PAUSED is False