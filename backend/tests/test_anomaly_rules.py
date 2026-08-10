"""Unit tests for the four anomaly rules (Task 2.2).

These exercise the pure ``check_*`` detectors with synthetic position series -
no database, no network. For each rule we prove the *trigger* case (a crafted
series that MUST fire) and the *false-positive guard* (a normal-traffic series
that MUST NOT fire).
"""
from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.services.anomaly_detector import (
    ANOMALY_RULES,
    PositionPoint,
    check_gone_dark,
    check_heading_change,
    check_speed_drop,
    check_sudden_stop,
    evaluate_vessel,
)

# An artificial, fully deterministic clock so the tests do not depend on "now".
BASE = datetime(2026, 1, 1, 6, 0, tzinfo=UTC)
MMSI = 419000001
LAT0, LON0 = 19.0, 72.8  # Mumbai demo box anchor


def _pts(items) -> list[PositionPoint]:
    """Build a time-ordered position series.

    Each item: ``(offset_min, lat, lon, speed_kn, course_deg, heading_deg)``.
    The ais_pos_id is the 1-based index so triggering columns are predictable.
    """
    out: list[PositionPoint] = []
    for i, (m, lat, lon, speed, course, heading) in enumerate(items, start=1):
        out.append(
            PositionPoint(
                ais_pos_id=i,
                mmsi=MMSI,
                lat=lat,
                lon=lon,
                speed=speed,
                course=course,
                heading=heading,
                recorded_at=BASE + timedelta(minutes=m),
            )
        )
    return out


# ---------------------------------------------------------------------------
# sudden_stop
# ---------------------------------------------------------------------------
def test_sudden_stop_fires_when_moving_vessel_halts():
    series = _pts(
        [
            (0, LAT0, LON0, 12.0, 90.0, 90.0),
            (3, LAT0, LON0, 12.2, 90.0, 90.0),
            (7, LAT0, LON0, 0.2, 90.0, 90.0),  # dead in the water
        ]
    )
    hits = check_sudden_stop(series, ANOMALY_RULES)
    assert len(hits) == 1
    hit = hits[0]
    assert hit.type == "sudden_stop"
    assert hit.severity == "high"
    assert hit.ais_pos_id == 3


def test_sudden_stop_not_flagged_for_drifting_or_stationary_vessel():
    series = _pts(
        [
            (0, LAT0, LON0, 1.5, None, None),
            (5, LAT0, LON0, 1.2, None, None),
            (10, LAT0, LON0, 0.9, None, None),  # never sailed above the floor
        ]
    )
    assert check_sudden_stop(series, ANOMALY_RULES) == []


def test_sudden_stop_not_flagged_when_keeping_sequence():
    series = _pts(
        [
            (0, LAT0, LON0, 9.0, 270.0, 270.0),
            (4, LAT0, LON0, 10.2, 270.0, 270.0),
            (8, LAT0, LON0, 9.8, 270.0, 270.0),
        ]
    )
    assert check_sudden_stop(series, ANOMALY_RULES) == []


# ---------------------------------------------------------------------------
# speed_drop
# ---------------------------------------------------------------------------
def test_speed_drop_fires_on_halving_within_five_minutes():
    series = _pts(
        [
            (0, LAT0, LON0, 20.0, 140.0, 140.0),
            (4, LAT0, LON0, 8.0, 140.0, 140.0),  # >50% loss, prior >5kn
        ]
    )
    hits = check_speed_drop(series, ANOMALY_RULES)
    assert len(hits) == 1
    assert hits[0].type == "speed_drop"
    assert hits[0].severity == "medium"
    assert hits[0].ais_pos_id == 2


def test_speed_drop_catches_a_gradual_washout_via_window():
    series = _pts(
        [
            (0, LAT0, LON0, 12.0, 90.0, 90.0),
            (1, LAT0, LON0, 11.0, 90.0, 90.0),
            (2, LAT0, LON0, 10.0, 90.0, 90.0),
            (4, LAT0, LON0, 5.0, 90.0, 90.0),  # 12 -> 5 = 58% loss
        ]
    )
    hits = check_speed_drop(series, ANOMALY_RULES)
    assert len(hits) == 1
    assert hits[0].ais_pos_id == 4


def test_no_speed_drop_for_small_change_or_low_prior_speed():
    small_change = _pts(
        [
            (0, LAT0, LON0, 12.0, 90.0, 90.0),
            (4, LAT0, LON0, 9.0, 90.0, 90.0),  # only 25% loss
        ]
    )
    low_prior = _pts(
        [
            (0, LAT0, LON0, 4.0, 90.0, 90.0),  # below the 5kn "before" floor
            (4, LAT0, LON0, 1.5, 90.0, 90.0),
        ]
    )
    assert check_speed_drop(small_change, ANOMALY_RULES) == []
    assert check_speed_drop(low_prior, ANOMALY_RULES) == []


# ---------------------------------------------------------------------------
# heading_change
# ---------------------------------------------------------------------------
def test_heading_change_fires_on_sharp_fast_turn():
    series = _pts(
        [
            (0, LAT0, LON0, 10.0, 90.0, 90.0),
            (1.5, LAT0, LON0, 10.0, 165.0, 165.0),  # 75 deg in 1.5 min @10kn
        ]
    )
    hits = check_heading_change(series, ANOMALY_RULES)
    assert len(hits) == 1
    assert hits[0].type == "heading_change"
    assert hits[0].severity == "low"
    assert hits[0].ais_pos_id == 2


def test_heading_change_uses_course_when_heading_missing():
    series = _pts(
        [
            (0, LAT0, LON0, 12.0, 300.0, None),
            (1, LAT0, LON0, 12.0, 40.0, None),  # 260/100 wrap -> 100 deg turn
        ]
    )
    hits = check_heading_change(series, ANOMALY_RULES)
    assert len(hits) == 1


def test_no_heading_change_for_steady_course_or_slow_speed():
    steady = _pts(
        [
            (0, LAT0, LON0, 10.0, 90.0, 90.0),
            (1, LAT0, LON0, 10.0, 92.0, 92.0),  # 2 deg drift
        ]
    )
    slow_turn = _pts(
        [
            (0, LAT0, LON0, 6.0, 90.0, 90.0),  # under the 8kn floor
            (1.5, LAT0, LON0, 6.0, 180.0, 180.0),
        ]
    )
    assert check_heading_change(steady, ANOMALY_RULES) == []
    assert check_heading_change(slow_turn, ANOMALY_RULES) == []


# ---------------------------------------------------------------------------
# gone_dark
# ---------------------------------------------------------------------------
# 10 kn * (40/60 h) * 1.852 km/(kn*h) = 12.35 km the vessel *should* have
# covered east while it was "dark". Longitude offset at 19 deg lat:
# 1 deg lon ~ 105 km, so 12.35 km ~ 0.1173 deg.
DRIFT_LON = LON0 + 0.35  # reappears ~36 km east -> 24 km off the projection
ON_TRACK_LON = LON0 + 0.1173  # reappears exactly on the dead-reckoned course


def _dark_series(reappear_lat, reappear_lon, gap_min):
    return _pts(
        [
            (0, LAT0, LON0, 10.0, 90.0, 90.0),  # last sign of life
            (gap_min, reappear_lat, reappear_lon, 10.0, 90.0, 90.0),
        ]
    )


def test_gone_dark_fires_when_gap_greater_than_30min_and_off_projection():
    series = _dark_series(LAT0, DRIFT_LON, 40)
    hits = check_gone_dark(series, ANOMALY_RULES)
    assert len(hits) == 1
    hit = hits[0]
    assert hit.type == "gone_dark"
    assert hit.severity == "high"
    assert hit.ais_pos_id == 2  # the re-appearing report triggered it


def test_gone_dark_ignored_when_reappears_on_the_dead_reckoned_track():
    series = _dark_series(LAT0, ON_TRACK_LON, 40)
    assert check_gone_dark(series, ANOMALY_RULES) == []


def test_gone_dark_ignored_with_short_gap():
    series = _dark_series(LAT0, DRIFT_LON, 20)  # under the 30min threshold
    assert check_gone_dark(series, ANOMALY_RULES) == []


# ---------------------------------------------------------------------------
# run-level behavior: one anomaly per event, state machine, tunable thresholds
# ---------------------------------------------------------------------------
def test_evaluate_vessel_does_not_refire_a_sustained_stop():
    stopped = _pts(
        [
            (0, LAT0, LON0, 12.0, 90.0, 90.0),
            (1, LAT0, LON0, 12.0, 90.0, 90.0),
            (2, LAT0, LON0, 0.4, 90.0, 90.0),  # stop detected
        ]
    )
    first, state = evaluate_vessel(stopped, ANOMALY_RULES, None)
    assert any(h.type == "sudden_stop" for h in first)

    # Still stopper -> same event, must not re-fire.
    still = _pts(
        [
            (2, LAT0, LON0, 0.4, 90.0, 90.0),
            (3, LAT0, LON0, 0.5, 90.0, 90.0),
            (4, LAT0, LON0, 0.2, 90.0, 90.0),
        ]
    )
    second, state2 = evaluate_vessel(still, ANOMALY_RULES, state)
    assert not any(h.type == "sudden_stop" for h in second)

    # Once it sails again the event is resolved -> next stop is a new event.
    _, state3 = evaluate_vessel(
        _pts(
            [
                (4, LAT0, LON0, 0.2, 90.0, 90.0),
                (5, LAT0, LON0, 10.0, 90.0, 90.0),  # underway again
            ]
        ),
        ANOMALY_RULES,
        state2,
    )
    assert state3.get("sudden_stop") is False


def test_thresholds_override_via_config():
    strict_rules = {**ANOMALY_RULES, "stop_speed_kn": 2.0}
    series = _pts(
        [
            (0, LAT0, LON0, 4.0, 90.0, 90.0),
            (2, LAT0, LON0, 1.5, 90.0, 90.0),  # below the raised 2.0kn bar
        ]
    )
    assert check_sudden_stop(series, ANOMALY_RULES) == []
    assert len(check_sudden_stop(series, strict_rules)) == 1


def test_anomaly_rules_expose_expected_threshold_keys():
    # The settings page (and the Tunable `app_settings` merge) rely on this
    # surface staying stable.
    expected = {
        "stop_speed_kn",
        "speed_drop_fraction",
        "speed_drop_window_min",
        "speed_drop_min_speed_kn",
        "heading_change_deg",
        "heading_change_window_min",
        "heading_change_min_speed_kn",
        "gone_dark_gap_min",
        "gone_dark_offset_km",
    }
    assert expected <= set(ANOMALY_RULES)