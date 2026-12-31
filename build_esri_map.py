#!/usr/bin/env python3
"""Convert an ArcGIS Workspace XML export into a compact interactive map."""

from __future__ import annotations

import json
import math
import sys
import xml.sax
from html import escape
from pathlib import Path


LAYER_LABELS = {
    "gis.kuusalu.kataster_20251210": "Cadastral parcels",
    "gis.kuusalu.riigiomand_20251210": "State-owned land",
    "gis.kuusalu.munitsipaalomand": "Municipal land",
    "gis.kuusalu.munitsipaalomand_ehitised": "Municipal buildings",
    "gis.kuusalu.kov_hoonestusoigus": "Building rights",
    "gis.kuusalu.kov_omandimarge": "Ownership notes",
    "gis.kuusalu.kov_korteriomand": "Apartment ownership",
    "gis.kuusalu.kov_iko": "KOV IKO parcels",
    "gis.kuusalu.detailplaneeringud": "Detailed plans",
    "gis.kuusalu.haljastus_hooldus": "Green-space maintenance",
    "gis.kuusalu.K_niitmine24_j": "Mowing routes",
    "gis.kuusalu.K_niitmine24_p": "Mowing points",
    "gis.kuusalu.jaatmekonteinerid_p": "Recycling container sites",
}

GEOMETRY_KINDS = {
    "esri:PolygonN": "polygon",
    "esri:PolylineN": "line",
    "esri:PointN": "point",
}


def inverse_estonia_grid(x: float, y: float) -> list[float]:
    """Convert EPSG:3301 coordinates to WGS84 longitude and latitude."""
    semi_major = 6378137.0
    inverse_flattening = 298.257222101
    flattening = 1 / inverse_flattening
    eccentricity = math.sqrt(2 * flattening - flattening**2)
    latitude_of_origin = math.radians(57.51755393055556)
    standard_parallel_1 = math.radians(58.0)
    standard_parallel_2 = math.radians(59.33333333333334)
    central_meridian = math.radians(24.0)
    false_easting = 500000.0
    false_northing = 6375000.0

    def m(latitude: float) -> float:
        return math.cos(latitude) / math.sqrt(
            1 - eccentricity**2 * math.sin(latitude) ** 2
        )

    def t(latitude: float) -> float:
        angle = math.pi / 4 - latitude / 2
        return math.tan(angle) / (
            (1 - eccentricity * math.sin(latitude))
            / (1 + eccentricity * math.sin(latitude))
        ) ** (eccentricity / 2)

    m1, m2 = m(standard_parallel_1), m(standard_parallel_2)
    t1, t2, t0 = t(standard_parallel_1), t(standard_parallel_2), t(latitude_of_origin)
    n = math.log(m1 / m2) / math.log(t1 / t2)
    f_constant = m1 / (n * t1**n)
    rho0 = semi_major * f_constant * t0**n
    delta_x = x - false_easting
    delta_y = rho0 - (y - false_northing)
    rho = math.hypot(delta_x, delta_y)
    theta = math.atan2(delta_x, delta_y)
    t_value = (rho / (semi_major * f_constant)) ** (1 / n)
    latitude = math.pi / 2 - 2 * math.atan(t_value)

    for _ in range(12):
        ratio = (1 - eccentricity * math.sin(latitude)) / (
            1 + eccentricity * math.sin(latitude)
        )
        latitude = math.pi / 2 - 2 * math.atan(t_value * ratio ** (eccentricity / 2))

    longitude = central_meridian + theta / n
    return [round(math.degrees(longitude), 5), round(math.degrees(latitude), 5)]


def point_distance_to_segment(point: list[float], start: list[float], end: list[float]) -> float:
    px, py = point
    ax, ay = start
    bx, by = end
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return math.hypot(px - ax, py - ay)
    # Clamp to the segment: without this the distance is measured to the
    # infinite line through start/end, so a point projecting beyond either
    # endpoint looks close and simplify() can wrongly drop it.
    fraction = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + fraction * dx), py - (ay + fraction * dy))


def simplify(points: list[list[float]], tolerance: float, closed: bool) -> list[list[float]]:
    """Use Douglas–Peucker simplification in metres before coordinate conversion."""
    input_points = list(points)
    if closed and len(input_points) > 1 and input_points[0] == input_points[-1]:
        input_points.pop()
    if len(input_points) < 3:
        return points

    def reduce(start_index: int, end_index: int) -> list[list[float]]:
        maximum_distance, furthest_index = -1.0, -1
        for index in range(start_index + 1, end_index):
            distance = point_distance_to_segment(
                input_points[index], input_points[start_index], input_points[end_index]
            )
            if distance > maximum_distance:
                maximum_distance, furthest_index = distance, index
        if maximum_distance > tolerance:
            return reduce(start_index, furthest_index) + reduce(furthest_index, end_index)
        return [input_points[start_index]]

    result = reduce(0, len(input_points) - 1) + [input_points[-1]]
    if closed:
        result.append(result[0])
        if len(result) < 4:
            # A GeoJSON linear ring needs at least 4 positions; a small
            # parcel can collapse below that at this tolerance, so keep
            # the original ring instead of emitting a degenerate one.
            return input_points + [input_points[0]]
    return result


class WorkspaceHandler(xml.sax.ContentHandler):
    def __init__(self) -> None:
        super().__init__()
        self.stack: list[dict[str, object]] = []
        self.layers: list[dict[str, object]] = []
        self.table: dict[str, object] | None = None
        self.geometry: dict[str, object] | None = None
        self.minimum_longitude: float | None = None
        self.minimum_latitude: float | None = None
        self.maximum_longitude: float | None = None
        self.maximum_latitude: float | None = None

    def startElement(self, name: str, attrs: xml.sax.xmlreader.AttributesImpl) -> None:
        self.stack.append({"name": name, "text": []})
        if name == "DatasetData":
            self.table = {"name": None, "kind": None, "coordinates": []}
        elif self.table and name == "Value" and attrs.get("xsi:type") in GEOMETRY_KINDS:
            self.geometry = {
                "type": attrs.get("xsi:type"),
                "parts": [],
                "current_part": None,
                "point": None,
            }
        elif self.geometry and name in {"Ring", "Path"}:
            current_part: list[list[float]] = []
            self.geometry["current_part"] = current_part
            self.geometry["parts"].append(current_part)
        elif self.geometry and name == "Point":
            self.geometry["point"] = {}

    def characters(self, content: str) -> None:
        if self.stack:
            self.stack[-1]["text"].append(content)

    def endElement(self, name: str) -> None:
        node = self.stack[-1]
        text = "".join(node["text"]).strip()
        if self.table and name == "DatasetName":
            self.table["name"] = text
        if self.geometry and name in {"X", "Y"}:
            coordinate_name = name.lower()
            if self.geometry["point"] is not None:
                self.geometry["point"][coordinate_name] = float(text)
            else:
                self.geometry[coordinate_name] = float(text)
        if self.geometry and name == "Point" and self.geometry["point"] is not None:
            point = self.geometry["point"]
            current_part = self.geometry["current_part"]
            if "x" in point and "y" in point and current_part is not None:
                current_part.append([point["x"], point["y"]])
            self.geometry["point"] = None
        if self.geometry and name == "Value":
            self._add_geometry(self.geometry)
            self.geometry = None
        if self.table and name == "DatasetData":
            coordinates = self.table["coordinates"]
            layer_name = self.table["name"]
            if layer_name and coordinates:
                kind = self.table["kind"]
                geometry_type = {
                    "polygon": "MultiPolygon",
                    "line": "MultiLineString",
                    "point": "MultiPoint",
                }[kind]
                self.layers.append(
                    {
                        "id": layer_name,
                        "label": LAYER_LABELS.get(layer_name, layer_name),
                        "kind": kind,
                        "count": len(coordinates),
                        "geometry": {"type": geometry_type, "coordinates": coordinates},
                    }
                )
            self.table = None
        self.stack.pop()

    def _convert_points(self, points: list[list[float]], closed: bool) -> list[list[float]]:
        converted: list[list[float]] = []
        for x, y in simplify(points, tolerance=18, closed=closed):
            longitude, latitude = inverse_estonia_grid(x, y)
            self.minimum_longitude = (
                longitude
                if self.minimum_longitude is None
                else min(self.minimum_longitude, longitude)
            )
            self.maximum_longitude = (
                longitude
                if self.maximum_longitude is None
                else max(self.maximum_longitude, longitude)
            )
            self.minimum_latitude = (
                latitude
                if self.minimum_latitude is None
                else min(self.minimum_latitude, latitude)
            )
            self.maximum_latitude = (
                latitude
                if self.maximum_latitude is None
                else max(self.maximum_latitude, latitude)
            )
            converted.append([longitude, latitude])
        return converted

    def _add_geometry(self, geometry: dict[str, object]) -> None:
        if not self.table or geometry["type"] not in GEOMETRY_KINDS:
            return
        kind = GEOMETRY_KINDS[geometry["type"]]
        self.table["kind"] = self.table["kind"] or kind
        coordinates = self.table["coordinates"]
        if kind == "point":
            if "x" in geometry and "y" in geometry:
                coordinates.append(self._convert_points([[geometry["x"], geometry["y"]]], False)[0])
        elif kind == "line":
            for part in geometry["parts"]:
                if len(part) > 1:
                    coordinates.append(self._convert_points(part, False))
        else:
            rings = [
                self._convert_points(ring, True)
                for ring in geometry["parts"]
                if len(ring) > 2
            ]
            if rings:
                coordinates.append(rings)


def build_preview_html(payload: dict[str, object]) -> str:
    layers = payload.get("layers", [])
    bounds = payload.get("bounds", [])
    total_geometries = sum(layer.get("count", 0) for layer in layers)
    summary_items = [
        "<section style='font-family: Arial, sans-serif; max-width: 980px; margin: 2rem auto; padding: 1rem 1.25rem; border: 1px solid #d0d7de; border-radius: 8px; background: #f8fafc;'>",
        "<h1 style='margin-top: 0;'>Map preview</h1>",
        f"<p><strong>{len(layers)}</strong> layers and <strong>{total_geometries}</strong> geometries were generated.</p>",
    ]
    if bounds and all(value is not None for value in bounds):
        summary_items.append(
            f"<p>Bounds: {bounds[0]:.5f}, {bounds[1]:.5f} to {bounds[2]:.5f}, {bounds[3]:.5f}</p>"
        )
    summary_items.append("<ul>")
    for layer in layers[:12]:
        layer_id = escape(str(layer.get("id", "unnamed")))
        layer_kind = escape(str(layer.get("kind", "unknown")))
        count = layer.get("count", 0)
        summary_items.append(
            f"<li><strong>{layer_id}</strong> — {layer_kind} — {count} geometries</li>"
        )
    summary_items.append("</ul>")
    if len(layers) > 12:
        summary_items.append(f"<p>…and {len(layers) - 12} more layers.</p>")
    summary_items.append("</section>")
    return "\n".join(summary_items)


def _json_for_script(value: object) -> str:
    """Serialize JSON for embedding inside a <script> block.

    Layer ids and labels come from the input XML, so a value containing
    "</script>" must not be able to terminate the block and inject
    markup into the generated page. The \\uXXXX escapes are valid JSON
    string escapes, so the parsed data is unchanged.
    """
    return (
        json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )


def build_map(source: Path, template: Path, output: Path) -> None:
    handler = WorkspaceHandler()
    xml.sax.parse(str(source), handler)
    if not handler.layers:
        # Without this, bounds stay None: the output file was written and
        # only then did formatting the bounds crash with a TypeError.
        raise ValueError(
            "No geometries found in the source XML; nothing to map."
        )
    handler.layers.sort(key=lambda layer: layer["count"], reverse=True)
    payload = {
        "source_crs": "EPSG:3301",
        "display_crs": "EPSG:4326",
        "bounds": [
            handler.minimum_longitude,
            handler.minimum_latitude,
            handler.maximum_longitude,
            handler.maximum_latitude,
        ],
        "layers": handler.layers,
    }
    html = template.read_text(encoding="utf-8")
    placeholder = "/*__MAP_DATA__*/"
    if placeholder not in html:
        raise ValueError("The map-data placeholder is missing from the template.")
    html = html.replace(placeholder, _json_for_script(payload))
    html = html.replace("</body>", f"{build_preview_html(payload)}\n</body>", 1)
    output.write_text(html, encoding="utf-8")
    total = sum(layer["count"] for layer in handler.layers)
    print(
        f"layers={len(handler.layers)} geometries={total} "
        f"bounds={handler.minimum_longitude:.5f},{handler.minimum_latitude:.5f},"
        f"{handler.maximum_longitude:.5f},{handler.maximum_latitude:.5f} "
        f"bytes={output.stat().st_size}"
    )


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(f"Usage: {Path(sys.argv[0]).name} SOURCE_XML TEMPLATE_HTML OUTPUT_HTML")
    build_map(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
