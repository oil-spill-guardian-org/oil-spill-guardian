import pathlib
p = pathlib.Path('C:/Users/Koushik Reddy/OneDrive/Music/task-7.1/oil-spill-guardian/scripts/prepare_offline_demo.py')
text = p.read_text(encoding='utf-8')

old2 = '''        scene_row = SarScene(\n                scene_id=scene_id,\n                platform=\"S1A\",\n                sensor=\"IW\",\n                footprint=WKTElement(\"POLYGON((72.19 20.09,72.21 20.09,72.21 20.11,72.19 20.11,72.19 20.09))\", srid=4326),\n                sensed_at=datetime.fromisoformat(sensed_at.replace(\"Z\", \"+00:00\")).replace(tzinfo=None),\n            )'''

new2 = '''        scene_footprint_wkt = f\"POLYGON(({lon-delta:.3f} {lat-delta:.3f},{lon+delta:.3f} {lat-delta:.3f},{lon+delta:.3f} {lat+delta:.3f},{lon-delta:.3f} {lat+delta:.3f},{lon-delta:.3f} {lat-delta:.3f}))\"\n        scene_row = SarScene(\n                scene_id=scene_id,\n                platform=\"S1A\",\n                sensor=\"IW\",\n                footprint=WKTElement(scene_footprint_wkt, srid=4326),\n                sensed_at=datetime.fromisoformat(sensed_at.replace(\"Z\", \"+00:00\")).replace(tzinfo=None),\n            )'''

text = text.replace(old2, new2, 1)

old3 = '        spill_wkt = \"POLYGON((72.195 20.095,72.205 20.095,72.205 20.105,72.195 20.105,72.195 20.095))\"'
new3 = '        spill_wkt = f\"POLYGON(({lon-delta/2:.3f} {lat-delta/2:.3f},{lon+delta/2:.3f} {lat-delta/2:.3f},{lon+delta/2:.3f} {lat+delta/2:.3f},{lon-delta/2:.3f} {lat+delta/2:.3f},{lon-delta/2:.3f} {lat-delta/2:.3f}))\"'

text = text.replace(old3, new3, 1)

p.write_text(text, encoding='utf-8')
print('patched prepare_offline_demo')
