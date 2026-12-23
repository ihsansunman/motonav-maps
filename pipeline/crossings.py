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
                if len(sides[w.id]) == 2:
                    borders.append((LineString(line), next(iter(sides[w.id] - {cc}))))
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
            there = {c["way"] for c in data[b] if c["to"] == a}
            rows = [c for c in data[a] if c["to"] == b and c["way"] in there]
            if rows:
                rows.sort(key=lambda c: (c["class"], c["lat"], c["lon"]))
                table[f"{a}-{b}"] = ";".join(f"{c['lat']},{c['lon']},{c['class']},{c['dir']}" for c in rows)
                print(f"{a}-{b}: {len(rows)} geçiş")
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
