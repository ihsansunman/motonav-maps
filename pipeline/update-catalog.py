#!/usr/bin/env python3
"""regions.json'da Türkiye'nin harita (tamamı + iller), rota (tek parça; ana yollar + il il) ve arama girdilerini
aylık çıktıyla günceller.

Kullanım: update-catalog.py <regions.json> <çalışma klasörü> <YYYYMMDD> <Release etiketi> <yayın klasörü>
Tüm dosyalar tek Release'te (publish.sh), standart adlarla: <bölge>-<paket>[-tür].<uzantı>, küçük harf (tr-map.pmtiles,
tr-01-map.pmtiles, tr-01-routing.tar.gz, tr-routing-base.tar.gz, tr-routing.tar.gz, tr-search.sqlite.gz,
tr-elevation.bin.gz). Çalışma klasöründeki adlar değişmez; dosyalar yayın klasörüne bu adlarla bağlanır. Yükseklik
dosyası aynı kalır (çalışma klasöründe tr-elevation.bin.gz). Uygulama yerel dosyayı paket kimliğiyle adlandırır, adres
adından bağımsız. Diğer ülkeler değişmez.
"""
import hashlib
import json
import os
import sys

REPO = "https://github.com/ihsansunman/motonav-maps/releases/download"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main(catalog_path, work, date, tag, release_dir):
    built = f"{date[:4]}-{date[4:6]}-{date[6:]}"
    os.makedirs(release_dir, exist_ok=True)

    def publish(path, name, digest=None):
        """Dosyayı yayın klasörüne standart adıyla bağlar; katalog girdisi."""
        target = os.path.join(release_dir, name)
        if os.path.exists(target):
            os.remove(target)
        os.link(path, target)
        return {"file": name, "url": f"{REPO}/{tag}/{name}", "bytes": os.path.getsize(path), "sha256": digest or sha256(path), "built": built}

    catalog = json.load(open(catalog_path))
    tr = next(c for c in catalog["countries"] if c["id"] == "TR")
    whole = publish(os.path.join(work, f"tr-{date}.pmtiles"), "tr-map.pmtiles")
    tr["whole"].update(whole)
    catalog["regions"][0].update(whole)  # 0.4.x uygulamalar (katalog v1)
    parts = json.load(open(os.path.join(work, "provinces", "parts.json")))
    split_path = os.path.join(work, "routing-split", "routing-parts.json")
    split = json.load(open(split_path)) if os.path.exists(split_path) else {}

    def split_entry(pack_id, names):
        s = split[pack_id]
        path = os.path.join(work, "routing-split", s["file"])
        return {"id": pack_id, "name": names, **publish(path, f"{pack_id.lower()}.tar.gz", s["sha256"])}

    def with_routing(p):
        path = os.path.join(work, "provinces", p["file"])
        out = {**p, **publish(path, f"{p['id'].lower()}-map.pmtiles", p.get("sha256"))}
        rid = f"{p['id']}-routing"
        if rid in split:
            out["routing"] = split_entry(rid, {k: f"{v} rota verisi" if k == "tr" else f"{v} routing data" for k, v in p["name"].items()})
        return out

    tr["parts"] = sorted((with_routing(p) for p in parts), key=lambda p: p["name"]["tr"])
    if "TR-routing-base" in split:
        tr["routing_base"] = split_entry("TR-routing-base", {"tr": "Türkiye ana yollar rota verisi", "en": "Turkey main roads routing data"})
    tr["routing"].update(publish(os.path.join(work, "tr-routing.tar.gz"), "tr-routing.tar.gz"))
    tr["search"].update(publish(os.path.join(work, "tr-search.sqlite.gz"), "tr-search.sqlite.gz"))
    elevation = publish(os.path.join(work, "tr-elevation.bin.gz"), "tr-elevation.bin.gz", tr["elevation"]["sha256"])
    tr["elevation"].update({k: v for k, v in elevation.items() if k != "built"})
    with open(catalog_path, "w") as f:
        f.write(json.dumps(catalog, ensure_ascii=False, indent=1) + "\n")
    print(f"regions.json: {built}, {len(parts)} il")


if __name__ == "__main__":
    main(*sys.argv[1:6])
