# External Accounts & Credentials — Team Notes

> **⚠️ SECURITY:** This file contains **no secrets**. Real credentials live only in
> the local `.env` (git-ignored). NEVER paste real keys/passwords in chat or commit
> them. If something is missing here, ask the account owner listed below.

## Accounts we depend on

Each external service below is a hard dependency for Oil Spill Guardian.
If credentials break, everything downstream fails.

### 1. AISStream.io — live ship data
- **Login/create:** https://aisstream.io
- **WebSocket:** `wss://stream.aisstream.io/v0/stream`
- **Env keys:** `AISSTREAM_KEY`
- **Owner:** saisathvik0219 (team lead) — account created, key verified working.
- **Demo box (`AIS_BBOX`):** `17,68,23,76` = West,South,East,North (Mumbai coast demo box)

### 2. Copernicus Data Space Ecosystem (CDSE) — satellite imagery + STAC
- **Login/create:** https://dataspace.copernicus.eu
- **Apps / dashboard (OAuth clients):** https://apps.dataspace.copernicus.eu
- **Auth (OAuth2 client-credentials):**
  `https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token`
- **STAC search:** `https://stac.dataspace.copernicus.eu/v1/search`
- **Env keys:** `CDSE_CLIENT_ID`, `CDSE_CLIENT_SECRET` (recommended method),
  plus optional `CDSE_USERNAME` / `CDSE_PASSWORD` (password grant fallback)
- **Owner:** saisathvik0219 (team lead) — account activated, OAuth client created, verified working.

### 3. STAC (imagery search — part of CDSE)
- Same login as CDSE above.
- Catalog: `https://stac.dataspace.copernicus.eu/v1/`
- **Collection used by the probe:** `sentinel-2-l2a`

### 4. NASA EOSDIS GIBS — daily optical browse (freshness fallback)
- **Login/create:** none required for the default corrected-reflectance layers.
- **Service:** WMTS browse tiles at `https://gibs.earthdata.nasa.gov/wmts/epsg4326/best/…`
- **Env keys:** `GIBS_LAYERS` / `GIBS_ZOOM` / `GIBS_LOOKBACK_DAYS` (optional);
  `GIBS_TOKEN` only if you later use an auth-gated Earthdata Login layer.
- **Owner:** free public service — no account/team owner needed.
- Used as the *always-recent* optical fallback when CDSE has no fresh Sentinel-1
  pass (daily coverage, ~3 h latency). See `gis/gibs_client.py`.

## Verify a new developer's setup
```bash
# AISStream
python scripts/probe_ais.py
# CDSE token + STAC
python scripts/probe_cdse.py
```
Both must print success with real data before feature work begins.

## Getting access if you are a new teammate
1. Create a **free AISStream.io** account; give the lead your key to add to `.env`.
2. Create a **CDSE** account at dataspace.copernicus.eu (email verification + activation).
3. Generate an **OAuth 2.0 client** (or ask the lead) → put `client_id`/`client_secret` in `.env`.
