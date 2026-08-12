import pathlib
p = pathlib.Path('C:/Users/Koushik Reddy/OneDrive/Music/task-7.1/oil-spill-guardian/scripts/analyze_ais_log.py')
text = p.read_text(encoding='utf-8')
old = '    steps = max(2, TARGET_ANOMALY_SECONDS // 15)\n    interval = TARGET_ANOMALY_SECONDS // steps'
new = '    steps = max(2, min(TARGET_ANOMALY_SECONDS // 15, TARGET_ANOMALY_SECONDS))\n    interval = max(1, TARGET_ANOMALY_SECONDS // steps)'
text = text.replace(old, new, 1)
p.write_text(text, encoding='utf-8')
print('fixed division edge case')
