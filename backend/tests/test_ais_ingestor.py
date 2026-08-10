"""Unit tests for the AIS ingestor decoders (no DB required).

These exercise the pure decode functions that are shared by the live
websocket ingestor and the standalone ``ingest_message`` replay path.
"""
from __future__ import annotations

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.services.ais_ingestor import (
    _decode_position,
    _decode_static,
    _message_kind,
)


def _position_report() -> dict:
    return {
        "MetaType": "PositionReport",
        "MetaData": {"MMSI": 419000001},
        "Message": {
            "Type": 1,
            "MMSI": 419000001,
            "Latitude": 21.123456,
            "Longitude": 72.654321,
            "SpeedOverGround": 123,  # 0.1-knot units -> 12.3 knots
            "CourseOverGround": 3222,  # 0.1-degree units -> 322.2 deg
            "TrueHeading": 152,
            "RateOfTurn": 0,
        },
    }


def test_position_sog_cog_divided_by_ten():
    decoded = _decode_position(_position_report())
    assert decoded["speed"] == 12.3
    assert decoded["course"] == 322.2
    assert decoded["heading"] == 152.0
    assert decoded["mmsi"] == 419000001
    assert decoded["lat"] == 21.123456
    assert decoded["lon"] == 72.654321


def test_position_missing_fields_is_none():
    msg = _position_report()
    msg["Message"].pop("Latitude")
    assert _decode_position(msg) is None


def test_position_heading_511_means_unavailable():
    msg = _position_report()
    msg["Message"]["TrueHeading"] = 511
    assert _decode_position(msg)["heading"] is None


def test_static_name_at_padding_stripped():
    msg = {
        "MetaType": "ShipStaticData",
        "MetaData": {"MMSI": 419000001},
        "Message": {
            "MMSI": 419000001,
            "ShipName": "@@@@@@@@@@@WAILEA@@@@@@@@@@",
            "CallSign": "9V7777",
            "IMO": 9712345,
            "ShipType": 70,
        },
    }
    decoded = _decode_static(msg)
    assert decoded["name"] == "WAILEA"
    assert decoded["callsign"] == "9V7777"
    assert decoded["imo"] == 9712345
    assert decoded["ship_type"] == 70


def test_static_imo_zero_means_absent():
    msg = {
        "MetaType": "ShipStaticData",
        "MetaData": {"MMSI": 1},
        "Message": {"MMSI": 1, "ShipName": "SOMETHING", "IMO": 0},
    }
    decoded = _decode_static(msg)
    assert decoded["imo"] is None
    assert decoded["ship_type"] is None


def test_unknown_message_type_ignored():
    assert _message_kind({"MetaType": "Unknown", "Message": {}}) == "Unknown"
    assert _message_kind({"Message": {}}) == ""


def test_position_malformed_numeric_fields_do_not_crash():
    msg = _position_report()
    msg["Message"]["SpeedOverGround"] = "not-a-number"  # was None/10.0 TypeError
    msg["Message"]["CourseOverGround"] = None
    decoded = _decode_position(msg)
    assert decoded["speed"] is None
    assert decoded["course"] is None


def test_position_non_numeric_lat_dropped():
    msg = _position_report()
    msg["Message"]["Latitude"] = "oops"
    assert _decode_position(msg) is None


def test_position_non_numeric_mmsi_dropped():
    msg = _position_report()
    msg["Message"]["MMSI"] = "abcd"
    assert _decode_position(msg) is None
