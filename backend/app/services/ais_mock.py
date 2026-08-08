"""Mock AIS data service for development/demo.

Generates realistic vessel positions in the configured bounding box.
Use this when real AIS APIs are unavailable or for testing.
"""
import random
import time
from datetime import datetime, timezone
from typing import List, Dict, Optional
from ..config import settings


class MockAISService:
    """Simulates AIS vessel data for the configured bounding box."""

    def __init__(self):
        # Parse bbox: South,West,North,East
        parts = settings.ais_bbox.split(',')
        self.lat_min = float(parts[0])
        self.lon_min = float(parts[1])
        self.lat_max = float(parts[2])
        self.lon_max = float(parts[3])
        
        # Pre-generate some vessel MMSIs
        self.vessels = [
            {'MMSI': 4190001 + i, 'NAME': 'VESSEL_' + str(i).zfill(3), 'TYPE': 70}
            for i in range(20)
        ]

    def _generate_position(self, vessel):
        """Generate a realistic position for a vessel within the bbox."""
        lat = random.uniform(self.lat_min, self.lat_max)
        lon = random.uniform(self.lon_min, self.lon_max)
        
        return {
            'MMSI': vessel['MMSI'],
            'NAME': vessel['NAME'],
            'LATITUDE': round(lat, 6),
            'LONGITUDE': round(lon, 6),
            'SOG': round(random.uniform(0, 20), 1),
            'COG': round(random.uniform(0, 360), 1),
            'HEADING': random.choice([511, round(random.uniform(0, 360))]),
            'NAVSTAT': random.choice([0, 1, 2, 3, 5]),
            'TYPE': vessel['TYPE'],
            'DRAUGHT': round(random.uniform(5, 15), 1),
            'DEST': random.choice(['MUMBAI', 'KANDLA', 'MANGALORE', 'COCHIN', 'GOA', '']),
            'ETA': '',
            'TIMESTAMP': datetime.now(timezone.utc).replace(tzinfo=None).isoformat() + 'Z'
        }

    def get_positions(
        self,
        latmin: float = -90,
        latmax: float = 90,
        lonmin: float = -180,
        lonmax: float = 180,
        mmsi: Optional[List[int]] = None,
    ) -> Optional[List[Dict]]:
        """Generate mock vessel positions."""
        # Simulate rate limit
        time.sleep(0.1)
        
        # Generate positions for all vessels in range
        positions = []
        for vessel in self.vessels:
            if mmsi and vessel['MMSI'] not in mmsi:
                continue
            positions.append(self._generate_position(vessel))
        
        ts = datetime.now(timezone.utc).replace(tzinfo=None).isoformat() + 'Z'
        print("[MockAIS] Generated " + str(len(positions)) + " vessel positions at " + ts)
        return positions
