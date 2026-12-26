"""Stdlib-only tests for build_esri_map (run: python3 -m unittest discover -s tests)."""

import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from build_esri_map import (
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


if __name__ == "__main__":
    unittest.main()
