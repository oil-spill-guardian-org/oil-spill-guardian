# Oil Spill Guardian — Design System (Task 6.0)

One page. One source of truth. Everything below is enforced by
`frontend/src/styles/theme.ts` and consumed by Tailwind, Leaflet, and Chart.js.

## Locked Palette

| Token | Hex | Usage |
| --- | --- | --- |
| `navy-950` | `#020617` | App base background |
| `navy-900` | `#0f172a` | Panel / surface fill |
| `navy-800` | `#1e293b` | Borders, dividers, chart grid |
| `amber-400` | `#fbbf24` | Warnings, watch zones, `severity-med` |
| `red-500` | `#ef4444` | Critical, spills, `severity-high` |
| `teal-500` | `#14b8a6` | SAR / overlay / status, `severity-low` |
| `cyan-400` | `#22d3ee` | SAR-active accents, secondary overlays |

Semantic severity tokens (used everywhere — badges, KPIs, map overlays):

- `severity-low` → `#14b8a6` (teal-500)
- `severity-med` → `#fbbf24` (amber-400)
- `severity-high` → `#ef4444` (red-500)

## Fonts

- **Text:** system UI sans stack (`system-ui, -apple-system, Segoe UI, Roboto, …`)
- **Numbers / KPIs / code:** JetBrains Mono, self-hosted via
  `@fontsource/jetbrains-mono` (weights 400/500/600 imported in `main.tsx`).
  No runtime font requests — everything works offline.

## Component Tokens (`@layer components` in `frontend/src/index.css`)

| Class | Purpose |
| --- | --- |
| `.panel` | Base surface: rounded-xl, slate-800 border, navy-900/80 fill |
| `.panel-header` / `.panel-title` / `.panel-body` | Panel anatomy |
| `.badge` / `.badge-dot` | Status / severity pill |
| `.kpi-card` / `.kpi-label` / `.kpi-value` / `.kpi-delta` | Number-forward metric tile |
| `.severity-low` / `.severity-med` / `.severity-high` | Semantic severity states |
| `.map-overlay-pill` | Map legend / overlay chips |

## Map Tiles — CARTO dark_matter (decision + WHY)

**Chosen:** `https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png`
(CARTO dark_matter, `dark_all` variant). Wired in
`frontend/src/lib/mapTiles.ts` and rendered on the `/styleguide` map section.

**Why (affects Task 6.3):**

1. **Matches the navy base.** CARTO's near-black basemap (`#0b0b0b`-ish) sits
   inside the `navy-950` app chrome instead of fighting it — the map melts into
   the command-and-control surface.
2. **Makes overlays pop.** Amber `#fbbf24`, red `#ef4444`, and teal/cyan
   `#14b8a6` / `#22d3ee` — spill polygons, SAR tracks, vessel markers, severity
   badges — have maximum contrast on a dark basemap. This is the core
   requirement for an OSINT monitoring surface.
3. **Free + self-hostable + no API key.** CARTO dark_matter is free for
   non-commercial use, requires only attribution, and can be self-hosted if the
   judging environment is offline.
4. **Leaflet-native.** Works with `react-leaflet` 5 `TileLayer` with zero
   plugins.

Attribution (required): © OpenStreetMap contributors © CARTO.

## Sourced Templates (MIT-licensed, self-contained in repo)

| Source | License | Files in repo |
| --- | --- | --- |
| **HyperUI** — `markmead/hyperui` (https://github.com/markmead/hyperui) | MIT | `frontend/public/templates/hyperui/LICENSE` |
| HyperUI dark application stats (KPI-card baseline) | MIT | `frontend/public/templates/hyperui/application-stats/1-dark.html` … `6-dark.html` |
| HyperUI analytics dashboard (sidebar layout baseline) | MIT | `frontend/public/templates/hyperui/analytics-dashboard/1.html` … `5.html` |
| **Flowbite** — `themesberg/flowbite` (https://github.com/themesberg/flowbite) | MIT | `frontend/public/templates/flowbite/LICENSE.md` |
| Flowbite badge component reference | MIT | `frontend/public/templates/flowbite/badge.md` |
| Flowbite card component reference | MIT | `frontend/public/templates/flowbite/card.md` |

The HyperUI dark stats cards informed the `.kpi-card` anatomy (label + mono
value + delta pill); the HyperUI analytics dashboard informed the sidebar /
top-bar layout of the `/styleguide` page; Flowbite badge/card docs informed the
`.badge` and `.panel` anatomy. All assets are committed and self-contained —
no external CDN or runtime font requests.

## Files

- `frontend/src/styles/theme.ts` — single palette object (hex values)
- `frontend/tailwind.config.js` — full token set + component classes
- `frontend/src/index.css` — `@layer components` classes
- `frontend/src/lib/mapTiles.ts` — CARTO dark_matter tile constants
- `frontend/src/pages/Styleguide.tsx` — `/styleguide` route page
- `frontend/src/App.tsx` — router (`react-router-dom`)