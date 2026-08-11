# Offline Demo Script

This repo ships three curated AIS scenarios used to demonstrate the Oil Spill
Guardian anomaly → SAR-fusion → alert pipeline fully offline.

## Scenarios

| Letter | File | MMSI | Anomaly detected | Speed hint (×) | Trigger |
|--------|------|------|------------------|----------------|---------|
| A | `scripts/data/scenarios/A.jsonl` | 9990001 | `sudden_stop` | 10 | ~75 s |
| B | `scripts/data/scenarios/B.jsonl` | 9990002 | `gone_dark` | 24 | at gap > 30 min |
| C | `scripts/data/scenarios/C.jsonl` | 9990003 | `heading_change` | 10 | ~75 s |

Scenario **B** (gone-dark) is the recommended primary demo. It simulates a
vessel that transmits a position, then goes silent for ~31 minutes, which is
exactly the gap the `gone_dark` rule looks for (30-minute rolling window with a
> 30-minute silence). Replay it with a higher speed so the 31-minute silence is
compressed to a few seconds:

```bash
python scripts/replay_ais.py --scenario B --speed 24
```

Use **A** or **C** for a fast (10×) single-anomaly demo:

```bash
python scripts/replay_ais.py --scenario A --speed 10   # sudden_stop
python scripts/replay_ais.py --scenario C --speed 10   # heading_change
```

## Freshness

Scenario logs are timestamped at **build time** (`BASE = now`) and the detector
evaluates a 30-minute rolling window in real wall-clock time. On every container
start `docker-compose.yml` runs `build_scenarios.py` → `prepare_offline_demo.py`
so the logs and SAR scenes are regenerated and stay fresh. Always run
`docker compose up` again before replaying so the built-in trigger (~75 s / 31
min) is relative to the current time, and start the replay shortly after the
backend becomes healthy.

## Full run (Windows)

```bat
demo.bat
# then, in another terminal:
python scripts/replay_ais.py --scenario B --speed 24
```

Open http://localhost:5173 (or `cd frontend && npm run preview`) to watch the
frontend subscribe via WebSocket and render the anomaly + SAR fuses + alert
toast.
