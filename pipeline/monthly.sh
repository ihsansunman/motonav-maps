#!/usr/bin/env bash
# Aylık veri hattı (MotoNav docs/offline-all-plan.md, docs/europe-plan.md): bir ülkenin haritası (bölge bölge PMTiles;
# Türkiye'de ayrıca tamamı), rota (Valhalla; ana yollar + bölge bölge, Türkiye'de ayrıca eski tek parça) ve arama
# (SQLite FTS4) paketlerini üretir. Yayın: publish.sh. Yükseklik paketi (Copernicus) değişmediği için yok.
# Kullanım: COUNTRY=<kod> pipeline/monthly.sh <çalışma klasörü>   (varsayılan TR; ülkeler: pipeline/countries.json)
# STAGES: çalışacak aşamalar (varsayılan hepsi: "map routing search summary"; "osm" yalnızca PBF indirir, "world" yalnızca dünya genel bakışı). Workflow aşamaları ayrı işlerde,
# paralel çalıştırır; routing, map'in provinces/parts.json dosyasını ister. Tüm işlerde aynı DATE verilmeli.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
W=$(mkdir -p "$1" && cd "$1" && pwd)
DATE=${DATE:-$(date -u +%Y%m%d)}
BUILT="${DATE:0:4}-${DATE:4:2}-${DATE:6:2}"
CC=${COUNTRY:-TR}
cc=$(echo "$CC" | tr '[:upper:]' '[:lower:]')
cfg() { python3 -c "import json,sys; c=json.load(open('$HERE/countries.json'))['$CC']; print(c.get('$1', ''))"; }
GEOFABRIK=$(cfg geofabrik)
[ -n "$GEOFABRIK" ] || { echo "countries.json'da $CC yok" >&2; exit 1; }
MIRROR=$(cfg mirror) # yalnızca yedekteki dosya adı farklıysa
WHOLE=$(cfg whole)
LEGACY_ROUTING=$(cfg legacy_routing)
BBOX=$(cfg bbox)
STAGES=" ${STAGES:-map routing search summary} "
has() { [[ "$STAGES" == *" $1 "* ]]; }
echo "$DATE" > "$W/date"
echo "$CC" > "$W/country"
PMTILES_VERSION=1.31.2 # github.com/protomaps/go-pmtiles/releases
VALHALLA_IMAGE=ghcr.io/valhalla/valhalla:3.9.0 # telefondaki valhalla-mobile ile aynı ana sürüm
PBF="$W/$cc.osm.pbf"

step() { echo "::group::$1 ($(date -u +%H:%M))"; }
end() { echo "::endgroup::"; df -h "$W" | tail -1; }

pbf() {
  [ -f "$PBF" ] && return
  step "OSM ($CC)"
  # Geofabrik bazı GitHub makinelerinin IP'sini engelliyor (bağlantı anında reddedilir): ~5 dk denenir, olmazsa aynı
  # yoldaki OpenStreetMap France kopyası (download.openstreetmap.fr/extracts, günlük). Workflow'da yalnızca osm işi indirir.
  # RO, HR, SI yedekte yok: osm işi düşerse "Re-run failed jobs" başka makinede yeniden dener.
  if ! curl -fsSL --retry 5 --retry-all-errors --retry-delay 60 -o "$PBF" "$GEOFABRIK"; then
    echo "::warning::Geofabrik'e ulaşılamadı, OpenStreetMap France kopyası kullanılıyor ($CC)"
    curl -fsSL --retry 10 --retry-all-errors --retry-delay 60 -o "$PBF" "${MIRROR:-${GEOFABRIK/download.geofabrik.de/download.openstreetmap.fr/extracts}}"
  fi
  ls -l "$PBF"
  end
}

if has osm; then pbf; fi

# Protomaps'in en yeni günlük derlemesi (src) ve pmtiles aracı.
protomaps() {
curl -fsSL --retry 6 --retry-all-errors --retry-delay 30 "https://github.com/protomaps/go-pmtiles/releases/download/v$PMTILES_VERSION/go-pmtiles_${PMTILES_VERSION}_Linux_x86_64.tar.gz" | tar -xz -C "$W" pmtiles
src=""
for d in "$DATE" $(date -u -d "${BUILT} -1 day" +%Y%m%d) $(date -u -d "${BUILT} -2 day" +%Y%m%d); do
  if curl -fsI --retry 3 --retry-all-errors --retry-delay 20 "https://build.protomaps.com/$d.pmtiles" >/dev/null; then src="https://build.protomaps.com/$d.pmtiles"; break; fi
done
[ -n "$src" ] || { echo "Protomaps derlemesi bulunamadı" >&2; exit 1; }
echo "Kaynak: $src"
}

# Dünya genel bakışı (z0-10): internetten haritada desteklenmeyen ülkeler ve uzak yakınlaştırma (online.py).
if has world; then
  step "Dünya genel bakışı"
  protomaps
  "$W/pmtiles" extract "$src" "$W/world-$DATE.pmtiles" --maxzoom=10
  ls -l "$W/world-$DATE.pmtiles"
  end
fi

if has map; then
step "Harita: Protomaps derlemesinden $CC bölgeleri"
protomaps
if [ "$WHOLE" = "True" ]; then
  # Türkiye: ülkenin tamamı da yayınlanır (eski sürümler); iller bu arşivden kesilir.
  "$W/pmtiles" extract "$src" "$W/$cc-$DATE.pmtiles" --bbox="$BBOX" --maxzoom=15
  python3 "$HERE/extract-provinces.py" "$W/pmtiles" "$W/$cc-$DATE.pmtiles" "$W/provinces" "$CC"
else
  # Diğer ülkeler yalnızca bölge bölge: her bölge doğrudan uzak derlemeden kesilir (ülke tamamı büyük ülkede GB'larca).
  python3 "$HERE/extract-provinces.py" "$W/pmtiles" "$src" "$W/provinces" "$CC"
fi
end
fi

if has routing; then
pbf
step "Rota: Valhalla döşemeleri"
mkdir -p "$W/valhalla"
docker run --rm -e PBF_NAME="$(basename "$PBF")" -v "$W":/w -w /w/valhalla "$VALHALLA_IMAGE" sh -ec '
  valhalla_build_config --mjolnir-tile-dir /w/valhalla/tiles --mjolnir-tile-extract /w/valhalla/valhalla_tiles.tar \
    --mjolnir-admin /w/valhalla/tiles/admins.sqlite --mjolnir-concurrency "$(nproc)" > valhalla.json
  mkdir -p tiles
  valhalla_build_admins -c valhalla.json "/w/$PBF_NAME"
  valhalla_build_tiles -c valhalla.json "/w/$PBF_NAME"
  valhalla_build_extract -c valhalla.json
'
sudo chown -R "$(id -u)" "$W/valhalla" 2>/dev/null || true
rm -rf "$W/valhalla/tiles"
# Eski düzen (0.6.x uygulamalar, yalnızca TR): ülkenin tamamı tek paket.
if [ "$LEGACY_ROUTING" = "True" ]; then gzip -9 -c "$W/valhalla/valhalla_tiles.tar" > "$W/$cc-routing.tar.gz"; fi
# Yeni düzen: ana yollar + bölge paketleri (docs/routing-split.md); bölge kutuları harita parçalarından.
python3 "$HERE/split-routing.py" "$W/valhalla/valhalla_tiles.tar" "$W/provinces/parts.json" "$W/routing-split" "$CC" \
  "$HERE/../regions.json" "$HERE/../regions-next.json"
rm -f "$W/valhalla/valhalla_tiles.tar"
end
fi

if has search; then
pbf
step "Arama dizini"
docker build -q -t motonav-geocode "$HERE/geocode" >/dev/null
docker run --rm -v "$HERE/geocode":/src:ro -v "$W":/w motonav-geocode \
  python /src/build-geocoder.py "/w/$(basename "$PBF")" "/w/$cc-search.sqlite" "$CC" "$BUILT"
gzip -9 -c "$W/$cc-search.sqlite" > "$W/$cc-search.sqlite.gz"
rm -f "$W/$cc-search.sqlite"
end
fi

has osm || rm -f "$PBF"
has summary || exit 0
{
  echo "### MotoNav veri hattı $CC $BUILT"
  echo "| Dosya | Boyut |"; echo "|---|---|"
  for f in "$W/$cc-$DATE.pmtiles" "$W/$cc-routing.tar.gz" "$W/$cc-search.sqlite.gz"; do
    if [ -f "$f" ]; then echo "| $(basename "$f") | $(du -h "$f" | cut -f1) |"; fi
  done
  echo "| bölge rota paketleri ($(ls "$W"/routing-split/*-routing.tar.gz | wc -l)) + ana yollar | $(du -ch "$W"/routing-split/*.tar.gz | tail -1 | cut -f1) |"
  echo "| bölge haritaları ($(ls "$W"/provinces/*.pmtiles | wc -l)) | $(du -ch "$W"/provinces/*.pmtiles | tail -1 | cut -f1) |"
  echo ""; echo "| Bölge | Harita | Rota |"; echo "|---|---|---|"
  for m in "$W"/provinces/*.pmtiles; do
    id=$(basename "$m" .pmtiles); r="$W/routing-split/$id-routing.tar.gz"
    echo "| $id | $(du -h "$m" | cut -f1) | $([ -f "$r" ] && du -h "$r" | cut -f1) |"
  done
} | tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}"
