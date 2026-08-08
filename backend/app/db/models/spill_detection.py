"""Oil spill detection model."""
from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import (
    BigInteger,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..base import Base


class SpillDetection(Base):
    """A detected oil-slick footprint, from SAR analysis or a crowd report."""

    __tablename__ = "spill_detections"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    sar_scene_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("sar_scenes.id")
    )
    source: Mapped[str | None] = mapped_column(String(32))  # sar / report
    geometry: Mapped[Geometry] = mapped_column(
        Geometry(geometry_type="POLYGON", srid=4326, spatial_index=False), nullable=False
    )
    confidence: Mapped[float | None] = mapped_column(Float)  # 0..1
    area_m2: Mapped[float | None] = mapped_column(Float)     # slick footprint area
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'pending'")
    )

    __table_args__ = (
        Index("ix_spill_detections_geometry", "geometry", postgresql_using="gist"),
        Index("ix_spill_detections_sar_scene_id", "sar_scene_id"),
        Index("ix_spill_detections_detected_at", "detected_at"),
        Index("ix_spill_detections_status", "status"),
    )
