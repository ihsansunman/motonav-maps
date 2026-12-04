#!/usr/bin/env bash
# monthly.sh çıktısını yayınlar: ülke başına tek Release (<cc>-YYYY-MM-DD: harita, il il harita, rota, arama, yükseklik),
# regions.json'u günceller, sonra eski Release'leri siler (yalnızca yeni ve bir önceki katalogun gösterdikleri kalır;
# önbellekteki eski katalogla açılan uygulama bir ay daha indirebilsin). Aynı gün yeniden çalışırsa aynı Release'e
# üzerine yazarak yükler. Gerekli: gh (GH_TOKEN), git.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
W=$(cd "$1" && pwd)
DATE=$(cat "$W/date")
CC=$(cat "$W/country" 2>/dev/null || echo TR)
# Yeni ülkelerin yayını (katalog girdisi) henüz yok: docs/europe-plan.md 2. adım ölçümünden sonra.
[ "$CC" = "TR" ] || { echo "Yayın şimdilik yalnızca TR ($CC üretildi, yayınlanmadı)" >&2; exit 1; }
cc=$(echo "$CC" | tr '[:upper:]' '[:lower:]')
BUILT="${DATE:0:4}-${DATE:4:2}-${DATE:6:2}"
TAG="$cc-$BUILT"
CATALOG="$HERE/../regions.json"
NOTES="MotoNav çevrimdışı veri, Türkiye, $BUILT: harita (tamamı ve il il), rota (Valhalla 3.9.0; tamamı, ana yollar, il il), arama dizini, yükseklik.

Map data © OpenStreetMap contributors, ODbL 1.0 (https://opendatacommons.org/licenses/odbl/).
Elevation produced using Copernicus WorldDEM-90 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved."

# Boyut bekçisi: paketler yayındakine göre fazla büyüdüyse durur (GROWTH_LIMIT, varsayılan 0.20).
python3 "$HERE/size-guard.py" "$CATALOG" "$W" "$DATE" "${GROWTH_LIMIT:-0.20}" | tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}"

# Yükseklik aylık üretilmez: yayındaki dosya yeni Release'e taşınır (özeti katalogla doğrulanır).
read -r ELEV_URL ELEV_SHA < <(python3 -c 'import json,sys; c=json.load(open(sys.argv[1])); e=next(x for x in c["countries"] if x["id"]==sys.argv[2])["elevation"]; print(e["url"], e["sha256"])' "$CATALOG" "$CC")
ELEV="$W/$cc-elevation.bin.gz"
[ -f "$ELEV" ] || curl -fsSL --retry 6 --retry-all-errors --retry-delay 30 -o "$ELEV" "$ELEV_URL"
echo "$ELEV_SHA  $ELEV" | sha256sum -c --quiet

# Standart adlı yayın klasörü ve katalog (update-catalog.py): <bölge>-<paket>[-tür].<uzantı>, küçük harf.
cp "$CATALOG" "$W/regions.previous.json"
python3 "$HERE/update-catalog.py" "$CATALOG" "$W" "$DATE" "$TAG" "$W/release"
gh release view "$TAG" >/dev/null 2>&1 || gh release create "$TAG" --title "Türkiye $BUILT" --notes "$NOTES" --latest
gh release upload "$TAG" --clobber "$W"/release/*

cd "$HERE/.."
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git add regions.json
git commit -m "Katalog: aylık veri $BUILT" && git push

python3 "$HERE/prune-releases.py" "$cc" "$W/regions.previous.json" "$CATALOG" | tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}"
