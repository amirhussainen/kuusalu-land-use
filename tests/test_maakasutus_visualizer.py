"""Stdlib-only tests for maakasutus_visualizer (run: python3 -m unittest discover -s tests)."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from maakasutus_visualizer import build_geojson, build_html, parse_xml


def parcel(coords, cadastre_id="12345:001:0001"):
    return {
        "id": "1",
        "cadastre_id": cadastre_id,
        "land_use": "ELAMUMAA",
        "ownership": "",
        "coords_wgs84": coords,
    }


class BuildGeojsonTests(unittest.TestCase):
    def build(self, parcels):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "out.geojson"
            return build_geojson(parcels, path), json.loads(path.read_text())

    def test_ring_is_closed(self):
        # RFC 7946 linear rings must end where they start.
        payload, _ = self.build(
            [parcel([(59.0, 25.0), (59.0, 25.1), (59.1, 25.1)])]
        )
        ring = payload["features"][0]["geometry"]["coordinates"][0]
        self.assertEqual(ring[0], ring[-1])
        self.assertGreaterEqual(len(ring), 4)
        self.assertEqual(ring[0], [25.0, 59.0])  # GeoJSON order is lon, lat

    def test_already_closed_ring_is_not_duplicated(self):
        coords = [(59.0, 25.0), (59.0, 25.1), (59.1, 25.1), (59.0, 25.0)]
        payload, _ = self.build([parcel(coords)])
        ring = payload["features"][0]["geometry"]["coordinates"][0]
        self.assertEqual(len(ring), 4)

    def test_degenerate_parcel_is_skipped(self):
        payload, _ = self.build([parcel([(59.0, 25.0), (59.1, 25.1)])])
        self.assertEqual(payload["features"], [])

    def test_hole_ring_is_kept_as_second_ring(self):
        # Esri orientation: outer ring clockwise, hole counter-clockwise.
        # Flattening both into one ring used to join them with a
        # spurious edge and fill the hole.
        outer = [(59.0, 25.0), (59.1, 25.0), (59.1, 25.1), (59.0, 25.1)]
        hole = [(59.02, 25.02), (59.02, 25.08), (59.08, 25.08), (59.08, 25.02)]
        p = parcel(outer)
        p["rings_wgs84"] = [outer, hole]
        payload, _ = self.build([p])
        geometry = payload["features"][0]["geometry"]
        self.assertEqual(geometry["type"], "Polygon")
        self.assertEqual(len(geometry["coordinates"]), 2)
        for ring in geometry["coordinates"]:
            self.assertEqual(ring[0], ring[-1])

    def test_disjoint_parts_become_multipolygon(self):
        part1 = [(59.0, 25.0), (59.1, 25.0), (59.1, 25.1), (59.0, 25.1)]
        part2 = [(59.2, 25.2), (59.3, 25.2), (59.3, 25.3), (59.2, 25.3)]
        p = parcel(part1)
        p["rings_wgs84"] = [part1, part2]
        payload, _ = self.build([p])
        geometry = payload["features"][0]["geometry"]
        self.assertEqual(geometry["type"], "MultiPolygon")
        self.assertEqual(len(geometry["coordinates"]), 2)
        # Bounds for the HTML map must cover both parts.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "out.html"
            build_html(payload, path)
            html = path.read_text(encoding="utf-8")
        self.assertIn("59.3", html)
        self.assertIn("25.3", html)


class ParseXmlTests(unittest.TestCase):
    def test_rings_are_parsed_separately(self):
        values = "".join(f"<Value>v{i}</Value>" for i in range(11))
        outer = (
            "<Ring>"
            "<Point><X>560000</X><Y>6590000</Y></Point>"
            "<Point><X>560000</X><Y>6591000</Y></Point>"
            "<Point><X>561000</X><Y>6591000</Y></Point>"
            "<Point><X>561000</X><Y>6590000</Y></Point>"
            "</Ring>"
        )
        hole = (
            "<Ring>"
            "<Point><X>560200</X><Y>6590200</Y></Point>"
            "<Point><X>560800</X><Y>6590200</Y></Point>"
            "<Point><X>560800</X><Y>6590800</Y></Point>"
            "<Point><X>560200</X><Y>6590800</Y></Point>"
            "</Ring>"
        )
        xml = (
            f'<Root><Record id="1">{values}'
            f'<Value xsi:type="esri:PolygonN">{outer}{hole}</Value>'
            "</Record></Root>"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "in.xml"
            path.write_text(xml, encoding="utf-8")
            parcels = parse_xml(str(path))
        self.assertEqual(len(parcels), 1)
        self.assertEqual(len(parcels[0]["rings_wgs84"]), 2)
        self.assertEqual([len(r) for r in parcels[0]["rings_wgs84"]], [4, 4])

    def test_pretty_printed_and_scientific_coordinates_are_parsed(self):
        # Whitespace/newlines between tags and scientific-notation
        # coordinates used to match nothing, dropping every parcel.
        values = "".join(f"<Value>v{i}</Value>" for i in range(11))
        points = [
            ("5.6E5", "6590000"),
            ("560000", "6.591E6"),
            ("561000.0", "6591000"),
            ("561000", "6590000"),
        ]
        ring = "<Ring>" + "".join(
            f"<Point>\n  <X>{x}</X>\n  <Y>{y}</Y>\n</Point>" for x, y in points
        ) + "</Ring>"
        xml = (
            f'<Root><Record id="1">{values}'
            f'<Value xsi:type="esri:PolygonN">{ring}</Value>'
            "</Record></Root>"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "in.xml"
            path.write_text(xml, encoding="utf-8")
            parcels = parse_xml(str(path))
        self.assertEqual(len(parcels), 1)
        self.assertEqual(
            parcels[0]["rings_lest"],
            [[(560000.0, 6590000.0), (560000.0, 6591000.0),
              (561000.0, 6591000.0), (561000.0, 6590000.0)]],
        )


class BuildHtmlTests(unittest.TestCase):
    def test_xml_value_cannot_break_out_of_script_block(self):
        payload = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {
                        "id": "1",
                        "cadastre_id": "</script><script>alert(1)</script>",
                        "land_use": "ELAMUMAA",
                    },
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [[[25.0, 59.0], [25.1, 59.0], [25.1, 59.1], [25.0, 59.0]]],
                    },
                }
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "out.html"
            build_html(payload, path)
            html = path.read_text(encoding="utf-8")
        self.assertNotIn("</script><script>alert(1)</script>", html)
        self.assertIn("\\u003c/script\\u003e", html)

    def test_empty_features_raise_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "No parcel geometry"):
                build_html(
                    {"type": "FeatureCollection", "features": []},
                    Path(tmp) / "out.html",
                )


if __name__ == "__main__":
    unittest.main()
