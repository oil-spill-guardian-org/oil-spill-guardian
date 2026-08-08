"""Satellite SAR scene model."""
from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import BigInteger, DateTime, Float, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from ..base import Base


class SarScene(Base):
    """A satellite SAR (e.g. Sentinel-1) scene ingested for spill analysis."""

    __tablename__ = "sar_scenes"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # Provider scene identifier (e.g. S1A_IW_GRDH_1SDV_...).
    scene_id: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    platform: Mapped[str | None] = mapped_column(String(16))   # S1A / S1B
    sensor: Mapped[str | None] = mapped_column(String(32))     # IW / EW / ...
    footprint: Mapped[Geometry] = mapped_column(
        Geometry(geometry_type="POLYGON", srid=4326, spatial_index=False), nullable=False
    )
    sensed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    cloud_cover: Mapped[float | None] = mapped_column(Float)  # 0..1

    __table_args__ = (
        Index("ix_sar_scenes_footprint", "footprint", postgresql_using="gist"),
    )
