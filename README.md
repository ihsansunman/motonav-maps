# MotoNav maps

Offline data for the MotoNav app, per country. The app reads [`regions.json`](regions.json) and downloads files from this
repository's Releases. With a country's map, the app also downloads that country's routing, search and elevation packs,
so maps, routing, place search and climb all work without internet.

Each monthly run publishes **one Release per country**, tagged `<country>-<YYYY-MM-DD>` (e.g. `tr-2026-12-04`), with
every pack in it:

File names follow one pattern, all lowercase: `<region>-<pack>[-<variant>].<ext>`.

| Pack | File | Content |
|---|---|---|
| Map, whole country | `tr-map.pmtiles` | Vector tiles (PMTiles, z0–15) |
| Map, per province | `tr-01-map.pmtiles` … `tr-81-map.pmtiles` | Cut at province borders |
| Routing, per province | `tr-01-routing.tar.gz` … `tr-81-routing.tar.gz` | Valhalla 3.9.0 local-road tiles |
| Routing, main roads | `tr-routing-base.tar.gz` | Motorways and main roads, whole country |
| Routing, whole country | `tr-routing.tar.gz` | All tiles in one pack (older app versions) |
| Search | `tr-search.sqlite.gz` | Place search index (SQLite FTS4): places, POIs (incl. fuel stations), streets, addresses |
| Elevation | `tr-elevation.bin.gz` | 90 m elevation grid (MNEL v1) for climb and elevation profile |

Other countries use the same pattern with their own codes (e.g. `de-by-map.pmtiles`, `de-routing-base.tar.gz`). They
have no whole-country map and no whole-country routing pack.

Only the current Release and the one before it are kept (an app with a month-old cached catalog can still download);
older ones are deleted after each publish ([`pipeline/prune-releases.py`](pipeline/prune-releases.py)).

## Monthly update

[`.github/workflows/monthly.yml`](.github/workflows/monthly.yml) runs on the 5th of every month for every country in
[`pipeline/countries.json`](pipeline/countries.json) (Turkey, Germany, Italy, Spain, France). Each country runs in its own
box, side by side, through [`.github/workflows/country.yml`](.github/workflows/country.yml), which runs
[`pipeline/monthly.sh`](pipeline/monthly.sh) and then [`pipeline/publish.sh`](pipeline/publish.sh):

1. Downloads the latest country extract from [Geofabrik](https://download.geofabrik.de/).
2. Builds the routing and search packs from it.
3. Cuts the map from the latest [Protomaps](https://protomaps.com) daily build.
4. Publishes the country Release, updates the country's entry in `regions.json` and deletes that country's older
   Releases. Countries publish in parallel; if the catalog push is rejected, the job takes the latest catalog and
   writes its entry again.

New countries stay `"available": false` in the catalog until an app version supports them (Germany, Italy, Spain and
France were opened on 2026-12-10, app 0.7.14). Only Turkey's Release is marked "Latest".

Inside a country, the stages run as separate jobs so that a large country fits GitHub's 6-hour job limit:

| Job | Stage (`STAGES`) | Needs |
|---|---|---|
| `osm` | downloads the OSM extract once (Geofabrik limits parallel downloads) | — |
| `map` | map packs | — |
| `routing` | routing packs | OSM extract from `osm`, `parts.json` (region boxes) from `map` |
| `search` | search pack | OSM extract from `osm` (runs alongside `routing`) |
| `publish` | size summary, then `publish.sh` | all three; their files come over as artifacts (kept 2 days) |

After the countries, [`.github/workflows/online.yml`](.github/workflows/online.yml) copies the region maps and a world
overview (z0–10) to the project's own Cloudflare R2 bucket ([`pipeline/online.py`](pipeline/online.py)) and writes the
address to `online` in `regions.json`. The app uses that copy to show regions that aren't downloaded; routing, search
and elevation still come only from downloaded packs. Without the R2 secrets the step does nothing.

The app compares each pack's `built` date and offers the update.

The elevation pack doesn't change and isn't rebuilt monthly; the same file is carried into each new Release. It is
built once per country by [`.github/workflows/elevation.yml`](.github/workflows/elevation.yml) ("Run workflow" with
country codes, e.g. `DE IT ES FR`): [`pipeline/elevation.sh`](pipeline/elevation.sh) fetches the Copernicus DEM GLO-90
tiles that touch the country's regions, uploads `<country>-elevation.bin.gz` to the country's current Release and writes
the `elevation` entry in `regions.json`. A manual run ("Run workflow") takes a comma-separated country list; without "publish" it only builds the
packs and reports their sizes.

The scripts are copied here from the MotoNav source repository (`infra/maps-repo/sync-pipeline.sh`).

## Data and licenses

- **Map, routing and search data:**
  - © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), available under the
    [Open Database License (ODbL) 1.0](https://opendatacommons.org/licenses/odbl/1-0/).
  - Applications that use these files must show "© OpenStreetMap contributors".
  - Map tiles are regional extracts of the Protomaps basemap build (`pmtiles extract`), with no other changes.
  - Province borders used only for cutting come from [geoBoundaries](https://www.geoboundaries.org) (TUR ADM1). The
    borders themselves aren't published here.
- **Elevation:**
  - produced using Copernicus WorldDEM-90 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided
    under COPERNICUS by the European Union and ESA; all rights reserved.
  - The European Union, ESA and the Copernicus programme don't endorse MotoNav or this use of the data.
