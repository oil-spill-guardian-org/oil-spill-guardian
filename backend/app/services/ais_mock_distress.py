"""Mock AIS data with a distress scenario for demo/presentation.

Generates normal vessel traffic PLUS one vessel showing clear distress signs:
- Sudden stop (SOG drops to ~0)
- Drifting (heading active but no engine movement)
- Erratic course changes
- No destination/ETA
- Position updates failing intermittently
"""
import random
import math
from datetime import datetime, timedelta, timezone
from typing import List, Dict, Optional
from ..config import settings


class DistressMockAISService:
    """Generates mock AIS data with an embedded distress scenario."""

    NAME_PREFIXES = [
        'MSC', 'CMA CGM', 'EVERGREEN', 'MAERSK', 'COSCO', 'OOCL', 'HAPAG',
        'YANG MING', 'HMM', 'ONE', 'PIL', 'APL', 'SAGAR', 'GREATSHIP',
        'CANARA', 'JINDAL', 'OFFSHORE', 'DRILL', 'BLUE', 'OCEAN'
    ]
    NAME_SUFFIXES = [
        'EXPRESS', 'STAR', 'PRIDE', 'FORTUNE', 'ADVENTURE', 'ROYAL',
        'GLORY', 'SUCCESS', 'HARMONY', 'VOYAGER', 'PIONEER', 'TITAN',
        'LEAKER', 'HAZARD', 'EMERGENCY'
    ]

    VESSEL_TYPES = [
        ('Container Ship', 70), ('Bulk Carrier', 70), ('Oil Tanker', 80),
        ('LNG Tanker', 81), ('Chemical Tanker', 84),
        ('Offshore Tug/Supply Ship', 31), ('Drilling Ship', 64),
        ('General Cargo', 71), ('Refrigerated Cargo', 72),
    ]

    def __init__(self):
        parts = settings.ais_bbox.split(',')
        self.lat_min = float(parts[0])
        self.lon_min = float(parts[1])
        self.lat_max = float(parts[2])
        self.lon_max = float(parts[3])

        self.vessels = self._generate_fleet(20)
        self.distress_vessel = self._create_distress_vessel()
        self.vessels.append(self.distress_vessel)

    def _generate_fleet(self, count: int) -> List[Dict]:
        """Generate normal vessel traffic."""
        vessels = []
        for i in range(count):
            vtype, type_code = random.choice(self.VESSEL_TYPES)
            prefix = random.choice(self.NAME_PREFIXES)
            suffix = random.choice(self.NAME_SUFFIXES)
            mmsi = 419000000 + random.randint(1000, 999999)

            lat = random.uniform(self.lat_min, self.lat_max)
            lon = random.uniform(self.lon_min, self.lon_max)
            speed = random.uniform(5, 18)
            course = random.uniform(0, 360)

            vessels.append({
                'MMSI': mmsi,
                'NAME': f"{prefix} {suffix}",
                'TYPE': vtype,
                'TYPE_CODE': type_code,
                'LATITUDE': lat,
                'LONGITUDE': lon,
                'SOG': speed,
                'COG': course,
                'HEADING': course,
                'NAVSTAT': random.choice([0, 1, 2, 3]),
                'DRAUGHT': round(random.uniform(5, 20), 1),
                'DEST': random.choice(['MUMBAI', 'KANDLA', 'MANGALORE', 'COCHIN', 'GOA', 'DUBAI', 'SINGAPORE', '']),
                'ETA': '',
                'last_update': datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=random.randint(0, 180)),
                'turn_rate': random.uniform(-3, 3),
            })
        return vessels

    def _create_distress_vessel(self) -> Dict:
        """Create a vessel showing clear distress patterns."""
        # Position near center of bbox, slightly offshore
        lat = (self.lat_min + self.lat_max) / 2 + random.uniform(-0.2, 0.2)
        lon = (self.lon_min + self.lon_max) / 2 + random.uniform(-0.2, 0.2)

        return {
            'MMSI': 999000001,
            'NAME': 'MV OCEAN LEAKER',
            'TYPE': 'Oil Tanker',
            'TYPE_CODE': 80,
            'LATITUDE': lat,
            'LONGITUDE': lon,
            'SOG': 0.1,  # Almost dead in water
            'COG': random.uniform(0, 360),  # Random course
            'HEADING': random.uniform(0, 360),  # Different from COG
            'NAVSTAT': 0,  # Underway but not moving
            'DRAUGHT': 18.5,  # Fully loaded
            'DEST': '',  # No destination
            'ETA': '',
            'last_update': datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=random.randint(60, 300)),
            'turn_rate': random.uniform(-15, 15),  # Erratic turns
            'distress': True,  # Flag for detector
        }

    def _update_positions(self) -> None:
        """Update positions - distress vessel behaves badly, others normal."""
        for v in self.vessels:
            dt = (datetime.now(timezone.utc).replace(tzinfo=None) - v['last_update']).total_seconds()
            dt = min(dt, 300) / 60.0

            if v.get('distress'):
                # Distress vessel: erratic behavior
                v['COG'] += v['turn_rate'] * dt * 3  # Wild course changes
                v['COG'] %= 360
                v['SOG'] = max(0, min(2, v['SOG'] + random.uniform(-0.3, 0.3)))  # Barely moving
                v['HEADING'] = (v['HEADING'] + random.uniform(-20, 20)) % 360  # Erratic heading
                v['last_update'] = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=random.randint(30, 180))
            else:
                # Normal vessels
                if v['NAVSTAT'] == 5:
                    v['SOG'] = 0
                    continue

                v['COG'] += v['turn_rate'] * dt
                v['COG'] %= 360

                if v['SOG'] > 0:
                    v['SOG'] += random.uniform(-0.5, 0.5)
                    v['SOG'] = max(0, min(20, v['SOG']))

                if v['SOG'] > 0.1:
                    distance_nm = v['SOG'] * dt / 60.0
                    distance_km = distance_nm * 1.852
                    lat_change = (distance_km / 111.0) * math.cos(math.radians(v['COG']))
                    lon_change = (distance_km / (111.0 * math.cos(math.radians(v['LATITUDE'])))) * math.sin(math.radians(v['COG']))
                    v['LATITUDE'] += lat_change
                    v['LONGITUDE'] += lon_change
                    v['LATITUDE'] = max(self.lat_min - 0.5, min(self.lat_max + 0.5, v['LATITUDE']))
                    v['LONGITUDE'] = max(self.lon_min - 0.5, min(self.lon_max + 0.5, v['LONGITUDE']))

                v['HEADING'] = v['COG'] if v['SOG'] > 0.5 else v['HEADING']
                v['last_update'] = datetime.now(timezone.utc).replace(tzinfo=None)

    def get_positions(
        self,
        latmin: float = -90,
        latmax: float = 90,
        lonmin: float = -180,
        lonmax: float = 180,
        mmsi: Optional[List[int]] = None,
    ) -> Optional[List[Dict]]:
        """Get vessel positions including distress scenario."""
        self._update_positions()

        positions = []
        for v in self.vessels:
            if mmsi and v['MMSI'] not in mmsi:
                continue
            positions.append({
                'MMSI': v['MMSI'],
                'NAME': v['NAME'],
                'LATITUDE': round(v['LATITUDE'], 6),
                'LONGITUDE': round(v['LONGITUDE'], 6),
                'SOG': round(v['SOG'], 1),
                'COG': round(v['COG'], 1),
                'HEADING': round(v['HEADING'], 0) if v['HEADING'] is not None else None,
                'NAVSTAT': v['NAVSTAT'],
                'TYPE': v['TYPE_CODE'],
                'DRAUGHT': v['DRAUGHT'],
                'DEST': v['DEST'],
                'ETA': v['ETA'],
                'TIMESTAMP': datetime.now(timezone.utc).replace(tzinfo=None).isoformat() + 'Z',
            })

        ts = datetime.now(timezone.utc).replace(tzinfo=None).isoformat() + 'Z'
        print(f"[DistressMock] Generated {len(positions)} vessel positions at {ts}")
        if self.distress_vessel:
            dv = self.distress_vessel
            print(f"[DistressMock] DISTRESS VESSEL: {dv['NAME']} MMSI={dv['MMSI']} "
                  f"SOG={dv['SOG']:.1f} COG={dv['COG']:.1f} HEADING={dv['HEADING']:.0f}")
        return positions
