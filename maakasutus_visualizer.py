#!/usr/bin/env python3
"""Visualize Estonian land-use (maakasutus) parcels from ArcGIS XML."""

import argparse
import re
import math
import json
from pathlib import Path
from collections import Counter

XML_FILE = "xml_maakasutus.xml"
OUTPUT_STATIC = "land_use_map_static.png"
OUTPUT_HTML = "land_use_map.html"
OUTPUT_GEOJSON = "land_use_map.geojson"

COLORS = {
    "MAATULUNDUSMAA": "#4a7c59",
    "ELAMUMAA": "#e8a838",
    "TRANSPORDIMAA": "#888888",
    "TOOTMISMAA": "#c0392b",
    "ARIMAA": "#9b59b6",
    "ULDKASUTATAV_MAA": "#3498db",
    "UHISKONDLIKE_EHITISTE_MAA": "#1abc9c",
    "VEEKOGUDE_MAA": "#2980b9",
    "KAITSEALUNE_MAA": "#27ae60",
    "RIIGIKAITSEMAA": "#e74c3c",
    "JAATMEHOIDLA_MAA": "#7f8c8d",
    "SIHTOTSTARBETA_MAA": "#bdc3c7",
    "MAETOOSTUSMAA": "#d35400",
    "TURBATOOSTUSMAA": "#6d4c41",
}

LABELS = {
    "MAATULUNDUSMAA": "کشاورزی / جنگل",
    "ELAMUMAA": "مسکونی",
    "TRANSPORDIMAA": "حمل‌ونقل",
    "TOOTMISMAA": "صنعتی",
    "ARIMAA": "تجاری",
    "ULDKASUTATAV_MAA": "عمومی",
    "UHISKONDLIKE_EHITISTE_MAA": "خدمات اجتماعی",
    "VEEKOGUDE_MAA": "آبی",
    "KAITSEALUNE_MAA": "محافظت‌شده",
    "RIIGIKAITSEMAA": "نظامی",
    "JAATMEHOIDLA_MAA": "محل زباله",
    "SIHTOTSTARBETA_MAA": "بدون هدف",
    "MAETOOSTUSMAA": "معدن",
    "TURBATOOSTUSMAA": "تورب",
}


def lest97_to_wgs84_precise(x, y):
    try:
        from pyproj import Transformer

        transformer = Transformer.from_crs("EPSG:3301", "EPSG:4326", always_xy=True)
        lon, lat = transformer.transform(x, y)
        return lat, lon
    except Exception:
        # Fallback: use a simple approximate transformation for visualization
        # based on Estonia's national grid geometry.
        lat = 59.0 + (y - 6_590_000) / 100_000.0
        lon = 25.0 + (x - 570_000) / 100_000.0
        return lat, lon


def parse_xml(filepath: str):
    print(f"Reading {filepath}")
    path = Path(filepath)
    content = path.read_text(encoding="utf-8", errors="replace")

    record_pattern = re.compile(r"<Record\s+[^>]*>(.*?)</Record>", re.S)
    records = record_pattern.findall(content)
    print(f"Found {len(records)} records")

    parcels = []
    for raw in records:
        value_matches = re.findall(r"<Value([^>]*)>(.*?)</Value>", raw, re.S)
        if len(value_matches) < 10:
            continue

        values = []
        geom = None
        for attrs, inner in value_matches:
            if re.search(r"xsi:type\s*=\s*['\"]esri:(PolygonN|PolylineN|PointN)['\"]", attrs):
                geom = inner
                continue
            text = re.sub(r"<[^>]+>", " ", inner).strip()
            # Preserve empty fields so field positions remain stable.
            values.append(text)

        if len(values) < 10 or geom is None:
            continue

        points = re.findall(r"<Point[^>]*><X>([-.0-9]+)</X><Y>([-.0-9]+)</Y></Point>", geom)
        if len(points) < 3:
            points = re.findall(r"<X>([-.0-9]+)</X><Y>([-.0-9]+)</Y>", geom)
        if len(points) < 3:
            continue

        coords_lest = [(float(x), float(y)) for x, y in points]
        converted = [lest97_to_wgs84_precise(x, y) for x, y in coords_lest]

        if len(converted) < 3:
            continue

        land_use = values[10] if len(values) > 10 else ""
        parcels.append({
            "id": values[0] if len(values) > 0 else "",
            "cadastre_id": values[2] if len(values) > 2 else "",
            "land_use": land_use,
            "ownership": values[24] if len(values) > 24 else "",
            "coords_lest": coords_lest,
            "coords_wgs84": converted,
        })

    print(f"Parsed {len(parcels)} valid parcels")
    return parcels


def draw_static_map(parcels, output_path, max_parcels=4000):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Polygon
    from matplotlib.collections import PatchCollection
    import matplotlib.patches as mpatches

    fig, ax = plt.subplots(figsize=(14, 10))
    ax.set_facecolor("#dfefff")
    fig.patch.set_facecolor("#0f1b2d")

    patches = []
    colors = []
    legend_seen = {}
    all_lats = []
    all_lons = []

    for parcel in parcels[:max_parcels]:
        coords = [(lon, lat) for lat, lon in parcel["coords_wgs84"]]
        if len(coords) < 3:
            continue
        patch = Polygon(coords, closed=True)
        patches.append(patch)
        color = COLORS.get(parcel["land_use"], "#cccccc")
        colors.append(color)
        legend_seen[parcel["land_use"]] = color
        all_lats.extend(lat for lat, _ in parcel["coords_wgs84"])
        all_lons.extend(lon for _, lon in parcel["coords_wgs84"])

    if not patches:
        raise RuntimeError("No parcels to plot")

    collection = PatchCollection(
        patches,
        facecolors=colors,
        edgecolor="white",
        linewidths=0.1,
        alpha=0.8,
    )
    ax.add_collection(collection)

    margin = 0.01
    ax.set_xlim(min(all_lons) - margin, max(all_lons) + margin)
    ax.set_ylim(min(all_lats) - margin, max(all_lats) + margin)
    ax.set_aspect("equal", adjustable="box")
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_title("Land use map")

    legend_handles = [mpatches.Patch(facecolor=color, edgecolor="white", label=LABELS.get(k, k)) for k, color in legend_seen.items()]
    ax.legend(handles=legend_handles, loc="lower right", fontsize=8, facecolor="#f8fafc", edgecolor="#4a5568", labelcolor="#0f1b2d")

    plt.savefig(output_path, dpi=150, bbox_inches="tight", facecolor="#0f1b2d")
    plt.close()
    print(f"Saved static map to {output_path}")


def build_geojson(parcels, output_path):
    features = []
    for parcel in parcels:
        ring = [[lon, lat] for lat, lon in parcel["coords_wgs84"]]
        if len(ring) < 3:
            continue
        # RFC 7946: a linear ring must be closed (first == last position)
        # with at least four positions. ArcGIS rings are not always
        # explicitly closed, so close them here instead of emitting
        # invalid GeoJSON that strict readers reject.
        if ring[0] != ring[-1]:
            ring.append(list(ring[0]))
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "id": parcel["id"],
                    "cadastre_id": parcel["cadastre_id"],
                    "land_use": parcel["land_use"],
                },
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [ring],
                },
            }
        )

    geojson = {"type": "FeatureCollection", "features": features}
    Path(output_path).write_text(json.dumps(geojson, ensure_ascii=False), encoding="utf-8")
    print(f"Saved GeoJSON to {output_path}")
    return geojson


def _json_for_script(value) -> str:
    """Serialize JSON for embedding inside a <script> block.

    Parcel properties come from the input XML, so a value containing
    "</script>" must not be able to terminate the block and inject
    markup into the generated page.
    """
    return (
        json.dumps(value, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )


def build_html(payload, output_path):
    coords = [
        coord
        for feature in payload.get("features", [])
        for coord in feature["geometry"]["coordinates"][0]
    ]
    if not coords:
        raise ValueError("No parcel geometry to map")
    min_lon = min(coord[0] for coord in coords)
    min_lat = min(coord[1] for coord in coords)
    max_lon = max(coord[0] for coord in coords)
    max_lat = max(coord[1] for coord in coords)
    payload_json = _json_for_script(payload)
    colors_json = _json_for_script(COLORS)
    labels_json = _json_for_script(LABELS)
    html = f"""
<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <title>Land use map</title>
    <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
    <style>
      html, body {{ height: 100%; margin: 0; }}
      #map {{ height: 100%; }}
      .legend {{ position: absolute; bottom: 20px; right: 20px; background: rgba(255,255,255,0.9); padding: 10px; border-radius: 6px; box-shadow: 0 0 12px rgba(0,0,0,0.15); font-family: Arial, sans-serif; font-size: 13px; line-height: 1.4; }}
      .legend .title {{ font-weight: bold; margin-bottom: 6px; }}
      .legend-row {{ display: flex; align-items: center; margin-bottom: 4px; }}
      .legend-swatch {{ width: 16px; height: 16px; margin-right: 8px; border: 1px solid #333; }}
    </style>
  </head>
  <body>
    <div id="map"></div>
    <div class="legend" id="legend"></div>
    <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
    <script>
      const data = {payload_json};
      const colors = {colors_json};
      const labels = {labels_json};
      const map = L.map('map').fitBounds([[{min_lat}, {min_lon}], [{max_lat}, {max_lon}]]);
      L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
        attribution: '&copy; OpenStreetMap contributors',
        maxZoom: 19,
      }}).addTo(map);

      function style(feature) {{
        return {{
          weight: 0.5,
          color: '#222222',
          fillColor: colors[feature.properties.land_use] || '#cccccc',
          fillOpacity: 0.7,
        }};
      }}

      function escapeHtml(value) {{
        return String(value ?? '').replace(/[&<>"']/g, ch => ({{
          '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
        }}[ch]));
      }}

      function onEachFeature(feature, layer) {{
        if (feature.properties) {{
          const props = feature.properties;
          let html = `<strong>${{escapeHtml(props.cadastre_id)}}</strong><br/>${{escapeHtml(labels[props.land_use] || props.land_use)}}`;
          if (props.id) html += `<br/>ID: ${{escapeHtml(props.id)}}`;
          layer.bindPopup(html);
        }}
      }}

      L.geoJSON(data, {{ style: style, onEachFeature: onEachFeature }}).addTo(map);

      const legend = document.getElementById('legend');
      legend.innerHTML = '<div class="title">Land use legend</div>' + Object.keys(colors).map(key => `
        <div class="legend-row"><div class="legend-swatch" style="background:${{escapeHtml(colors[key])}}"></div>${{escapeHtml(labels[key] || key)}}</div>
      `).join('');
    </script>
  </body>
</html>
    """
    Path(output_path).write_text(html, encoding="utf-8")
    print(f"Saved interactive HTML to {output_path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("xml_file", nargs="?", default=XML_FILE, help="ArcGIS XML export to parse")
    parser.add_argument("--static", default=OUTPUT_STATIC, help="Output static PNG path")
    parser.add_argument("--html", default=OUTPUT_HTML, help="Output interactive HTML path")
    parser.add_argument("--geojson", default=OUTPUT_GEOJSON, help="Output GeoJSON path")
    args = parser.parse_args()

    parcels = parse_xml(args.xml_file)
    if not parcels:
        raise SystemExit("No parcels parsed")

    draw_static_map(parcels, args.static)
    payload = build_geojson(parcels, args.geojson)
    build_html(payload, args.html)


if __name__ == "__main__":
    main()
