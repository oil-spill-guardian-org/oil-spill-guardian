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

### Tests

```bash
cd backend
pytest
```

> Placeholder repo skeleton. See Task 0.x docs for full configuration details.
