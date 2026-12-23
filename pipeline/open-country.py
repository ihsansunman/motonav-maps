#!/usr/bin/env python3
"""Hazırlanan ülkeleri kullanıcılara açar: girdiyi regions-next.json'dan regions.json'a taşır ("available": true).

Kullanım: open-country.py <ülke kodu>... (depo kökünde; sonra regions.json ve regions-next.json birlikte itilir)
Ülke, onu tanıyan uygulama sürümü (0.7.33+) üretime çıkmadan ve ürün sahibi onaylamadan açılmaz.
"""
import json
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
LIVE, NEXT = (os.path.join(ROOT, n) for n in ("regions.json", "regions-next.json"))


def main(codes):
    live, nxt = json.load(open(LIVE)), json.load(open(NEXT))
    for cc in codes:
        entry = next(c for c in nxt["countries"] if c["id"] == cc)
        for key in ("parts", "routing_base", "search", "elevation"):
            if not entry.get(key):
                raise SystemExit(f"{cc}: {key} eksik, açılmadı")
        nxt["countries"].remove(entry)
        old = next((i for i, c in enumerate(live["countries"]) if c["id"] == cc), None)
        if old is None:
            live["countries"].append({**entry, "available": True})
        else:
            live["countries"][old] = {**entry, "available": True}
        print(f"{cc} açıldı: {len(entry['parts'])} bölge")
    for path, data in ((LIVE, live), (NEXT, nxt)):
        with open(path, "w") as f:
            f.write(json.dumps(data, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    main([c.upper() for c in sys.argv[1:]])
