#!/usr/bin/env python3
"""Ülkenin il/eyalet sınır kutularına değen 1° döşemeler: tiles-for-country.py <regions.json> <ülke> > liste."""
import json
import math
import sys

catalog = json.load(open(sys.argv[1]))
country = next(c for c in catalog["countries"] if c["id"] == sys.argv[2])
keys = set()
for part in country["parts"]:
    min_lon, min_lat, max_lon, max_lat = part["bbox"]
    for lat in range(math.floor(min_lat), math.ceil(max_lat)):
        for lon in range(math.floor(min_lon), math.ceil(max_lon)):
            keys.add((lat, lon))
print("\n".join(f"{lat},{lon}" for lat, lon in sorted(keys)))
