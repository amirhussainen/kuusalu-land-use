"""Stdlib-only tests for build_esri_map (run: python3 -m unittest discover -s tests)."""

import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from build_esri_map import (
    build_map,
    build_preview_html,
    inverse_estonia_grid,
    point_distance_to_segment,
    simplify,
)


class PointDistanceToSegmentTests(unittest.TestCase):
    def test_perpendicular_distance_inside_segment(self):
        self.assertAlmostEqual(
            point_distance_to_segment([5.0, 3.0], [0.0, 0.0], [10.0, 0.0]), 3.0
        )

    def test_distance_beyond_segment_end_uses_endpoint(self):
        # The projection of (20, 1) falls past the end (10, 0), so the
        # distance is to that endpoint, not 1.0 to the infinite line.
        self.assertAlmostEqual(
            point_distance_to_segment([20.0, 1.0], [0.0, 0.0], [10.0, 0.0]),
            math.hypot(10.0, 1.0),
        )

    def test_distance_before_segment_start_uses_startpoint(self):
        self.assertAlmostEqual(
            point_distance_to_segment([-3.0, 4.0], [0.0, 0.0], [10.0, 0.0]), 5.0
        )

    def test_degenerate_segment(self):
        self.assertAlmostEqual(
            point_distance_to_segment([3.0, 4.0], [0.0, 0.0], [0.0, 0.0]), 5.0
        )


class SimplifyTests(unittest.TestCase):
    def test_keeps_point_projecting_beyond_segment_end(self):
        # Regression: with an unclamped projection this point measured
        # 1 m from the line and was dropped at tolerance 5.
        points = [[0.0, 0.0], [20.0, 1.0], [10.0, 0.0]]
        self.assertEqual(simplify(points, tolerance=5, closed=False), points)

    def test_drops_near_collinear_point(self):
        points = [[0.0, 0.0], [5.0, 0.1], [10.0, 0.0]]
        self.assertEqual(
            simplify(points, tolerance=1, closed=False), [[0.0, 0.0], [10.0, 0.0]]
        )

    def test_closed_ring_stays_closed(self):
        ring = [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 10.0], [0.0, 0.0]]
        result = simplify(ring, tolerance=1, closed=True)
        self.assertEqual(result[0], result[-1])
        self.assertGreaterEqual(len(result), 4)

    def test_small_closed_ring_is_not_collapsed_below_four_positions(self):
        # Regression: at the 18 m tolerance used for map building, a
        # 10x10 m parcel simplified to [[0,0],[0,10],[0,0]] — a
        # degenerate ring that is not valid GeoJSON.
        ring = [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 10.0], [0.0, 0.0]]
        self.assertEqual(simplify(ring, tolerance=18, closed=True), ring)


class InverseEstoniaGridTests(unittest.TestCase):
    def test_false_easting_northing_origin(self):
        # EPSG:3301 false easting/northing maps to the projection origin:
        # central meridian 24E, latitude of origin ~57.51755N.
        self.assertEqual(inverse_estonia_grid(500000.0, 6375000.0), [24.0, 57.51755])


class BuildPreviewHtmlTests(unittest.TestCase):
    def test_layer_id_is_escaped(self):
        payload = {
            "layers": [{"id": "<script>x</script>", "kind": "polygon", "count": 1}],
            "bounds": [25.0, 59.0, 26.0, 60.0],
        }
        html = build_preview_html(payload)
        self.assertNotIn("<script>x</script>", html)
        self.assertIn("&lt;script&gt;", html)


class BuildMapTests(unittest.TestCase):
    def test_xml_without_geometries_fails_before_writing_output(self):
        # Regression: empty input used to write the HTML, then crash with
        # a TypeError formatting the None bounds.
        repo = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "in.xml"
            output = Path(tmp) / "out.html"
            source.write_text(
                "<Workspace><DatasetData>"
                "<DatasetName>gis.kuusalu.kataster_20251210</DatasetName>"
                "</DatasetData></Workspace>",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "No geometries"):
                build_map(source, repo / "template.html", output)
            self.assertFalse(output.exists())

    def test_dataset_name_cannot_break_out_of_script_block(self):
        # Layer ids come from the input XML; a crafted DatasetName must
        # not terminate the <script> block holding the map data.
        repo = Path(__file__).resolve().parents[1]
        xml = (repo / "examples" / "sample.xml").read_text(encoding="utf-8")
        xml = xml.replace(
            "gis.kuusalu.kataster_20251210",
            "x&lt;/script&gt;&lt;script&gt;alert(1)&lt;/script&gt;",
        )
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "in.xml"
            output = Path(tmp) / "out.html"
            source.write_text(xml, encoding="utf-8")
            build_map(source, repo / "template.html", output)
            html = output.read_text(encoding="utf-8")
        self.assertNotIn("</script><script>alert(1)", html)
        self.assertIn("\\u003c/script\\u003e", html)
        # The escaped JSON still parses back to the original layer id.
        payload = html.split("window.__MAP_DATA__ = ", 1)[1].split(";\n", 1)[0]
        self.assertEqual(
            json.loads(payload)["layers"][0]["id"],
            "x</script><script>alert(1)</script>",
        )


if __name__ == "__main__":
    unittest.main()
