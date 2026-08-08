"""Alert model."""
from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import (
    BigInteger,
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


class Alert(Base):
    """A user-facing alert generated from an anomaly or a spill detection."""

    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    type: Mapped[str] = mapped_column(String(32), nullable=False)  # anomaly / spill
    severity: Mapped[str | None] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'open'")
    )
    # Optional linkage back to the source entity that raised the alert.
    mmsi: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("vessels.mmsi"))
    anomaly_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("anomalies.id")
    )
    spill_detection_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("spill_detections.id")
    )
    geom: Mapped[Geometry | None] = mapped_column(
        Geometry(geometry_type="POINT", srid=4326, spatial_index=False)
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_alerts_geom", "geom", postgresql_using="gist"),
        Index("ix_alerts_mmsi", "mmsi"),
        Index("ix_alerts_status", "status"),
        Index("ix_alerts_created_at", "created_at"),
    )
