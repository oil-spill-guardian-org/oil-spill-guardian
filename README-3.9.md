# Task 3.9 — Drift Forecast (GNOME-style vector model)

This branch adds a **24–72 hour oil-slick trajectory forecast** that combines
the oil-spill detection location with available AIS and metocean data
(Open-Meteo wind + CMEMS currents/waves/SST) to predict where the slick will
travel.

## Model choice

The existing Task 3.8 drift resolver (`app/services/drift_resolver.py`)
already integrated an Euler-integrated surface-drift model:

```
drift_velocity = wind_drift + ocean_current + wave_stokes_drift
```

* `wind_drift`   = `WIND_DRIFT_COEFF * wind10` (standard ~3% lee-side factor)
* `ocean_current` = full CMEMS `uo`/`vo` (the dominant ocean transport)
* `stokes_drift` = `STOKES_COEFF` fraction of the wave orbital velocity

**Noaa GNOME was not added as a dependency** — it requires a heavy runtime /
netCDF grid parsing stack that is out of scope for this lightweight backend.
Instead Task 3.9 builds a **GNOME-style vector drift model** on top of the
existing resolver: the same physics (wind drag + current + Stokes) integrated
hourly with a cross-wind uncertainty ribbon, plus a new **confidence/probability**
score and a clearly-labelled mock mode for demo/dev.

## What changed

### `backend/app/services/forecast.py` (new)
`resolve_forecast(...)` service that:

* Reuses `resolve_drift_prediction` from Task 3.8 (no duplicated physics).
* Accepts a spill origin (`lat`/`lon`), optional `spill_detection_id` /
  `anomaly_id` provenance links, start time and forecast length.
* Caps forecast length at **72 hours** (the 24–72h requirement).
* Produces a `trajectory` (24-72h predicted path), `ribbon` (cross-wind
  uncertainty), `summary`, and a **`confidence`** score (0..1).
* Provides a **mock/demo mode** (`DRIFT_MOCK=1` or `DRIFT_MOCK=true`) that
  returns a deterministic synthetic trajectory clearly labelled
  `"mock": true` + `"MOCK/DEMO MODE..."` in the note — never usable as a real
  forecast.
* Never raises: upstream failures degrade to `available: false` with a zero
  confidence score.

### `backend/app/schemas/forecast.py` (new)
Pydantic contracts: `ForecastPoint`, `ForecastRibbon`, `ForecastSummary`,
`ForecastConfidence`, `ForecastOut`.

### `backend/app/routers/forecast.py` (new)
FastAPI router exposing:

```
GET /api/forecast
```

Query params: `lat`, `lon`, `when`, `hours` (1..72), `spill_detection_id`,
`anomaly_id`.

### `backend/tests/test_forecast.py` (new)
12 tests covering the real forecast path, confidence bounds, 72h cap,
provenance links, graceful failure (never raises), mock-mode labelling and
determinism, and the API router (200/400/422).

### `backend/app/config.py` / `.env.example`
New `DRIFT_MOCK` setting (`drift_mock: bool = False`) documented in `.env.example`.

### `backend/app/main.py`
Wired the new `/api/forecast` router (and fixed the pre-existing missing
`drift` import so `app.main:app` imports cleanly).

## Confidence / probability

The confidence score is transparent and explainable:

```
confidence = 0.5 * data_quality
           + 0.3 * ensemble_spread
           + 0.2 * forecast_horizon
```

* `data_quality` — wind backbone (0.4) + 0.3 if CMEMS currents are present +
  0.2 if waves are present + 0.1 if SST is present.
* `ensemble_spread` — how much the cross-wind ribbon fans out
  (`1 - halfwidth_km / 20`); tighter ensemble ⇒ more confident.
* `forecast_horizon` — decays linearly from 1.0 at t=0 to 0.5 at 72h.

The response includes a `breakdown` string explaining every component.

## Example response

```json
{
  "source": "forecast",
  "provider": "Oil Spill Guardian drift forecast model",
  "model": "Euler(1h) surface drift = wind(coeff) + CMEMS current + wave Stokes; ...",
  "available": true,
  "origin": {"lat": 20.0, "lon": 72.0},
  "forecast_hours": 48,
  "sources": {"wind": "open-meteo", "currents": "none", "waves": "open-meteo", "sst": "open-meteo"},
  "summary": {"final_displacement_km": 12.3, "bearing_deg": 210.5, "dominant_driver": "wind"},
  "confidence": {"score": 0.72, "band": "medium", "breakdown": "..."},
  "ribbon": {"left": [[...]], "right": [[...]], "final_halfwidth_km": 6.93},
  "trajectory": [
    {"time": "2026-08-09T12:00:00Z", "lat": 20.0, "lon": 72.0, "drift_knots": 0.8, ...},
    ...
  ]
}
```

## Assumptions & limitations

1. **Lightweight vector model, not full GNOME** — no oil weathering,
   evaporation/dispersion, or shoreline interaction. A future integration with
   real GNOME (or PyGNOME) would replace `_compute_trajectory` while keeping
   the same public contract.
2. **Wind is the always-on backbone** — Open-Meteo is keyless and reliable;
   without it the forecast is `available: false`.
3. **CMEMS currents are the dominant ocean transport when keyed** — without a
   CMEMS key the forecast degrades to wind (+Stokes) drift.
4. **Confidence is a heuristic** — based on source availability, ensemble
   spread and horizon; it is *not* a formal ensemble probability.
5. **Mock mode is clearly labelled** and guarded by `DRIFT_MOCK`; it is for
   demo/dev only and never used in production paths.
6. **Deterministic** — the same inputs always produce the same trajectory.
7. **Never 500s** — all upstream failures degrade gracefully.

## Quick start

```bash
# 1. Run the offline tests
cd backend && python -m pytest tests/test_forecast.py -v

# 2. Start the backend
uvicorn app.main:app --reload

# 3. Try the forecast endpoint
curl "http://localhost:8000/api/forecast?lat=20&lon=72&hours=48"

# 4. Mock/demo mode (clearly labelled)
DRIFT_MOCK=1 curl "http://localhost:8000/api/forecast?lat=20&lon=72&hours=24"