#!/usr/bin/env python3
"""Ülkenin eski Release'lerini siler: yalnızca yeni ve bir önceki regions.json'un URL'lerinde geçen etiketler kalır.

Kullanım: prune-releases.py <ülke kodu, küçük harf> <önceki regions.json> <yeni regions.json> [--dry-run]
Etiketi "<ülke>-" ile başlamayan Release'lere dokunmaz. Gerekli: gh (GH_TOKEN).
"""
import json
import re
import subprocess
import sys

TAG_IN_URL = re.compile(r"/releases/download/([^/]+)/")


def referenced_tags(path):
    with open(path) as f:
        return set(TAG_IN_URL.findall(f.read()))


def main(cc, previous, current, *flags):
    dry = "--dry-run" in flags
    keep = referenced_tags(previous) | referenced_tags(current)
    listed = subprocess.run(["gh", "release", "list", "-L", "500", "--json", "tagName"], check=True, capture_output=True, text=True)
    tags = [r["tagName"] for r in json.loads(listed.stdout)]
    old = sorted(t for t in tags if t.startswith(f"{cc}-") and t not in keep)
    print(f"Release temizliği ({cc}): {len(keep & set(tags))} tutuldu, {len(old)} silinecek" + (" (deneme)" if dry else ""))
    for tag in old:
        print(f"- {tag}")
        if not dry:
            subprocess.run(["gh", "release", "delete", tag, "--yes", "--cleanup-tag"], check=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
