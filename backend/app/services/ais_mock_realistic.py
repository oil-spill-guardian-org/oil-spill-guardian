"""Realistic mock AIS data with natural variation.

Generates varied vessel tracks that look like real AIS data:
- Different vessel types, names, MMSIs
- Realistic movement patterns (straight lines, slight turns)
- Mixed navigation statuses (underway, at anchor, moored)
- Varying speeds and headings
- Some vessels near ports, some in open water
"""
import random
import math
from datetime import datetime, timedelta, timezone
from typing import List, Dict, Optional
from ..config import settings


class RealisticMockAISService:
    """Generates realistic, varied mock AIS data."""

    # Realistic vessel name fragments
    NAME_PREFIXES = [
        'MSC', 'CMA CGM', 'EVERGREEN', 'MAERSK', 'COSCO', 'OOCL', 'HAPAG',
        'YANG MING', 'HMM', 'ONE', 'PIL', 'APL', 'UASC', 'GULAG',
        'SAGAR', 'GREATSHIP', 'CANARA', 'JINDAL', 'OFFSHORE', 'DRILL'
    ]
    NAME_SUFFIXES = [
        'EXPRESS', 'STAR', 'PRIDE', 'FORTUNE', 'ADVENTURE', 'ROYAL',
        'GLORY', 'SUCCESS', 'HARMONY', 'VOYAGER', 'PIONEER', 'TITAN'
    ]

    # Realistic vessel types
    VESSEL_TYPES = [
        ('Container Ship', 70),
        ('Bulk Carrier', 70),
        ('Oil Tanker', 80),
        ('LNG Tanker', 81),
        ('Chemical Tanker', 84),
        ('Offshore Tug/Supply Ship', 31),
        ('Drilling Ship', 64),
        ('Passenger/Cruise Ship', 60),
        ('General Cargo', 71),
        ('Refrigerated Cargo', 72),
    ]

    def __init__(self):
        parts = settings.ais_bbox.split(',')
        self.lat_min = float(parts[0])
        self.lon_min = float(parts[1])
        self.lat_max = float(parts[2])
        self.lon_max = float(parts[3])

        # Pre-generate vessel identities
        self.vessels = self._generate_fleet(25)

    def _generate_fleet(self, count: int) -> List[Dict]:
        """Generate a fleet of vessels with persistent identities."""
        vessels = []
        for i in range(count):
            vtype, type_code = random.choice(self.VESSEL_TYPES)
            prefix = random.choice(self.NAME_PREFIXES)
            suffix = random.choice(self.NAME_SUFFIXES)
            mmsi = 419000000 + random.randint(1000, 999999)

            # Start position
            lat = random.uniform(self.lat_min, self.lat_max)
            lon = random.uniform(self.lon_min, self.lon_max)

            # Movement parameters
            speed = random.uniform(0, 18) if random.random() > 0.2 else 0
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
                'HEADING': course if speed > 0.5 else random.uniform(0, 360),
                'NAVSTAT': random.choice([0, 1, 2, 3, 5]),  # 5=moored
                'DRAUGHT': round(random.uniform(5, 20), 1),
                'DEST': random.choice(['MUMBAI', 'KANDLA', 'MANGALORE', 'COCHIN', 'GOA', 'DUBAI', 'SINGAPORE', '']),
                'ETA': '',
                'last_update': datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=random.randint(0, 300)),
                'turn_rate': random.uniform(-5, 5),  # degrees per update
            })
        return vessels

    def _update_positions(self) -> None:
        """Update vessel positions with realistic movement."""
        for v in self.vessels:
            # Time since last update
            dt = (datetime.now(timezone.utc).replace(tzinfo=None) - v['last_update']).total_seconds()
            dt = min(dt, 300) / 60.0  # Cap at 5 min, convert to minutes

            if v['NAVSTAT'] == 5:  # Moored
                v['SOG'] = 0
                continue

            # Update course slightly (realistic turns)
            v['COG'] += v['turn_rate'] * dt
            v['COG'] %= 360

            # Update speed slightly
            if v['SOG'] > 0:
                v['SOG'] += random.uniform(-0.5, 0.5)
                v['SOG'] = max(0, min(20, v['SOG']))

            # Move vessel
            if v['SOG'] > 0.1:
                distance_nm = v['SOG'] * dt / 60.0  # Convert to nautical miles
                distance_km = distance_nm * 1.852
                lat_change = (distance_km / 111.0) * math.cos(math.radians(v['COG']))
                lon_change = (distance_km / (111.0 * math.cos(math.radians(v['LATITUDE'])))) * math.sin(math.radians(v['COG']))

                v['LATITUDE'] += lat_change
                v['LONGITUDE'] += lon_change

                # Keep in bbox with small margin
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
        """Get realistic vessel positions."""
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
        print(f"[RealisticMock] Generated {len(positions)} vessel positions at {ts}")
        return positions
