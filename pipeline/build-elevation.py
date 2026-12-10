#!/usr/bin/env python3
"""Ülke yükseklik paketi (docs/offline-all-plan.md): Copernicus DEM GLO-90 -> tek dosya (MNEL v1).

Kaynak: Copernicus DEM GLO-90 (AWS açık veri, hesapsız). Lisans: Copernicus WorldDEM-90 "Full, Free & Open";
uygulamada atıf zorunlu ("produced using Copernicus WorldDEM-90 © DLR e.V. 2010-2014 and © Airbus Defence and
Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved").

Biçim (küçük uçlu):
  "MNEL", u16 sürüm (1), u16 döşeme sayısı N
  N x (i16 enlem, i16 boylam, u16 genişlik, u16 yükseklik, u64 konum, u32 uzunluk)   # güneybatı köşe, tam derece
  döşemeler: zlib(int16 metre, satır satır kuzeyden güneye, her satırda soldan farklar)
Örnek (r, c) noktası: enlem = enlem0 + 1 - r / yükseklik, boylam = boylam0 + c / genişlik (GLO-90 piksel = nokta).
Denizde döşeme yok: uygulama yüksekliği 0 kabul eder.

Çalıştırma (Docker, infra/elevation/build.sh): build-elevation.py <çıktı> <minLon> <minLat> <maxLon> <maxLat> <önbellek>
[döşeme listesi: satır başına "enlem,boylam"; ülkenin il sınır kutularına değen döşemeler (tiles-for-country.py)]
"""

import math
import os
import struct
import sys
import urllib.error
import urllib.request
import zlib

import numpy as np
from osgeo import gdal

gdal.UseExceptions()
BASE = "https://copernicus-dem-90m.s3.amazonaws.com"


def tile_name(lat, lon):
    ns = f"{'N' if lat >= 0 else 'S'}{abs(lat):02d}_00"
    ew = f"{'E' if lon >= 0 else 'W'}{abs(lon):03d}_00"
    return f"Copernicus_DSM_COG_30_{ns}_{ew}_DEM"


def fetch(lat, lon, cache):
    name = tile_name(lat, lon)
    path = os.path.join(cache, name + ".tif")
    if os.path.exists(path):
        return path
    if os.path.exists(path + ".none"):
        return None
    try:
        urllib.request.urlretrieve(f"{BASE}/{name}/{name}.tif", path + ".tmp")
    except urllib.error.HTTPError as e:
        if e.code in (403, 404):  # deniz: döşeme yok
            open(path + ".none", "w").close()
            return None
        raise
    os.replace(path + ".tmp", path)
    return path


def encode(path, lat, lon):
    ds = gdal.Open(path)
    x0, dx, _, y0, _, dy = ds.GetGeoTransform()
    w, h = ds.RasterXSize, ds.RasterYSize
    # Piksel = nokta: ilk piksel merkezi tam derecede olmalı (biçim bunu varsayar).
    assert abs(x0 + dx / 2 - lon) < 1e-6 and abs(y0 + dy / 2 - (lat + 1)) < 1e-6, (path, x0, y0)
    a = np.round(ds.GetRasterBand(1).ReadAsArray()).astype(np.int16)
    return w, h, zlib.compress(np.diff(a, axis=1, prepend=0).astype("<i2").tobytes(), 9)


def main(out, min_lon, min_lat, max_lon, max_lat, cache, only=None):
    os.makedirs(cache, exist_ok=True)
    wanted = {tuple(int(v) for v in line.split(",")) for line in open(only) if line.strip()} if only else None
    tiles = []
    for lat in range(math.floor(float(min_lat)), math.ceil(float(max_lat))):
        for lon in range(math.floor(float(min_lon)), math.ceil(float(max_lon))):
            if wanted is not None and (lat, lon) not in wanted:
                continue
            path = fetch(lat, lon, cache)
            if path:
                tiles.append((lat, lon, *encode(path, lat, lon)))
    header = 4 + 2 + 2 + len(tiles) * 20
    with open(out + ".tmp", "wb") as f:
        f.write(b"MNEL" + struct.pack("<HH", 1, len(tiles)))
        offset = header
        for lat, lon, w, h, blob in tiles:
            f.write(struct.pack("<hhHHQI", lat, lon, w, h, offset, len(blob)))
            offset += len(blob)
        for *_, blob in tiles:
            f.write(blob)
    os.replace(out + ".tmp", out)
    print(f"wrote {out}: {len(tiles)} tiles, {os.path.getsize(out)} bytes", flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:8])
