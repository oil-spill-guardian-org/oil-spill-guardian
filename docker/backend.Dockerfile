# Oil Spill Guardian - backend image (FastAPI / uvicorn)
FROM python:3.11-slim

# System deps for the geo stack and building wheels.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       gcc \
       libpq-dev \
       binutils \
       libproj-dev \
       gdal-bin \
       libgdal-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python deps (backend + GIS extras for the scenes stats endpoint).
COPY backend/requirements.txt /tmp/requirements.txt
COPY gis/requirements.txt /tmp/gis-requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
    && pip install --no-cache-dir -r /tmp/gis-requirements.txt

# Copy source.
COPY backend/ /app/backend/
COPY gis/ /app/gis/
COPY scripts/ /app/scripts/

ENV REPLAY=1 \
    DATABASE_URL=postgresql+asyncpg://guardian:guardian@postgres:5432/guardian

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8000"]