#!/usr/bin/env bash
# Ülke yükseklik paketi (bir kerelik; aylık koşu yayındaki dosyayı yeni Release'e taşır, publish.sh):
# Copernicus DEM GLO-90 (AWS açık veri) -> <ülke>-elevation.bin.gz, ülkenin güncel Release'ine yüklenir, katalogdaki
# "elevation" girdisi yazılır. Kullanım: elevation.sh <ülke kodu> <çalışma klasörü>. Gerekli: docker, gh (GH_TOKEN).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
CC=${1:?ülke kodu}
cc=$(echo "$CC" | tr '[:upper:]' '[:lower:]')
W=$(mkdir -p "${2:?çalışma klasörü}" && cd "$2" && pwd)
CATALOG=$(python3 "$HERE/catalog-for.py" "$CC")

# Ülkenin il/bölge kutularına değen 1° döşemeler ve toplam kutu.
python3 "$HERE/tiles-for-country.py" "$CATALOG" "$CC" > "$W/tiles.txt"
read -r BBOX < <(python3 -c 'import json,sys; c=next(x for x in json.load(open(sys.argv[1]))["countries"] if x["id"]==sys.argv[2]); b=[p["bbox"] for p in c["parts"]]; print(min(x[0] for x in b), min(x[1] for x in b), max(x[2] for x in b), max(x[3] for x in b))' "$CATALOG" "$CC")
echo "$CC: $(wc -l < "$W/tiles.txt") döşeme, kutu $BBOX"
mkdir -p "$W/cache"
# shellcheck disable=SC2086
docker run --rm -v "$HERE":/src:ro -v "$W":/out ghcr.io/osgeo/gdal:ubuntu-small-3.9.2 \
  python3 /src/build-elevation.py "/out/$cc-elevation.bin" $BBOX /out/cache /out/tiles.txt
gzip -9 -f "$W/$cc-elevation.bin"

# Ülkenin güncel Release'i: katalogdaki harita parçalarının adresinden.
TAG=$(python3 -c 'import json,re,sys; c=next(x for x in json.load(open(sys.argv[1]))["countries"] if x["id"]==sys.argv[2]); print(re.search(r"/download/([^/]+)/", c["parts"][0]["url"]).group(1))' "$CATALOG" "$CC")
gh release upload "$TAG" --clobber "$W/$cc-elevation.bin.gz"

cd "$HERE/.."
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
for try in 1 2 3 4 5 6; do
  python3 "$HERE/elevation-catalog.py" "$CATALOG" "$CC" "$TAG" "$W/$cc-elevation.bin.gz"
  git add "$CATALOG"
  git commit -q -m "Katalog: $CC yükseklik verisi" || break
  git push -q && break
  [ "$try" = 6 ] && { echo "Katalog itilemedi" >&2; exit 1; }
  sleep $((try * 10))
  git fetch -q origin && git reset -q --hard "origin/$(git rev-parse --abbrev-ref HEAD)"
done
