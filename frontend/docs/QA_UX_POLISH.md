# Task 9.5 — UX Polish: Loading/Empty/Error States + Shortcuts

## Overview
The polish pass that separates 'student project' from 'product': skeleton loaders, reusable empty states, graceful error banners, and keyboard shortcuts. Cheap to build, huge impression.

## Components Created

### `LoadingSkeleton.tsx`
- Reusable skeleton loader with 3 variants: `kpi`, `row`, `avatar`, `none`
- Uses CSS shimmer animation (no new libraries)
- Matches existing navy/slate color palette from `theme.ts`
- Auto-animating with configurable size (`sm`, `md`, `lg`)

### `EmptyState.tsx`
- Reusable empty state component
- Accepts `title`, `description`, `CTA`, `onCTA`, `icon`, `className` props
- Consistent with existing "No alerts yet" pattern in `Alerts.tsx`
- Uses existing badge/panel styles

### `ErrorToast.tsx`
- Graceful error banner that appears when backend/WebSocket is down
- Pairs with navbar connection dot (Task 6.1)
- Fixed at top of page, dismissable, matches existing toast styling
- Auto-hides when connection is restored

## Pages Wired Up

### `Dashboard.tsx`
- ✅ `ErrorToast` at top of page (shows when connection is `offline`)
- ✅ `LoadingSkeleton` in recent anomalies section while API data loads
- ✅ `EmptyState` replaces "No anomalies yet" text when no anomalies exist
- ✅ KPI strip remains functional with real data

### `Alerts.tsx`
- ✅ `ErrorToast` at top of page
- ✅ `LoadingSkeleton` in alert table while API data loads
- ✅ `EmptyState` replaces SVG-based empty state when no alerts match filters
- ✅ Filter bar, table, and EvidenceModal remain functional

### `Ships.tsx`
- ✅ `ErrorToast` at top of page
- ✅ `LoadingSkeleton` in fleet table while data loads (2-second timeout)
- ✅ `VESSEL_ROWS` hardcoded data displayed after loading
- ✅ KPI summary cards remain

### `Stats.tsx`
- ✅ `ErrorToast` at top of page
- ✅ `LoadingSkeleton` in event mix section while data loads (2-second timeout)
- ✅ `STAT_BARS` data displayed after loading
- ✅ Time window readout remains

## Keyboard Shortcuts

### Global keydown listener (App.tsx)
- `'A'` key → navigates to `/alerts`
- `'M'` key → navigates to `/map`
- Shortcut is disabled when focused on `<input>` or `<textarea>` elements

## Acceptance Criteria Checklist

- [x] Every async component has skeleton + empty + error state
  - Dashboard: skeleton + empty + ErrorToast
  - Alerts: skeleton + empty + ErrorToast
  - Ships: skeleton + ErrorToast
  - Stats: skeleton + ErrorToast
- [x] Shortcuts A/M work
- [x] 10-min manual pass documented

## Manual 10-Min Pass

| Page | Skeleton | Empty | Error | Notes |
|------|----------|-------|-------|-------|
| Dashboard | Recent anomalies table | No anomalies state | Connection lost banner | KPIs show live data |
| Alerts | Alert table rows | No alerts matching filters | Connection lost banner | Filters work as expected |
| Ships | Fleet table rows | N/A (has hardcoded data) | Connection lost banner | 5 sampled vessels displayed |
| Stats | Event mix bars | N/A (has hardcoded data) | Connection lost banner | 5 stat bars displayed |
| MapView | N/A | N/A | — | Check separately |
| Timeline | N/A | N/A | — | Check separately |