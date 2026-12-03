#!/usr/bin/env python3
"""Yayından önce boyut bekçisi: yeni paketler katalogdaki (yayındaki) sürüme göre fazla büyüdüyse yayını durdurur.

Kullanıcı her güncellemede bu dosyaları indirir; beklenmedik büyüme (ör. üreticiye yanlışlıkla eklenen veri) mobil
veriyi şişirir. Sınırı aşan her paket ve toplam indirme raporlanır.

Kullanım: size-guard.py <regions.json> <çalışma klasörü> <YYYYMMDD> [izin verilen büyüme, varsayılan 0.20]
Çıkış kodu 1: sınır aşıldı (elle çalıştırmada "allow_growth" ile geçilebilir).
"""
import glob
import json
import os
import sys


def main(catalog_path, work, date, limit=0.20):
    tr = next(c for c in json.load(open(catalog_path))["countries"] if c["id"] == "TR")
    old_parts = sum(p["bytes"] for p in tr.get("parts", []))
    old_split = tr.get("routing_base", {}).get("bytes", 0) + sum(p.get("routing", {}).get("bytes", 0) for p in tr.get("parts", []))
    size = os.path.getsize
    checks = [
        ("harita (tamamı)", tr["whole"]["bytes"], size(os.path.join(work, f"tr-{date}.pmtiles"))),
        ("harita (iller toplamı)", old_parts, sum(map(size, glob.glob(os.path.join(work, "provinces", "TR-*.pmtiles"))))),
        ("rota (tek parça)", tr.get("routing", {}).get("bytes", 0), size(os.path.join(work, "tr-routing.tar.gz"))),
        ("arama", tr.get("search", {}).get("bytes", 0), size(os.path.join(work, "tr-search.sqlite.gz"))),
        ("rota (il il toplamı)", old_split, sum(map(size, glob.glob(os.path.join(work, "routing-split", "*.tar.gz"))))),
    ]
    failed = False
    print("| Paket | Yayındaki | Yeni | Değişim |\n|---|---|---|---|")
    for name, old, new in checks:
        change = (new - old) / old if old else 0.0
        mark = " **SINIR AŞILDI**" if change > limit else ""
        failed |= change > limit
        print(f"| {name} | {old / 1e6:.1f} MB | {new / 1e6:.1f} MB | {change:+.1%}{mark} |")
    if failed:
        print(f"\nBir paket %{limit * 100:.0f}'den fazla büyüdü; yayın durdu.", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4]) if len(sys.argv) > 4 else 0.20)
