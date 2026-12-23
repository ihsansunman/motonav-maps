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
cc=$(echo "$CC" | tr '[:upper:]' '[:lower:]')
BUILT="${DATE:0:4}-${DATE:4:2}-${DATE:6:2}"
TAG="$cc-$BUILT"
CATALOG=$(python3 "$HERE/catalog-for.py" "$CC") # hazırlanan ülke: regions-next.json (uygulamalar okumaz)
NAME=$(python3 -c 'import json,sys; print(next(c for c in json.load(open(sys.argv[1]))["countries"] if c["id"]==sys.argv[2])["name"]["tr"])' "$CATALOG" "$CC")
HAS_ELEV=$(python3 -c 'import json,sys; print("elevation" in next(c for c in json.load(open(sys.argv[1]))["countries"] if c["id"]==sys.argv[2]))' "$CATALOG" "$CC")
ELEV_NOTE=""
if [ "$HAS_ELEV" = True ]; then ELEV_NOTE=", yükseklik"; fi
NOTES="MotoNav çevrimdışı veri, $NAME, $BUILT: harita, rota (Valhalla 3.9.0; ana yollar ve bölge bölge), arama dizini$ELEV_NOTE.

Map data © OpenStreetMap contributors, ODbL 1.0 (https://opendatacommons.org/licenses/odbl/).
Elevation produced using Copernicus WorldDEM-90 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved."

# Boyut bekçisi: paketler yayındakine göre fazla büyüdüyse durur (GROWTH_LIMIT, varsayılan 0.20).
python3 "$HERE/size-guard.py" "$CATALOG" "$W" "$DATE" "${GROWTH_LIMIT:-0.20}" | tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}"

# Yükseklik aylık üretilmez: yayındaki dosya yeni Release'e taşınır (özeti katalogla doğrulanır). Yeni ülkede henüz yok.
if [ "$HAS_ELEV" = True ]; then
read -r ELEV_URL ELEV_SHA < <(python3 -c 'import json,sys; c=json.load(open(sys.argv[1])); e=next(x for x in c["countries"] if x["id"]==sys.argv[2])["elevation"]; print(e["url"], e["sha256"])' "$CATALOG" "$CC")
ELEV="$W/$cc-elevation.bin.gz"
[ -f "$ELEV" ] || curl -fsSL --retry 6 --retry-all-errors --retry-delay 30 -o "$ELEV" "$ELEV_URL"
echo "$ELEV_SHA  $ELEV" | sha256sum -c --quiet
fi

# Standart adlı yayın klasörü (update-catalog.py): <bölge>-<paket>[-tür].<uzantı>, küçük harf. "Latest" etiketi
# yalnızca TR'de (depoda tek "Latest" olur).
cp "$CATALOG" "$W/regions.previous.json"
python3 "$HERE/update-catalog.py" "$CATALOG" "$W" "$DATE" "$TAG" "$W/release"
LATEST=$([ "$CC" = TR ] && echo --latest || echo --latest=false)
gh release view "$TAG" >/dev/null 2>&1 || gh release create "$TAG" --title "$NAME $BUILT" --notes "$NOTES" "$LATEST"
gh release upload "$TAG" --clobber "$W"/release/*

# İnternetten harita kopyası (R2) katalogdan önce: yeni adres yazıldığında dosya yerinde olsun. Başarısızlık yayını
# durdurmaz; koşunun sonundaki online.yml eksik parçaları tamamlar.
python3 "$HERE/online.py" upload "$TAG" "$W/release" || echo "::warning::R2 kopyası eksik kaldı ($CC)"

# Katalog: ülkeler paralel yayınlar; itme reddedilirse en güncel katalog alınır, bu ülkenin girdisi yeniden yazılır.
cd "$HERE/.."
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
for try in 1 2 3 4 5 6; do
  git add "$CATALOG"
  git commit -q -m "Katalog: $NAME $BUILT" || break
  git push -q && break
  [ "$try" = 6 ] && { echo "Katalog itilemedi" >&2; exit 1; }
  sleep $((try * 10))
  git fetch -q origin && git reset -q --hard "origin/$(git rev-parse --abbrev-ref HEAD)"
  cp "$CATALOG" "$W/regions.previous.json"
  python3 "$HERE/update-catalog.py" "$CATALOG" "$W" "$DATE" "$TAG" "$W/release"
done

python3 "$HERE/prune-releases.py" "$cc" "$W/regions.previous.json" "$CATALOG" | tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}"
