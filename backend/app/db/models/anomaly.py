"""Vessel anomaly model."""
from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..base import Base


class Anomaly(Base):
    """A detected vessel behavior anomaly (stopped, drifting, off-route, ...)."""

    __tablename__ = "anomalies"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    vessel_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("vessels.mmsi")
    )
    # The exact AIS position report that triggered this anomaly.
    ais_pos_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("ais_positions.id")
    )
    type: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str | None] = mapped_column(String(16))  # low/medium/high/critical
    description: Mapped[str | None] = mapped_column(Text)
    geom: Mapped[Geometry | None] = mapped_column(
        Geometry(geometry_type="POINT", srid=4326, spatial_index=False)
    )
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    # Correlation pipeline marks each anomaly processed exactly once.
    processed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'open'")
    )

    __table_args__ = (
        Index("ix_anomalies_geom", "geom", postgresql_using="gist"),
        Index("ix_anomalies_vessel_id", "vessel_id"),
        Index("ix_anomalies_ais_pos_id", "ais_pos_id"),
        Index("ix_anomalies_detected_at", "detected_at"),
        Index("ix_anomalies_processed", "processed"),
    )
