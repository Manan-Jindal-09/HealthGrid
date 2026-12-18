# Hospital data sources (Part 10)

| Source | `source` value | What it provides | Trust level | Where shown |
|---|---|---|---|---|
| HealthGrid registration + verification | `healthgrid` | Profile, departments, specialists, hospital-reported resources with freshness and verification labels | Hospital-reported; identity checked by verification staff; resource figures verified only when staff verified them | Partner listings and profile pages |
| OpenStreetMap via the Overpass API | `openstreetmap` | Location, name, address, phone, website, emergency tag, listed specialities, operator type, last edit time | Community-mapped public data. **Not verified by HealthGrid** | Discovered listings and detail pages, labelled "Discovered from OpenStreetMap" |
| Synthetic demo data | `synthetic` | Invented facilities for local demos and tests (`is_simulated = true`; a database check enforces it) | None: not real | Only in development databases seeded by `database/seed_demo.py` (which refuses staging and production) |

No other source is used. HealthGrid does not scrape Google Maps or any undocumented
endpoint, and it does not claim real hospital integrations or live capacity.

## OpenStreetMap / Overpass

- Endpoint: `OVERPASS_API_URL` (default: the public `overpass-api.de` instance). See
  https://wiki.openstreetmap.org/wiki/Overpass_API. Respect its usage policy:
  - identify the client (`OVERPASS_USER_AGENT`)
  - keep the request rate low (`OVERPASS_MAX_REQUESTS_PER_MINUTE`, area cache, single
    flight)
  - for real traffic, self-host Overpass or import an OSM extract
- Query (built from validated numbers only):

  ```text
  [out:json][timeout:60];
  (
    nwr(around:<radius_m>,<tile_lat>,<tile_lon>)["amenity"="hospital"];
    nwr(around:<radius_m>,<tile_lat>,<tile_lon>)["healthcare"="hospital"];
  );
  out center tags meta;
  ```

  `nwr` covers nodes, ways and relations. `out center` gives ways and relations a point.
  `meta` adds the last edit time; editor names and ids are dropped while parsing.
- Only `amenity=hospital` / `healthcare=hospital` are kept. Clinics, pharmacies and doctors
  are not shown as hospitals. Elements tagged `disused`, `abandoned`, `demolished` or
  `construction` are dropped.
- External ids keep the element type: `osm:node:<id>`, `osm:way:<id>`,
  `osm:relation:<id>` (separate namespaces). A link to the public record
  (`https://www.openstreetmap.org/<type>/<id>`) is shown.
- Stored tags are whitelisted (`normalization.KEPT_TAGS`). Missing values stay `NULL` and
  are shown as "Not recorded".

### Licence and attribution

OpenStreetMap data is © OpenStreetMap contributors and available under the **Open Database
License (ODbL)**. HealthGrid shows the attribution:
- on every discovery response (`provider.attribution`)
- in the provider banner
- on discovered hospital pages
- in the map tile attribution

Stored discovered data is a derivative database. If it is ever published or shared outside
the application, the ODbL share-alike terms apply.

## Freshness

| Field | Meaning |
|---|---|
| `last_seen_at` | Last successful refresh that returned the record ("Last external data refresh") |
| `source_updated_at` | When the record was last edited in OpenStreetMap |
| `removed_from_source_at` | A refresh no longer returned it; it is hidden |
| `provider.refreshed_at` | Last successful refresh of the searched area |

Freshness of external data says nothing about whether a hospital has free beds. Only
partners report availability.

## Routing

Road distance and ETA come from the existing optional OSRM integration (`OSRM_BASE_URL`), for
a short list only, without live traffic, and are never invented. Without OSRM, only
straight-line distances are shown.
