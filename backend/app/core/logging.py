"""Structured JSON logging to stdout (Task 5.1)."""
from __future__ import annotations

import json
import logging
import sys


class JsonFormatter(logging.Formatter):
    """Minimal stdlib formatter that renders one JSON object per line."""

    def format(self, record: logging.LogRecord) -> str:
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 - never let formatting crash logging
            message = str(record.msg)
        payload = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%SZ"),
            "level": record.levelname,
            "logger": record.name,
            "message": message,
        }
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload)


def configure_logging() -> None:
    """Point the root logger (and so every stdlib logger) at stdout in JSON."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.INFO)