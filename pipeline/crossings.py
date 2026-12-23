#!/usr/bin/env python3
"""Ülke sınırını kesen ana yollar (docs/cross-border-plan.md): telefonda ülkeler arası rota iki ülkenin rotasını bu
noktalardan birinde birleştirir.

Kullanım:
  crossings.py extract <ülke.osm.pbf> <ÜLKE> <çıktı.json>   ülkenin OSM verisinden geçişler
  crossings.py merge <katalog.json>... -- <ülke.json>...     iki komşunun da verisinde olan geçişler kataloğa yazılır

Yalnızca otoyol-tertiary: Valhalla'nın üst seviyelerinde (ana yollar paketi), bölge paketi inmese de telefondadır.
Katalog alanı `crossings`: {"AT-SI": "enlem,boylam,sınıf,yön;..."}; anahtar alfabetik; sınıf 0 otoyol ... 4 tertiary; yön 0 iki
yönlü, 1 ilk ülkeden ikinciye, 2 ikinciden ilkine (tek yönlü yol, ör. otoyolun bir şeridi).
Büyük ülkede girdi önce `osmium tags-filter` ile süzülür (crossings.yml); betik süzülmüş ve ham dosyayı aynı okur.
"""
import json
import sys

CLASSES = {"motorway": 0, "trunk": 1, "primary": 2, "secondary": 3, "tertiary": 4}
CLOSED = {"no", "private", "agricultural", "forestry", "delivery"}
END_EPS = 1 / 111_000
SIDE_M = 30 / 111_000  # yönü anlamak için geçişin iki yanına bakılan uzaklık (derece)


def drivable(tags):
    for key in ("motorcycle", "motor_vehicle", "vehicle", "access"):  # özelden genele: ilk bulunan geçerli
        if key in tags:
            return tags[key] not in CLOSED
    return True


def extract(pbf, cc, out):
    import osmium
    from shapely import STRtree
    from shapely.geometry import LineString, Point
    from shapely.ops import polygonize, unary_union
    from shapely.prepared import prep

    sides = {}  # sınır yolu -> ülkeler
    for r in osmium.FileProcessor(pbf, osmium.osm.RELATION):
        t = r.tags
        code = t.get("ISO3166-1:alpha2") or t.get("ISO3166-1")
        if t.get("boundary") == "administrative" and t.get("admin_level") == "2" and code:
            for m in r.members:
                if m.type == "w":
                    sides.setdefault(m.ref, set()).add(code)
    borders, own, roads = [], [], []
    for w in osmium.FileProcessor(pbf, osmium.osm.NODE | osmium.osm.WAY).with_locations():
        if not w.is_way():
            continue
        cls = CLASSES.get(w.tags.get("highway", "").removesuffix("_link"))
        if w.id not in sides and cls is None:
            continue
        line = [(n.lon, n.lat) for n in w.nodes if n.location.valid()]
        if len(line) < 2:
            continue
        if w.id in sides:
            if cc in sides[w.id]:
                own.append(LineString(line))
                borders += [(LineString(line), other) for other in sides[w.id] - {cc}]
        elif drivable(w.tags) and not w.tags.get("highway").endswith("_link"):
            oneway = w.tags.get("oneway", "yes" if cls == 0 or w.tags.get("junction") == "roundabout" else "no")
            roads.append((w.id, cls, oneway, LineString(line)))
    inside = prep(unary_union(list(polygonize(unary_union(own)))))
    tree = STRtree([b[0] for b in borders])
    found = []
    for way, cls, oneway, line in roads:
        for i in tree.query(line, predicate="intersects"):
            border, other = borders[i]
            hit = line.intersection(border)
            for p in getattr(hit, "geoms", [hit]):
                if p.geom_type != "Point":
                    continue  # yol sınır boyunca gidiyor
                at = line.project(p)
                before, after = (inside.contains(Point(line.interpolate(max(0, min(line.length, at + d))))) for d in (-SIDE_M, SIDE_M))
                # Yol tam sınırda bölünmüşse (sık: tüneller, otoyollar) öteki yan başka bir yoldadır; komşunun verisi
                # aynı noktayı kendi yanından verir, eşleşme merge'de doğrulanır.
                if at < END_EPS:
                    before = not after
                elif at > line.length - END_EPS:
                    after = not before
                if before == after:
                    continue  # sınıra değip dönüyor
                out_dir = 1 if before else 2  # 1: bu ülkeden komşuya
                if oneway in ("yes", "true", "1"):
                    direction = out_dir
                elif oneway == "-1":
                    direction = 3 - out_dir
                else:
                    direction = 0
                found.append({"way": way, "to": other, "lat": round(p.y, 5), "lon": round(p.x, 5), "class": cls, "dir": direction})
    json.dump({"country": cc, "crossings": found}, open(out, "w"))
    count = {}
    for f in found:
        count[f["to"]] = count.get(f["to"], 0) + 1
    print(cc, len(borders), "sınır yolu,", len(found), "geçiş", count, "ülke alanı", "var" if own else "YOK")


def near(a, b):
    """~15 m içinde: iki ülkenin verisi aynı sınır noktasını verir, farklı gün indirilmişse az oynayabilir."""
    return abs(a["lat"] - b["lat"]) < 0.00015 and abs(a["lon"] - b["lon"]) < 0.0002


# Listede mutlaka olması gereken büyük geçişler (otoyol/trunk/primary, 5 km içinde): eksikse katalog yazılmaz.
KNOWN = {
    "Brenner": ("AT-IT", 47.003, 11.508), "Tarvisio": ("AT-IT", 46.53, 13.63), "Kiefersfelden": ("AT-DE", 47.60, 12.20),
    "Mikulov": ("AT-CZ", 48.77, 16.63), "Karavanke": ("AT-SI", 46.48, 14.01), "Šentilj": ("AT-SI", 46.69, 15.65),
    "D8/A17": ("CZ-DE", 50.80, 13.92), "Rozvadov": ("CZ-DE", 49.66, 12.49), "Görlitz": ("DE-PL", 51.18, 15.03),
    "Kehl": ("DE-FR", 48.573, 7.80), "Mulhouse": ("DE-FR", 47.78, 7.53), "Ventimiglia": ("FR-IT", 43.79, 7.53),
    "Mont Blanc": ("FR-IT", 45.85, 6.91), "Fréjus": ("FR-IT", 45.14, 6.68), "Irun": ("ES-FR", 43.34, -1.76),
    "La Jonquera": ("ES-FR", 42.46, 2.86), "Basel": ("CH-DE", 47.59, 7.60), "Chiasso": ("CH-IT", 45.83, 9.03),
    "Breda": ("BE-NL", 51.48, 4.73), "Cieszyn": ("CZ-PL", 49.72, 18.60), "Badajoz": ("ES-PT", 38.88, -7.03),
    "Emmerich": ("DE-NL", 51.90, 6.16), "Aachen": ("BE-DE", 50.72, 6.12), "Lille": ("BE-FR", 50.68, 3.23),
    "Obrežje": ("HR-SI", 45.845, 15.695), "Trieste": ("IT-SI", 45.63, 13.87), "St. Margrethen": ("AT-CH", 47.45, 9.65),
}


def missing_known(table, countries):
    out = []
    for name, (pair, lat, lon) in KNOWN.items():
        rows = [r.split(",") for r in table.get(pair, "").split(";") if r]
        found = any(int(r[2]) <= 2 and abs(float(r[0]) - lat) < 0.045 and abs(float(r[1]) - lon) < 0.065 for r in rows)
        if set(pair.split("-")) <= countries and not found:
            out.append(f"{name} ({pair})")
    return out


def merge(catalogs, files):
    data = {}
    for f in files:
        d = json.load(open(f))
        data[d["country"]] = d["crossings"]
    table = {}
    for a in sorted(data):
        for b in sorted(data):
            if a >= b:
                continue
            there = [c for c in data[b] if c["to"] == a]
            rows = []
            for c in data[a]:
                # Komşunun aynı yerdeki geçişi; yön onun gözünden tersidir (0 iki yönlü).
                if c["to"] == b and any(near(c, o) and o["dir"] == (3 - c["dir"] if c["dir"] else 0) for o in there):
                    if not any(near(c, o) and o["dir"] == c["dir"] for o in rows):
                        rows.append(c)
            if rows:
                rows.sort(key=lambda c: (c["class"], c["lat"], c["lon"]))
                table[f"{a}-{b}"] = ";".join(f"{c['lat']},{c['lon']},{c['class']},{c['dir']}" for c in rows)
                print(f"{a}-{b}: {len(rows)} geçiş")
    lost = missing_known(table, set(data))
    if lost:
        raise SystemExit(f"büyük sınır geçişleri eksik: {', '.join(lost)}")
    for path in catalogs:
        catalog = json.load(open(path))
        catalog["crossings"] = {**catalog.get("crossings", {}), **table}
        with open(path, "w") as f:
            f.write(json.dumps(catalog, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    if sys.argv[1] == "extract":
        extract(*sys.argv[2:5])
    else:
        split = sys.argv.index("--")
        merge(sys.argv[2:split], sys.argv[split + 1 :])
