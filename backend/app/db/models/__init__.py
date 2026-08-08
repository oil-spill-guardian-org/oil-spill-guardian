"""ORM models package.

Importing this package registers every table on ``Base.metadata`` so that
``metadata.create_all`` (and future migrations) see all of them.
"""
from .ais_position import AisPosition
from .alert import Alert
from .anomaly import Anomaly
from .app_setting import AppSetting
from .sar_scene import SarScene
from .spill_detection import SpillDetection
from .vessel import Vessel

__all__ = [
    "AisPosition",
    "Alert",
    "Anomaly",
    "AppSetting",
    "SarScene",
    "SpillDetection",
    "Vessel",
]
