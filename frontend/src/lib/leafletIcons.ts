/**
 * Leaflet marker icons (Task 9.2 / feeds Task 6.3).
 *
 * Each SVG is imported as raw text (`?raw`) and wrapped in a small divIcon:
 * a navy disc with a palette-colour ring plus an expanding "pulse" ring
 * (keyframes live in `src/index.css`). The stroke colour is baked into each
 * SVG file, so markers automatically match the design-system palette.
 *
 * Usage:
 *   import { markerDivIcon } from '../lib/leafletIcons'
 *   <Marker position={[4.5,-1.5]} icon={markerDivIcon({ kind: 'tanker' })} />
 */
import L from 'leaflet'

import vesselIcon from '../assets/icons/vessel.svg?raw'
import tankerIcon from '../assets/icons/tanker.svg?raw'
import oilSlickIcon from '../assets/icons/oil-slick.svg?raw'
import radarIcon from '../assets/icons/radar.svg?raw'
import alertIcon from '../assets/icons/alert.svg?raw'
import anchorIcon from '../assets/icons/anchor.svg?raw'
import buoyIcon from '../assets/icons/buoy.svg?raw'
import waveIcon from '../assets/icons/wave.svg?raw'
import locationIcon from '../assets/icons/location.svg?raw'
import shieldIcon from '../assets/icons/shield.svg?raw'

export type MarkerKind =
  | 'vessel'
  | 'tanker'
  | 'oil-slick'
  | 'radar'
  | 'alert'
  | 'anchor'
  | 'buoy'
  | 'wave'
  | 'location'
  | 'shield'

const RAW: Record<MarkerKind, string> = {
  vessel: vesselIcon,
  tanker: tankerIcon,
  'oil-slick': oilSlickIcon,
  radar: radarIcon,
  alert: alertIcon,
  anchor: anchorIcon,
  buoy: buoyIcon,
  wave: waveIcon,
  location: locationIcon,
  shield: shieldIcon,
}

/** Ring / pulse accent colour per kind — matches each icon's stroke. */
const COLORS: Record<MarkerKind, string> = {
  vessel: '#22d3ee', // cyan-400
  tanker: '#fbbf24', // amber-400
  'oil-slick': '#ef4444', // red-500
  radar: '#22d3ee',
  alert: '#fbbf24',
  anchor: '#14b8a6', // teal-500
  buoy: '#22d3ee',
  wave: '#14b8a6',
  location: '#ef4444',
  shield: '#14b8a6',
}

export interface MarkerIconOptions {
  kind: MarkerKind
  /** Edge length in px (default 34). */
  size?: number
  /** Override ring/pulse accent colour. */
  color?: string
}

export function markerKindColor(kind: MarkerKind): string {
  return COLORS[kind]
}

/** Build a pulsing Leaflet divIcon from a palette SVG icon. */
export function markerDivIcon(options: MarkerIconOptions): L.DivIcon {
  const size = options.size ?? 34
  const color = options.color ?? COLORS[options.kind]
  const html = [
    `<div class="osg-marker" style="--marker-color:${color}">`,
    '<span class="osg-marker-pulse" aria-hidden="true" />',
    `<span class="osg-marker-icon">${RAW[options.kind]}</span>`,
    '</div>',
  ].join('')
  return L.divIcon({
    className: 'osg-marker-wrap',
    html,
    iconSize: [size, size],
    iconAnchor: [size / 2, size],
    popupAnchor: [0, -size],
  })
}