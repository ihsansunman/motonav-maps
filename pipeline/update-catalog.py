#!/usr/bin/env python3
"""regions.json'da bir ülkenin (çalışma klasöründeki `country`) harita (TR'de tamamı + iller), rota (ana yollar + bölge
bölge; TR'de eski tek parça) ve arama girdilerini aylık çıktıyla günceller. `available` değişmez: yeni ülke uygulama
sürümüyle açılır (docs/europe-plan.md 5. adım).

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
    cc = open(os.path.join(work, "country")).read().strip()
    lc = cc.lower()
    entry = next(c for c in catalog["countries"] if c["id"] == cc)
    have = lambda name: os.path.exists(os.path.join(work, name))  # noqa: E731
    n = entry["name"]

    def pack(key, pack_id, tr, en):
        """Ülke paketi girdisi; yeni ülkede kimlik ve ad eklenir (uygulama her girdide id ister, yoksa katalog okunmaz)."""
        return entry.setdefault(key, {"id": pack_id, "name": {"tr": f"{n['tr']} {tr}", "en": f"{n['en']} {en}"}})
    if have(f"{lc}-{date}.pmtiles"):  # ülkenin tek parça haritası (yalnızca TR)
        whole = publish(os.path.join(work, f"{lc}-{date}.pmtiles"), f"{lc}-map.pmtiles")
        pack("whole", cc, "tamamı", "whole country").update(whole)
        if cc == "TR":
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

    entry["parts"] = sorted((with_routing(p) for p in parts), key=lambda p: p["name"]["tr"])
    if f"{cc}-routing-base" in split:
        entry["routing_base"] = split_entry(f"{cc}-routing-base", {"tr": f"{n['tr']} ana yollar rota verisi", "en": f"{n['en']} main roads routing data"})
    if have(f"{lc}-routing.tar.gz"):  # eski tek parça rota (yalnızca TR, 0.6.x)
        pack("routing", f"{cc}-routing", "rota verisi", "routing data").update(publish(os.path.join(work, f"{lc}-routing.tar.gz"), f"{lc}-routing.tar.gz"))
    pack("search", f"{cc}-search", "arama verisi", "search data").update(publish(os.path.join(work, f"{lc}-search.sqlite.gz"), f"{lc}-search.sqlite.gz"))
    if "elevation" in entry:  # yükseklik bir kerelik üretilir; yayındaki dosya taşınır (publish.sh)
        elevation = publish(os.path.join(work, f"{lc}-elevation.bin.gz"), f"{lc}-elevation.bin.gz", entry["elevation"]["sha256"])
        entry["elevation"].update({k: v for k, v in elevation.items() if k != "built"})
    missing = [p.get("file") for p in _parts_with_url(entry) if not all(k in p for k in ("id", "url", "bytes", "sha256", "built"))]
    if missing:  # uygulamanın katalog okuyucusu (shared Catalog.kt parsePart) bu alanları zorunlu tutar
        raise SystemExit(f"katalog girdisinde eksik alan: {missing}")
    with open(catalog_path, "w") as f:
        f.write(json.dumps(catalog, ensure_ascii=False, indent=1) + "\n")
    print(f"regions.json: {cc} {built}, {len(parts)} bölge")


def _parts_with_url(o):
    if isinstance(o, dict):
        if "url" in o:
            yield o
        for v in o.values():
            yield from _parts_with_url(v)
    elif isinstance(o, list):
        for v in o:
            yield from _parts_with_url(v)


if __name__ == "__main__":
    main(*sys.argv[1:6])
