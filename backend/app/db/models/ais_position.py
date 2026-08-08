"""Raw AIS position report model."""
from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import BigInteger, DateTime, Float, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from ..base import Base


class AisPosition(Base):
    """A single decoded AIS position report for a vessel."""

    __tablename__ = "ais_positions"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    mmsi: Mapped[int] = mapped_column(BigInteger, nullable=False)
    geom: Mapped[Geometry] = mapped_column(
        Geometry(geometry_type="POINT", srid=4326, spatial_index=False), nullable=False
    )
    speed: Mapped[float | None] = mapped_column(Float)       # SOG knots
    course: Mapped[float | None] = mapped_column(Float)      # COG degrees
    heading: Mapped[float | None] = mapped_column(Float)     # true heading degrees
    turn_rate: Mapped[float | None] = mapped_column(Float)
    # Provider that produced this report.
    source: Mapped[str | None] = mapped_column(String(32))
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_ais_positions_geom", "geom", postgresql_using="gist"),
        Index("ix_ais_positions_mmsi", "mmsi"),
        Index("ix_ais_positions_recorded_at", "recorded_at"),
    )
