#!/usr/bin/env python3
"""Harita parçalarının Cloudflare R2'deki kopyası: uygulama indirilmemiş bölgeyi buradan gösterir (MotoNav docs/online-tiles-plan.md).

Yollar Release ile aynı: <etiket>/<dosya> (tr-2026-12-05/tr-34-map.pmtiles); dünya genel bakışı world-YYYYMMDD.pmtiles.
Dosyalar tarihli ve değişmez, önbellek temizliği gerekmez.

  online.py upload <etiket> <yayın klasörü>   yeni Release'in bölge haritaları (publish.sh, katalogdan önce)
  online.py sync <regions.json> [--world world-YYYYMMDD.pmtiles]
        katalogdaki eksik parçaları Release'ten kopyalar, genel bakışı yükler, adresi dışarıdan dener, katalogdaki
        "online" alanını yazar, Release'i silinmiş etiketleri ve eski genel bakışları R2'den siler.

Ortam: R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET, ONLINE_BASE (https://…); sync için gh (GH_TOKEN).
R2 anahtarı yoksa hiçbir şey yapmadan çıkar. Uygulamada kapatmak için katalogdan "online" alanını silmek yeter.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor

PART_URL = re.compile(r"/releases/download/([^/]+/[^/]+)$")
COUNTRY_KEY = re.compile(r"^([a-z]{2}-\d{4}-\d{2}-\d{2})/")
WORLD_KEY = re.compile(r"^world-\d{8}\.pmtiles$")
WORLD_MAX_ZOOM = 10
WORLDS_KEPT = 2
BUCKET = os.environ.get("R2_BUCKET") or "motonav-tiles"


def aws(*args, capture=False):
    env = {
        **os.environ,
        "AWS_ACCESS_KEY_ID": os.environ["R2_ACCESS_KEY_ID"],
        "AWS_SECRET_ACCESS_KEY": os.environ["R2_SECRET_ACCESS_KEY"],
        "AWS_DEFAULT_REGION": "auto",
        # R2, AWS CLI'nin yeni varsayılan sağlama toplamlarının hepsini desteklemiyor.
        "AWS_REQUEST_CHECKSUM_CALCULATION": "when_required",
        "AWS_RESPONSE_CHECKSUM_VALIDATION": "when_required",
    }
    endpoint = f"https://{os.environ['R2_ACCOUNT_ID']}.r2.cloudflarestorage.com"
    return subprocess.run(["aws", "--endpoint-url", endpoint, *args], check=True, env=env, text=True, capture_output=capture).stdout


def put(path, key):
    aws("s3", "cp", path, f"s3://{BUCKET}/{key}", "--only-show-errors",
        "--content-type", "application/octet-stream", "--cache-control", "public, max-age=31536000, immutable")
    print(f"+ {key} ({os.path.getsize(path) / 1e6:.0f} MB)", flush=True)


def listing():
    """R2'deki dosyalar: anahtar -> bayt."""
    out = aws("s3api", "list-objects-v2", "--bucket", BUCKET, "--query", "Contents[].[Key,Size]", "--output", "json", capture=True)
    return {k: n for k, n in (json.loads(out or "null") or [])}


def upload(tag, release_dir):
    for name in sorted(os.listdir(release_dir)):
        if re.match(r"^[a-z]{2}-[a-z0-9-]+-map\.pmtiles$", name):  # ülkenin tamamı (tr-map.pmtiles) gerekmez
            put(os.path.join(release_dir, name), f"{tag}/{name}")


def copy_part(part):
    key = PART_URL.search(part["url"]).group(1)
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "part")
        subprocess.run(["curl", "-fsSL", "--retry", "6", "--retry-all-errors", "--retry-delay", "20", "-o", path, part["url"]], check=True)
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        if h.hexdigest() != part["sha256"]:
            raise SystemExit(f"özet tutmuyor: {key}")
        put(path, key)


def check_public(base, key):
    """Uygulamanın yaptığı istek: aralık isteğine 206 ve PMTiles başlığı gelmeli."""
    req = urllib.request.Request(f"{base}/{key}", headers={"Range": "bytes=0-126", "User-Agent": "motonav-maps"})
    with urllib.request.urlopen(req, timeout=30) as r:
        if r.status != 206 or r.read(7) != b"PMTiles":
            raise SystemExit(f"{base}/{key}: beklenmeyen yanıt (HTTP {r.status})")


def push_catalog(catalog, online):
    """Yalnızca "online" alanını yazar; ülke girdileri aynı anda değişmiş olabilir, itme reddedilirse güncelden yeniden."""
    git = lambda *a: subprocess.run(["git", "-C", os.path.dirname(os.path.abspath(catalog)), *a], check=True, capture_output=True, text=True).stdout.strip()  # noqa: E731
    git("config", "user.name", "github-actions[bot]")
    git("config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    for attempt in range(6):
        git("fetch", "-q", "origin")
        git("reset", "-q", "--hard", f"origin/{branch}")
        data = json.load(open(catalog))
        if data.get("online") == online:
            return
        data["online"] = online
        with open(catalog, "w") as f:
            f.write(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
        git("commit", "-q", "-m", "Katalog: internetten harita adresi", "--", os.path.basename(catalog))
        try:
            git("push", "-q", "origin", branch)
            return
        except subprocess.CalledProcessError:
            if attempt == 5:
                raise


def stale(keys, tags, world):
    """Silinecek anahtarlar: Release'i kalmamış etiketler ve son iki dışındaki genel bakışlar. Tanınmayan ada dokunulmaz."""
    worlds = sorted((k for k in keys if WORLD_KEY.match(k) and k != world), reverse=True)
    old = worlds[WORLDS_KEPT - 1:]
    return sorted([k for k in keys if (m := COUNTRY_KEY.match(k)) and m.group(1) not in tags] + old)


def sync(catalog, *flags):
    base = os.environ.get("ONLINE_BASE", "").rstrip("/")
    have = listing()
    countries = [c for c in json.load(open(catalog))["countries"] if c.get("available")]
    parts = [p for c in countries for p in c["parts"] if "url" in p]
    missing = [p for p in parts if have.get(PART_URL.search(p["url"]).group(1)) != p["bytes"]]
    print(f"{len(parts)} parça, {len(missing)} eksik ({sum(p['bytes'] for p in missing) / 1e9:.1f} GB)", flush=True)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(copy_part, missing))
    if "--world" in flags:
        path = flags[flags.index("--world") + 1]
        put(path, os.path.basename(path))
    have = listing()
    world = max((k for k in have if WORLD_KEY.match(k)), default=None)
    if not base.startswith("https://") or not world:
        print("::notice::ONLINE_BASE ya da genel bakış dosyası yok: katalog değişmedi, uygulamada kapalı")
        return
    check_public(base, world)
    check_public(base, PART_URL.search(parts[0]["url"]).group(1))
    push_catalog(catalog, {"base": base, "overview": world, "overview_max_zoom": WORLD_MAX_ZOOM})
    listed = subprocess.run(["gh", "release", "list", "-L", "500", "--json", "tagName"], check=True, capture_output=True, text=True).stdout
    tags = {r["tagName"] for r in json.loads(listed)}
    if not tags:
        raise SystemExit("Release listesi boş: silme atlandı")
    for key in stale(have, tags, world):
        aws("s3", "rm", f"s3://{BUCKET}/{key}", "--only-show-errors")
        print(f"- {key}")


if __name__ == "__main__":
    if not os.environ.get("R2_ACCESS_KEY_ID"):
        print("::notice::R2 anahtarı yok, internet kopyası atlandı")
    else:
        {"upload": upload, "sync": sync}[sys.argv[1]](*sys.argv[2:])
