#!/usr/bin/env python3
"""Katalogda ülkenin "elevation" girdisini yazar: elevation-catalog.py <regions.json> <ülke> <Release etiketi> <dosya>.

Uygulamanın katalog okuyucusu (shared Catalog.kt) id, url, bytes, sha256 ve built ister; hepsi yazılır.
"""
import datetime
import hashlib
import json
import os
import sys

REPO = "https://github.com/ihsansunman/motonav-maps/releases/download"


def main(catalog_path, cc, tag, path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    catalog = json.load(open(catalog_path))
    entry = next(c for c in catalog["countries"] if c["id"] == cc)
    n = entry["name"]
    name = os.path.basename(path)
    entry["elevation"] = {
        "id": f"{cc}-elevation",
        "name": {"tr": f"{n['tr']} yükseklik verisi", "en": f"{n['en']} elevation data"},
        "file": name,
        "url": f"{REPO}/{tag}/{name}",
        "bytes": os.path.getsize(path),
        "sha256": h.hexdigest(),
        "built": datetime.date.today().isoformat(),
    }
    with open(catalog_path, "w") as f:
        f.write(json.dumps(catalog, ensure_ascii=False, indent=1) + "\n")
    print(f"regions.json: {cc} yükseklik {entry['elevation']['bytes']} bayt ({tag})")


if __name__ == "__main__":
    main(*sys.argv[1:5])
