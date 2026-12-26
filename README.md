# Kuusalu Land Use — ArcGIS XML to Interactive Map

Tools for turning an ArcGIS Workspace XML export of Estonian municipal GIS
data (Kuusalu) into web-ready maps: an interactive multi-layer map, a
land-use (*maakasutus*) choropleth with a static image, GeoJSON, and a
Leaflet page.

![Land-use map of Kuusalu](docs/land-use-map.jpg)

Built by **Amirhossein** — IoT / smart-city developer working with municipal
and sensor data.

## What it does

Municipal GIS exports often arrive as large ArcGIS Workspace XML files with
coordinates in Estonia's national grid. This project parses that XML,
converts coordinates to WGS84, simplifies geometry for the web, and produces
maps a browser can open — no GIS desktop software needed to view the result.

Two scripts, two views of the same data:

| Script | Input | Output |
|---|---|---|
| `build_esri_map.py` | ArcGIS Workspace XML (all layers) + HTML template | One self-contained interactive HTML map with every layer (cadastral parcels, state/municipal land, building rights, detailed plans, green-space maintenance, recycling container sites, …) |
| `maakasutus_visualizer.py` | ArcGIS XML with land-use parcels | Static PNG choropleth, GeoJSON, and a Leaflet HTML map coloured by land-use category |

## Pipeline

```mermaid
flowchart LR
    A[ArcGIS Workspace XML export<br/>EPSG:3301 L-EST97] --> B{Parser}
    B -->|build_esri_map.py<br/>streaming SAX| C[Simplify geometry<br/>Douglas-Peucker, 18 m]
    C --> D[Convert EPSG:3301 to WGS84<br/>built-in inverse projection]
    D --> E[Interactive HTML<br/>embedded layer data]
    B -->|maakasutus_visualizer.py| F[Parse parcels +<br/>land-use category]
    F --> G[Convert with pyproj<br/>EPSG:3301 to EPSG:4326]
    G --> H[Static PNG]
    G --> I[GeoJSON]
    G --> J[Leaflet HTML map]
```

## Coordinate conversion

Source data uses **EPSG:3301 (L-EST97)**, Estonia's national grid based on a
Lambert conformal conic projection. Web maps need **WGS84 (EPSG:4326)**.

- `build_esri_map.py` implements the inverse projection directly (standard
  parallels 58° and 59°20′, central meridian 24°E, false easting 500 000 m,
  false northing 6 375 000 m) — standard library only, no dependencies.
- `maakasutus_visualizer.py` uses `pyproj` when available, with a rough
  linear fallback for visualization only.

## Land-use categories

Estonian cadastral land-use codes (`maakasutus`) recognised by the
visualizer. Labels in the code are in Persian; English equivalents:

| Code | English | Persian label in code |
|---|---|---|
| `MAATULUNDUSMAA` | Agriculture / forest land | کشاورزی / جنگل |
| `ELAMUMAA` | Residential land | مسکونی |
| `TRANSPORDIMAA` | Transport land | حمل‌ونقل |
| `TOOTMISMAA` | Industrial land | صنعتی |
| `ARIMAA` | Commercial land | تجاری |
| `ULDKASUTATAV_MAA` | Public-use land | عمومی |
| `UHISKONDLIKE_EHITISTE_MAA` | Public buildings land | خدمات اجتماعی |
| `VEEKOGUDE_MAA` | Water bodies land | آبی |
| `KAITSEALUNE_MAA` | Protected land | محافظت‌شده |
| `RIIGIKAITSEMAA` | National defence land | نظامی |
| `JAATMEHOIDLA_MAA` | Waste disposal land | محل زباله |
| `SIHTOTSTARBETA_MAA` | Land without designated purpose | بدون هدف |
| `MAETOOSTUSMAA` | Mining land | معدن |
| `TURBATOOSTUSMAA` | Peat production land | تورب |

## Usage

Requires Python 3.10+.

```bash
pip install -r requirements.txt   # only needed for maakasutus_visualizer.py
```

### Interactive multi-layer map

```bash
python3 build_esri_map.py SOURCE_XML TEMPLATE_HTML OUTPUT_HTML
# example with the synthetic sample:
python3 build_esri_map.py examples/sample.xml template.html map.html
```

The template must contain the `/*__MAP_DATA__*/` placeholder, which is
replaced with the layer data as JSON. Geometry is simplified (18 m
tolerance) before conversion so the HTML stays compact.

### Land-use visualizer

```bash
python3 maakasutus_visualizer.py xml_maakasutus.xml \
    --static land_use_map_static.png \
    --html land_use_map.html \
    --geojson land_use_map.geojson
```

All arguments are optional; the defaults above are used when omitted.
The static map draws at most 4 000 parcels for readability.

## Data note

**Raw municipal/cadastral data is not included in this repository.** The
original XML export and generated outputs (tens of MB, parcel-level
cadastral data) are intentionally excluded. Bring your own ArcGIS Workspace
XML export and point the scripts at it. `examples/sample.xml` is a small
synthetic file (one square polygon) that only demonstrates the expected
structure.

## Limitations & roadmap

- Field positions in `maakasutus_visualizer.py` are index-based
  (`values[10]` = land use, etc.) and tied to one export schema; parsing by
  field name would be more robust.
- The static-map legend can pick up non-category values from some exports;
  filtering legend entries to known categories is a planned fix.
- Geometry simplification tolerance is fixed at 18 m.
- Planned: proper GeoJSON output from `build_esri_map.py`, layer toggling in
  the generated map, and tests with synthetic fixtures.

## Author

**Amirhossein** — IoT developer, smart city & smart agriculture.
