"""Vessel model."""
from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import BigInteger, DateTime, Float, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from ..base import Base


class Vessel(Base):
    """A vessel tracked by the system.

    Stores the *latest* decoded state denormalized on this row (``last_speed``,
    ``last_heading``, ``last_geom``, ``last_seen_at``) so live dashboards can
    read a vessel's current position without subquerying the ais_positions
    history.
    """

    __tablename__ = "vessels"

    mmsi: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=False
    )
    name: Mapped[str | None] = mapped_column(String(120))
    callsign: Mapped[str | None] = mapped_column(String(20))
    imo: Mapped[int | None] = mapped_column(BigInteger)
    ship_type: Mapped[int | None] = mapped_column(Integer)  # AIS ship type code

    # Denormalized latest state (maintained by the AIS ingest pipeline).
    last_speed: Mapped[float | None] = mapped_column(Float)      # knots (SOG)
    last_heading: Mapped[float | None] = mapped_column(Float)    # degrees (true)
    last_course: Mapped[float | None] = mapped_column(Float)     # degrees (COG)
    last_geom: Mapped[Geometry | None] = mapped_column(
        Geometry(geometry_type="POINT", srid=4326, spatial_index=False)
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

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
        Index("ix_vessels_last_geom", "last_geom", postgresql_using="gist"),
    )
