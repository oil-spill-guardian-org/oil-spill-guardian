import pathlib
p = pathlib.Path('C:/Users/Koushik Reddy/OneDrive/Music/task-7.1/oil-spill-guardian/scripts/analyze_ais_log.py')
text = p.read_text(encoding='utf-8')

start = text.find('def _synthesize_tanker_stop')
if start == -1:
    raise SystemExit('function not found')
end = text.find('\n\ndef main()', start)

new_func = '''def _synthesize_tanker_stop(center_lat: float, center_lon: float, anomaly_ts: datetime):
    """Return a short tanker-stop track where the stop fires at anomaly_ts."""
    msgs = []
    base = anomaly_ts - timedelta(seconds=TARGET_ANOMALY_SECONDS)

    def _make(ts, sog_kn, cog):
        return {
            "MessageType": "PositionReport",
            "MetaData": {
                "MMSI": SYNTH_MMSI,
                "ShipName": "SYNTH_TANKER",
                "Timestamp": ts.isoformat().replace("+00:00", "Z"),
            },
            "Message": {
                "Latitude": round(center_lat, 6),
                "Longitude": round(center_lon, 6),
                "SpeedOverGround": int(sog_kn * 10),
                "CourseOverGround": int(cog * 10),
                "TrueHeading": int(cog),
                "TurnRate": 0,
            },
        }

    cog = random.uniform(0, 360)
    steps = max(2, TARGET_ANOMALY_SECONDS // 15)
    interval = TARGET_ANOMALY_SECONDS // steps
    for i in range(steps):
        ts = base + timedelta(seconds=i * interval)
        msgs.append(_make(ts, 12.0, cog))
    msgs.append(_make(anomaly_ts, 0.0, cog))

    return msgs
'''

text = text[:start] + new_func + text[end:]

text = text.replace('n\n\ndef main', '\n\ndef main', 1)

p.write_text(text, encoding='utf-8')
print('rewrote _synthesize_tanker_stop')
