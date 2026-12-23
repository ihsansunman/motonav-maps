#!/usr/bin/env python3
"""Ülke harita arşivinden bölge bölge PMTiles keser (docs/offline-maps-plan.md, docs/europe-plan.md).
Girdi: kaynak arşiv (Türkiye: infra/data/tiles/tr.pmtiles; diğer ülkeler: doğrudan Protomaps günlük derlemesinin
adresi) ve bölge sınırları (geoBoundaries, kaynak OSM, CC BY-SA 2.0; sınırlar yalnızca kesim için kullanılır, yayınlanan
döşemeler OSM/ODbL). Ülke ayarları: infra/maps-repo/pipeline/countries.json. Çıktı: <klasör>/<bölge kimliği>.pmtiles ve
parts.json (id, ad, dosya, bayt, sha256, bbox). Kullanım: python3 infra/tiles/extract-provinces.py
[<pmtiles aracı> <kaynak arşiv ya da adres> <çıktı klasörü> [ülke=TR]]  (aylık hat: motonav-maps pipeline/monthly.sh)
"""
import hashlib
import json
import pathlib
import subprocess
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATA = ROOT / "infra/data"
SRC = DATA / "tiles/tr.pmtiles"
OUT = DATA / "tiles/provinces"
BOUNDS_URL = "https://github.com/wmgeolab/geoBoundaries/raw/9469f09/releaseData/gbOpen/TUR/ADM1/geoBoundaries-TUR-ADM1_simplified.geojson"
BOUNDS = DATA / "regions/tur-adm1.geojson"
PMTILES = DATA / "bin/pmtiles"


def bbox(geom):
    xs, ys = [], []

    def walk(c):
        if isinstance(c[0], (int, float)):
            xs.append(c[0])
            ys.append(c[1])
        else:
            for x in c:
                walk(x)

    walk(geom["coordinates"])
    return [round(min(xs), 4), round(min(ys), 4), round(max(xs), 4), round(max(ys), 4)]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def country_config(code):
    """countries.json: betiğin yanında (motonav-maps pipeline/) ya da kaynak repoda."""
    here = pathlib.Path(__file__).resolve().parent
    for path in (here / "countries.json", ROOT / "infra/maps-repo/pipeline/countries.json"):
        if path.exists():
            return json.loads(path.read_text())[code]
    raise SystemExit("countries.json bulunamadı")


def region_id(props, ids):
    """Bölge kimliği: sınır dosyasındaki ISO 3166-2 kodu, yoksa countries.json ids eşlemesi."""
    iso = props.get("shapeISO") or ""
    if "-" in iso:
        return iso
    name = props["shapeName"]
    if name not in ids:
        raise SystemExit(f"bölge kimliği yok: {name} (countries.json ids)")
    return ids[name]


def main():
    global PMTILES, SRC, OUT, BOUNDS
    country = "TR"
    bounds_url = BOUNDS_URL
    ids = {}
    names = {}
    if len(sys.argv) >= 4:
        PMTILES, OUT = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[3])
        SRC = sys.argv[2]  # yol ya da https adresi (pmtiles extract uzak arşivden yalnızca gereken döşemeleri çeker)
        country = sys.argv[4] if len(sys.argv) > 4 else "TR"
        cfg = country_config(country)
        bounds_url = cfg["bounds"]
        ids = cfg.get("ids", {})
        names = cfg.get("names", {})
        BOUNDS = OUT / f"{country.lower()}-bounds.geojson"
    if not BOUNDS.exists():
        BOUNDS.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(bounds_url, BOUNDS)
    OUT.mkdir(parents=True, exist_ok=True)
    features = json.loads(BOUNDS.read_text())["features"]
    parts = []
    for f in sorted(features, key=lambda f: region_id(f["properties"], ids)):
        iso = region_id(f["properties"], ids)
        name = names.get(iso, f["properties"]["shapeName"])
        region = OUT / f"{iso}.geojson"
        region.write_text(json.dumps({"type": "FeatureCollection", "features": [f]}))
        out = OUT / f"{iso}.pmtiles"
        if not out.exists():
            subprocess.run([str(PMTILES), "extract", str(SRC), str(out), f"--region={region}"], check=True, capture_output=True)
        region.unlink()
        parts.append({"id": iso, "name": {"tr": name, "en": name}, "file": out.name, "bytes": out.stat().st_size,
                      "sha256": sha256(out), "bbox": bbox(f["geometry"])})
        print(f"{iso} {name} {out.stat().st_size / 1048576:.0f} MB", flush=True)
    (OUT / "parts.json").write_text(json.dumps(parts, ensure_ascii=False, indent=1))
    print(f"toplam {sum(p['bytes'] for p in parts) / 1073741824:.2f} GB, {len(parts)} bölge", file=sys.stderr)


if __name__ == "__main__":
    main()
