#!/usr/bin/env python3
"""Ülke arama dizini (docs/offline-all-plan.md, O2): OSM PBF -> tek SQLite (FTS4).

Yerleşimler, önemli yerler (POI), sokaklar ve adresler; her kayda ilçe, il ayrıntısı (OSM idari sınırları,
admin_level 4 ve 6; ülkeye göre PROVINCE_LEVEL, DISTRICT_LEVEL). Arama metni normalize edilir (Türkçe harfler katlanır, küçük harf); uygulama sorguyu aynı
kuralla normalize eder (android .../data/OfflineGeocodingProvider.kt, normalizeForSearch). Önemli kayıtlar küçük
docid alır: FTS sonuçları docid sırasıyla döner, LIMIT önce önemlileri getirir.

Çalıştırma (Docker, infra/geocode/build.sh): build-geocoder.py <pbf> <çıktı.sqlite> <ülke kodu> <yapım tarihi>
"""

import math
import sqlite3
import sys
import unicodedata
from array import array

import numpy as np
import osmium
import shapely
from shapely import wkb

# Tür kodu (uygulamada simge/sıralama için) ve önem sırası (küçük = önce).
CITY, TOWN, SUBURB, VILLAGE, QUARTER, HAMLET, POI, MAJOR_POI, STREET, ADDRESS, NATURE, FUEL = range(12)
PLACE_KINDS = {
    "city": CITY,
    "town": TOWN,
    "suburb": SUBURB,
    "borough": SUBURB,
    "village": VILLAGE,
    "neighbourhood": QUARTER,
    "quarter": QUARTER,
    "hamlet": HAMLET,
    "locality": HAMLET,
    "island": HAMLET,
    "isolated_dwelling": HAMLET,
}
IMPORTANCE = {CITY: 0, TOWN: 1, SUBURB: 2, MAJOR_POI: 2, VILLAGE: 3, QUARTER: 4, POI: 5, HAMLET: 5, STREET: 6, ADDRESS: 7, NATURE: 2, FUEL: 5}
POI_KEYS = ("amenity", "shop", "tourism", "leisure", "historic", "aeroway", "railway", "office", "craft", "healthcare")
NATURAL = {"water", "peak", "volcano", "beach", "bay", "cape", "spring", "waterfall", "cave_entrance", "glacier", "saddle"}
MAJOR = {("aeroway", "aerodrome"), ("railway", "station"), ("amenity", "university"), ("tourism", "attraction")}
SKIP_AMENITY = {"bench", "waste_basket", "parking_space", "vending_machine", "bicycle_parking", "toilets", "telephone"}
STREET_TYPES = {
    "motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "living_street",
    "pedestrian", "service", "track", "road", "motorway_link", "trunk_link", "primary_link", "secondary_link",
}
STREET_GRID_DEG = 0.015
# Büyük ülkelerde (DE ~24 milyon kayıt) bellek sınırı: veritabanına yazma bu boyutta parçalarla.
CHUNK = 500_000
# Ters arama için ızgara: 0,01° (~1 km) hücre.
CELL = 100
FOLD = str.maketrans({"ı": "i", "İ": "i", "I": "i", "ç": "c", "ğ": "g", "ö": "o", "ş": "s", "ü": "u",
                      "ł": "l", "đ": "d"})  # ł ve đ ayrışmaz (NFKD), elle katlanır


def normalize(text):
    """Arama metni: Türkçe katlama, aksan atma, küçük harf; harf/rakam dışı boşluk (uygulamayla aynı kural)."""
    s = unicodedata.normalize("NFKD", text.translate(FOLD).lower())
    s = "".join(c for c in s if not unicodedata.combining(c)).translate(FOLD)
    return " ".join("".join(c if c.isalnum() else " " for c in s).split())


def cell(lat, lon):
    return int(math.floor(lat * CELL)) * 100000 + int(math.floor(lon * CELL))


def poi_kind(tags):
    if tags.get("amenity") == "fuel":
        return FUEL
    nat = tags.get("natural")
    if nat in NATURAL or tags.get("mountain_pass") == "yes":
        return NATURE
    for key in POI_KEYS:
        value = tags.get(key)
        if value and value != "no" and not (key == "amenity" and value in SKIP_AMENITY):
            return MAJOR_POI if (key, value) in MAJOR else POI
    return None


# Çok dilli ülkelerde diğer resmî dillerdeki adlar da aranır ("Luik" -> Liège, "Genf" -> Genève); görünen ad değişmez.
OTHER_LANGUAGES = {"BE": ("nl", "fr", "de"), "CH": ("de", "fr", "it")}


def other_names(tags, country):
    """Aramada eşleşecek diğer adlar (İngilizce ve ülkenin resmî dilleri), görünen ad hariç."""
    names = [tags.get(f"name:{lang}") for lang in ("en", *OTHER_LANGUAGES.get(country, ()))]
    return " ".join(dict.fromkeys(n for n in names if n and n != tags.get("name"))) or None


def record_name(tags):
    """Kayıt adı; adsız akaryakıt istasyonu marka/işletmeciyle, o da yoksa boş (yakıt planı için; aramada çıkmaz)."""
    name = tags.get("name")
    if name or tags.get("amenity") != "fuel":
        return name
    return tags.get("brand") or tags.get("operator") or ""


class Records:
    """Kayıtlar sütun sütun (tuple listesi yerine): 24 milyon kayıtta bellek ~5 kat az."""

    def __init__(self):
        self.kind = array("b")
        self.name = []
        self.other = {}  # seyrek: sıra -> diğer dillerdeki adlar
        self.lat = array("d")
        self.lon = array("d")
        self.pop = array("q")

    def add(self, kind, name, other, lat, lon, pop=0):
        if other:
            self.other[len(self.name)] = other
        self.kind.append(kind)
        self.name.append(name)
        self.lat.append(lat)
        self.lon.append(lon)
        self.pop.append(pop)

    def __len__(self):
        return len(self.name)


# Sonuç satırındaki "ilçe, il": OSM admin_level ülkeye göre değişir. Varsayılan il 4, ilçe 6 (TR, DE, IT, ES, FR, AT, ...).
PROVINCE_LEVEL = {"PT": 6}  # distrito
# Belediye (gemeente, comună, občina, općina, município); CH ve CZ'de 6 resmî birim adı verir ("Korporation Ursern", "SO ORP ...").
DISTRICT_LEVEL = {"CH": 8, "CZ": 8, "NL": 8, "RO": 8, "SI": 8, "HR": 7, "PT": 7}


def admin_index(admins, lat, lon):
    """Her kayıt için içinde kaldığı idari bölgenin sırası (-1: yok; çakışmada sonraki bölge).

    Bölge bölge: sınır kutusundaki noktalar seçilir, hazırlanmış (indeksli) çokgenle tek seferde denenir. Nokta
    ağacıyla `within` sorgusu çokgeni hazırlamadığı için büyük ülkede saatler sürüyordu (IT, DE).
    """
    found = np.full(len(lat), -1, dtype=np.int32)
    for j, (_, geom) in enumerate(admins):
        x0, y0, x1, y1 = geom.bounds
        cand = np.flatnonzero((lon >= x0) & (lon <= x1) & (lat >= y0) & (lat <= y1))
        if cand.size:
            shapely.prepare(geom)
            found[cand[shapely.contains_xy(geom, lon[cand], lat[cand])]] = j
            shapely.destroy_prepared(geom)
    return found


def main(pbf, out, country, built):
    records = Records()
    streets = {}  # norm name -> [(name, lat, lon)]
    province_level, district_level = PROVINCE_LEVEL.get(country, 4), DISTRICT_LEVEL.get(country, 6)
    admins = {province_level: [], district_level: []}  # admin_level -> [(name, geometry)]
    factory = osmium.geom.WKBFactory()
    fp = (
        osmium.FileProcessor(pbf)
        .with_locations()
        .with_areas(osmium.filter.KeyFilter("boundary", *POI_KEYS, "natural", "place"))
        .with_filter(osmium.filter.KeyFilter("name", "addr:housenumber", "boundary", "amenity"))
    )
    for obj in fp:
        tags = obj.tags
        name = record_name(tags)
        if obj.is_area():
            if tags.get("boundary") == "administrative" and name and tags.get("admin_level") in (str(province_level), str(district_level)):
                try:
                    admins[int(tags["admin_level"])].append((name, wkb.loads(factory.create_multipolygon(obj), hex=True)))
                except RuntimeError:
                    pass
                continue
            if name is None or (not name and tags.get("amenity") != "fuel") or "highway" in tags:
                continue
            kind = PLACE_KINDS.get(tags.get("place")) if "place" in tags else poi_kind(tags)
            if kind is None:
                continue
            try:
                p = wkb.loads(factory.create_multipolygon(obj), hex=True).representative_point()
            except (RuntimeError, shapely.errors.GEOSException):
                continue
            records.add(kind, name, other_names(tags, country), p.y, p.x)
        elif obj.is_node():
            loc = obj.location
            if name is not None:
                kind = PLACE_KINDS.get(tags.get("place")) if "place" in tags else poi_kind(tags)
                if kind is not None:
                    pop = tags.get("population", "0")
                    records.add(kind, name, other_names(tags, country), loc.lat, loc.lon, int(pop) if pop.isdigit() else 0)
                    continue
            if "addr:housenumber" in tags and "addr:street" in tags:
                label = f"{tags['addr:street']} {tags['addr:housenumber']}"
                records.add(ADDRESS, label, None, loc.lat, loc.lon)
        elif obj.is_way():
            if name and tags.get("highway") in STREET_TYPES and len(obj.nodes) > 1:
                mid = obj.nodes[len(obj.nodes) // 2]
                if mid.location.valid():
                    streets.setdefault(normalize(name), []).append((name, mid.lat, mid.lon))
            elif "addr:housenumber" in tags and "addr:street" in tags and obj.is_closed() and obj.nodes[0].location.valid():
                n = obj.nodes[0]
                records.add(ADDRESS, f"{tags['addr:street']} {tags['addr:housenumber']}", None, n.lat, n.lon)

    # Aynı adlı sokak parçaları: aynı ~1,5 km'lik ızgara hücresindekiler tek kayıt (ilk parça noktası).
    for parts in streets.values():
        reps = {}
        for name, lat, lon in parts:
            reps.setdefault((math.floor(lat / STREET_GRID_DEG), math.floor(lon / STREET_GRID_DEG)), (name, lat, lon))
        for n, la, lo in reps.values():
            records.add(STREET, n, None, la, lo)
    streets = None
    print(f"records {len(records)}, provinces {len(admins[province_level])}, districts {len(admins[district_level])}", flush=True)

    lat = np.frombuffer(records.lat, dtype=np.float64)
    lon = np.frombuffer(records.lon, dtype=np.float64)
    district = admin_index(admins[district_level], lat, lon)
    province = admin_index(admins[province_level], lat, lon)

    # Sıra: önem, sonra nüfus (büyük önce), sonra ada göre (ad sırası numpy dışında, önem+nüfus grupları içinde).
    importance = np.array([IMPORTANCE[k] for k in range(max(IMPORTANCE) + 1)], dtype=np.int8)[np.frombuffer(records.kind, dtype=np.int8)]
    order = np.lexsort((-np.frombuffer(records.pop, dtype=np.int64), importance))
    keys = np.stack((importance[order], np.frombuffer(records.pop, dtype=np.int64)[order]), axis=1)
    bounds = np.flatnonzero(np.any(keys[1:] != keys[:-1], axis=1)) + 1
    for a, b in zip(np.concatenate(([0], bounds)), np.concatenate((bounds, [len(order)]))):
        group = order[a:b]
        order[a:b] = sorted(group.tolist(), key=records.name.__getitem__)
    keys = bounds = importance = None

    db = sqlite3.connect(out)
    db.executescript(
        """
        PRAGMA page_size = 4096;
        CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE places(id INTEGER PRIMARY KEY, name TEXT NOT NULL, kind INTEGER NOT NULL, detail TEXT,
                            lat REAL NOT NULL, lon REAL NOT NULL, cell INTEGER NOT NULL);
        CREATE VIRTUAL TABLE search USING fts4(content="", text, prefix="2,3");
        """
    )
    def admin_name(level, found, i):
        j = found[i]
        return admins[level][j][0] if j >= 0 else None

    for start in range(0, len(order), CHUNK):
        rows, texts = [], []
        for docid, i in enumerate(order[start : start + CHUNK].tolist(), start=start + 1):
            name, other, la, lo = records.name[i], records.other.get(i), records.lat[i], records.lon[i]
            detail = [n for n in (admin_name(district_level, district, i), admin_name(province_level, province, i)) if n and n != name]
            detail = ", ".join(dict.fromkeys(detail)) or None
            rows.append((docid, name, records.kind[i], detail, round(la, 6), round(lo, 6), cell(la, lo)))
            text = " ".join(t for t in (name, other, detail) if t) if name else ""
            texts.append((docid, normalize(text)))
        db.executemany("INSERT INTO places VALUES (?,?,?,?,?,?,?)", rows)
        db.executemany("INSERT INTO search(docid, text) VALUES (?,?)", texts)
    db.execute("CREATE INDEX places_cell ON places(cell)")
    db.executemany("INSERT INTO meta VALUES (?,?)", [("country", country), ("built", built), ("schema", "2")])
    db.commit()
    db.execute("INSERT INTO search(search) VALUES ('optimize')")
    db.commit()
    db.execute("VACUUM")
    db.close()
    print(f"wrote {out}: {len(order)} places", flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:5])
