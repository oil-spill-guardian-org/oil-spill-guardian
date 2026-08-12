"""Application settings loaded from environment / .env via pydantic-settings."""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Oil Spill Guardian API"

    # Comma-separated list of allowed CORS origins (frontend).
    # Task 5.1: allow the dev origin(s) only.
    cors_origins: str = "http://localhost:3000,http://localhost:5173"

    # JWT auth (Task 5.1). core.security falls back to the SECRET_KEY env var
    # when jwt_secret_key is empty (keeps the /ws/live behaviour intact).
    jwt_secret_key: str = ""
    jwt_algorithm: str = "HS256"

    # Demo operator login for POST /api/auth/login. No user table in the
    # schema, so credentials live in .env - never commit real passwords.
    operator_username: str = "operator"
    operator_password: str = "guardian"

    # Async PostgreSQL URL (see docker-compose.yml postgres service).
    database_url: str = (
        "postgresql+asyncpg://guardian:guardian@localhost:5432/guardian"
    )

    # External services (from .env).
    kpler_api_key: str = ""
    datadocked_api_key: str = ""
    aishub_username: str = ""
    # AISStream.io WebSocket live feed (primary live ship source).
    aisstream_key: str = ""
    ais_bbox: str = "17,68,23,76"  # South,West,North,East (lat,lon,lat,lon) - Mumbai demo box
    # REPLAY=1 -> the replay script (Task 7.1) owns the feed, so the ingestor
    # and retention loop are NOT started on app boot.
    replay: bool = False
    # NOTE: AISHub uses lat/lon order in bbox params (latmin, latmax, lonmin, lonmax).
    ais_use_mock: bool = False  # Use mock data only when real APIs unavailable
    cdse_client_id: str = ""
    cdse_client_secret: str = ""
    imagery_recent_window_hours: int = 48
    # SAR freshness gate for the hybrid imagery resolver (`GET /api/imagery/hybrid`).
    # A Sentinel-1 GRD/IW pass is the primary SAR layer only if its acquisition
    # time is within this many hours of the query time; otherwise the resolver
    # falls back to NASA GIBS browse (VIIRS/MODIS) + the EUMETSAT geostationary
    # backdrop. Sentinel-1 revisit is sparse (days), so this is often exceeded.
    sensor_recent_window_hours: int = 24

    # EOSDIS / NASA GIBS daily optical browse fallback (free, keyless defaults).
    gibs_layers: str = (
        "MODIS_Terra_CorrectedReflectance_TrueColor,"
        "VIIRS_SNPP_CorrectedReflectance_TrueColor,"
        "VIIRS_NOAA20_CorrectedReflectance_TrueColor,"
        "MODIS_Aqua_CorrectedReflectance_TrueColor"
    )
    gibs_zoom: int = 9
    gibs_lookback_days: int = 7
    gibs_token: str = ""  # optional Earthdata Login token (appended as ?token=)

    # EUMETSAT Data Store - coarse (~2-4 km) quasi-live conditions layer.
    # Free registration at https://eumetsat.int/data-store.
    eumetsat_api_key: str = ""
    eumetsat_collection_id: str = (
        "EO:EUMETSAT:MET:OCEAN:INDIAN_OCEAN:15MIN:2KM"
    )

    # Oil drift prediction (Task 3.8) - Open-Meteo wind (keyless) + CMEMS
    # currents/waves/SST. CMEMS needs a free Copernicus Marine account key;
    # without it the resolver degrades to the always-on wind (+ Stokes) drift.
    cmems_api_key: str = ""
    cmems_base: str = "https://data.marine.copernicus.eu/motu-api"
    # Forecast length (hours) used by /api/drift/prediction by default.
    drift_forecast_hours: int = 48
    # Hard ceiling so a client cannot ask for an unbounded forecast.
    drift_max_hours: int = 168
    # Surface oil-drift fractions (wind drag ~3%, wave Stokes ~1%).
    wind_drift_coeff: float = 0.03
    stokes_coeff: float = 0.01
    # Task 3.9 drift forecast: mock/demo mode (DRIFT_MOCK=1) returns a clearly
    # labelled synthetic trajectory for development/demo only.
    drift_mock: bool = False

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
