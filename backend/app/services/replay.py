"""Replay control knobs (Task 6.7) — the demo presenter's transport state.

The Timeline page turns the replay into a story the presenter can narrate:
play/pause freezes the feed and speed buttons change the cadence. Both knobs
are persisted in ``app_settings`` so they survive page reloads and are shared
between the frontend (which writes them via ``PUT /api/settings``) and the
Task 7.1 replay script (which reads them live each tick):

* ``REPLAY_SPEED``  - multiplier for the replay cadence. When the key has never
  been written, :func:`load_replay_control` returns ``speed=None`` so the
  replay script falls back to its own ``--speed`` / scenario hint (preserving
  the pre-existing behaviour).
* ``REPLAY_PAUSED`` - ``True`` while the presenter has hit pause. The replay
  script holds between messages until this flips back.

The ``_*_from_value`` parsers mirror the tolerance of
``confidence._cutoff_from_value``: an ``app_settings`` value is stored as a
plain JSON scalar (``4.0`` / ``true``) but a bucket dict
(``{"REPLAY_SPEED": 4.0}``) is tolerated too.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import AppSetting

# Tunable keys persisted in ``app_settings`` (Task 5.1 settings store).
REPLAY_SPEED_KEY = "REPLAY_SPEED"
REPLAY_PAUSED_KEY = "REPLAY_PAUSED"

# Fallback used by the settings API / anything that must return a concrete
# number. Matches the replay script's historical default cadence.
DEFAULT_REPLAY_SPEED = 10.0
DEFAULT_REPLAY_PAUSED = False

# Sanity bounds so a stray value can never make the replay spin or crawl.
REPLAY_SPEED_MIN = 0.1
REPLAY_SPEED_MAX = 64.0


@dataclass(frozen=True)
class ReplayControl:
    """Effective replay transport state read from ``app_settings``.

    ``speed`` is ``None`` when ``REPLAY_SPEED`` was never persisted so callers
    (e.g. ``scripts/replay_ais.py``) can fall back to their own default.
    """

    speed: float | None
    paused: bool


def _speed_from_value(value: Any) -> float | None:
    """Extract a replay speed from a JSONB value (scalar or bucket dict)."""
    if isinstance(value, dict):
        value = value.get(REPLAY_SPEED_KEY)
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if parsed <= 0:
        return None
    return max(REPLAY_SPEED_MIN, min(REPLAY_SPEED_MAX, parsed))


def _bool_from_value(value: Any) -> bool:
    """Extract a paused flag from a JSONB value (scalar or bucket dict)."""
    if isinstance(value, dict):
        value = value.get(REPLAY_PAUSED_KEY, value)
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return False


async def load_replay_control(session: AsyncSession) -> ReplayControl:
    """Read both replay knobs from ``app_settings`` in one query.

    Missing/unparseable keys degrade to the defaults (``speed=None`` means
    "not set — caller decides", ``paused=False``).
    """
    rows = await session.execute(
        select(AppSetting).where(
            AppSetting.key.in_([REPLAY_SPEED_KEY, REPLAY_PAUSED_KEY])
        )
    )
    found: dict[str, Any] = {}
    for row in rows.scalars():
        found[row.key] = row.value

    speed: float | None = None
    if REPLAY_SPEED_KEY in found:
        speed = _speed_from_value(found[REPLAY_SPEED_KEY])
    paused = _bool_from_value(found[REPLAY_PAUSED_KEY]) if REPLAY_PAUSED_KEY in found else DEFAULT_REPLAY_PAUSED

    return ReplayControl(speed=speed, paused=paused)


async def load_replay_speed(session: AsyncSession) -> float:
    """Concrete speed for the settings API (default applied when unset)."""
    control = await load_replay_control(session)
    return control.speed if control.speed is not None else DEFAULT_REPLAY_SPEED


async def load_replay_paused(session: AsyncSession) -> bool:
    """Concrete paused flag for the settings API (default applied when unset)."""
    control = await load_replay_control(session)
    return control.paused