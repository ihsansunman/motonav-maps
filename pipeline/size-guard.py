#!/usr/bin/env python3
"""Yayından önce boyut bekçisi (ülke: çalışma klasöründeki `country`; ilk yayında yalnızca boyut raporlanır): yeni paketler katalogdaki (yayındaki) sürüme göre fazla büyüdüyse yayını durdurur.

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
    cc = open(os.path.join(work, "country")).read().strip()
    lc = cc.lower()
    entry = next(c for c in json.load(open(catalog_path))["countries"] if c["id"] == cc)
    old_parts = sum(p["bytes"] for p in entry.get("parts", []))
    old_split = entry.get("routing_base", {}).get("bytes", 0) + sum(p.get("routing", {}).get("bytes", 0) for p in entry.get("parts", []))
    size = lambda path: os.path.getsize(path) if os.path.exists(path) else 0  # noqa: E731
    checks = [
        ("harita (tamamı)", entry.get("whole", {}).get("bytes", 0), size(os.path.join(work, f"{lc}-{date}.pmtiles"))),
        ("harita (bölgeler toplamı)", old_parts, sum(map(size, glob.glob(os.path.join(work, "provinces", f"{cc}-*.pmtiles"))))),
        ("rota (tek parça)", entry.get("routing", {}).get("bytes", 0), size(os.path.join(work, f"{lc}-routing.tar.gz"))),
        ("arama", entry.get("search", {}).get("bytes", 0), size(os.path.join(work, f"{lc}-search.sqlite.gz"))),
        ("rota (bölge bölge toplamı)", old_split, sum(map(size, glob.glob(os.path.join(work, "routing-split", "*.tar.gz"))))),
    ]
    checks = [c for c in checks if c[1] or c[2]]  # ülkede olmayan paket (ör. tek parça harita) atlanır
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
