# Oil Spill Guardian

Monorepo for the Oil Spill Guardian application.

## Structure

- `frontend/` — React + TypeScript (Vite) single-page application
- `backend/` — FastAPI service (uvicorn entry point: `app.main:app`)
- `ai/` — AI model artifacts (git-ignored contents under `ai/models/`)

## Getting started

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Serves the Vite app on http://localhost:5173.

### Backend

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate   |   macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

OpenAPI docs at http://localhost:8000/docs.

### Database (PostGIS)

The system's single source of truth is a PostgreSQL + PostGIS database managed
through SQLAlchemy 2.0. It exposes 7 tables (`vessels`, `ais_positions`,
`anomalies`, `sar_scenes`, `spill_detections`, `alerts`, `app_settings`) with
spatial indexes and a tunable key/value settings store.

```bash
docker compose up -d postgres            # start DB (mounts docker/postgres/01-init.sql)
python scripts/create_tables.py          # idempotent: create all tables
```

See **[docs/DATABASE.md](docs/DATABASE.md)** for the full schema, file layout,
and how to run/verify it.

### Tests

```bash
cd backend
pytest
```

> Placeholder repo skeleton. See Task 0.x docs for full configuration details.
