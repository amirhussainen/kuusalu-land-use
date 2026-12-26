"""Stdlib-only tests for maakasutus_visualizer (run: python3 -m unittest discover -s tests)."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from maakasutus_visualizer import build_geojson, build_html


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
