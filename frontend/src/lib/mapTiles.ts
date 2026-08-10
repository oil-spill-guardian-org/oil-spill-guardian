/**
 * Map tile layer — single source of truth for the basemap.
 *
 * Decision (Task 6.0): CARTO dark_matter (dark_all)
 *   URL: https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png
 *
 * WHY:
 *   - The dark navy base (#020617 / #0f172a) is matched by CARTO's near-black
 *     basemap, so the map melts into the app chrome instead of fighting it.
 *   - Amber (#fbbf24), red (#ef4444) and teal/cyan (#14b8a6 / #22d3ee)
 *     overlays — spill polygons, SAR tracks, vessel markers, severity badges —
 *     have maximum contrast on a dark basemap, which is exactly what a
 *     command-and-control / OSINT monitoring surface needs.
 *   - CARTO dark_matter is free for non-commercial use, self-hostable, and
 *     requires no API key (attribution required).
 *
 * Attribution (Leaflet requires it):
 *   © OpenStreetMap contributors © CARTO
 */
export const MAP_TILE_URL =
  'https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png'

export const MAP_TILE_ATTRIBUTION =
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors &copy; <a href="https://carto.com/attributions">CARTO</a>'

export const MAP_TILE_SUBDOMAINS: string[] = ['a', 'b', 'c', 'd']

export const MAP_TILE_MAX_ZOOM = 19

/** Default view for the operations map (Gulf of Guinea focus area). */
export const MAP_DEFAULT_CENTER: [number, number] = [4.5, -1.5]
export const MAP_DEFAULT_ZOOM = 6