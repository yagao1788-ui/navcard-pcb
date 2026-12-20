"""Collision, path, precision and provenance checks for pathfinder."""
import json
import math
from pathlib import Path
import unittest

from pathfinder import solve


class PathTests(unittest.TestCase):
    def setUp(self):
        doc = Path(__file__).resolve().parents[1] / "references" / "pathfinder.md"
        self.case = json.loads(doc.read_text("utf-8").split("```json")[1].split("```")[0])

    def test_detour(self):
        result = solve(self.case)
        self.assertEqual(result, solve(self.case))
        self.assertNotIn("source_sha256", result)
        self.assertNotIn("frame", result)
        self.assertEqual(result["vias"], [])
        track, = result["tracks"]
        self.assertEqual(track["points"], [[1, 3], [2.5, 1.5], [9.5, 1.5], [11, 3]])
        self.assertEqual(track["width"], 0.2)
        self.assertEqual(track["net"], "IO_TEST")
        self.assertAlmostEqual(result["length_mm"], 7 + 3*math.sqrt(2), places=5)
        self.assertAlmostEqual(result["cost_mm"] - result["length_mm"], 0.7)
        free = solve(self.case | {"turn_penalty_mm": 0})
        self.assertLessEqual(result["turns"], free["turns"])

    def test_straight_and_diagonal(self):
        direct = solve(self.case | {"obstacles": [], "layer": 2})
        line = direct["tracks"][0]
        self.assertEqual(line["layer"], 2)
        self.assertEqual(line["points"], [[1, 3], [11, 3]])
        diagonal = solve(self.case | {"obstacles": [], "end_mm": [4, 6]})
        self.assertEqual(diagonal["turns"], 0)
        self.assertAlmostEqual(diagonal["length_mm"], 3*math.sqrt(2), places=5)

    def test_expanded_clearance_and_boundary(self):
        for y, blocked in [(3.3, True), (3.29999, True), (3.30001, False)]:
            obstacle = {"id": "pad", "box_mm": [0.8, y, 1.2, 3.5]}
            r = solve(self.case | {"obstacles": [obstacle]})
            self.assertEqual(r["status"] == "no_path", blocked)
            if blocked:
                self.assertIn("obstacle/pad", r["reason"])
        r = solve(self.case | {"edge_mm": 0.90000001})
        self.assertEqual(r["reason"], "start blocked by edge")
        self.assertEqual(solve(self.case | {"edge_mm": 0.9})["status"], "candidate")

    def test_wall_between_grid_points(self):
        thin = {"id": "wall", "box_mm": [5.49, 0, 5.51, 7]}
        result = solve(self.case | {"step_mm": 1, "obstacles": [thin]})
        self.assertEqual(result["status"], "no_path")
        self.assertEqual(result["tracks"], [])
        self.assertEqual(result["vias"], [])

    def test_forbid_corner_cutting(self):
        masks = [{"id": "X", "box_mm": [1.95, 0.95, 2.05, 1.05]},
                 {"id": "Y", "box_mm": [0.95, 1.95, 1.05, 2.05]}]
        r = solve(self.case | {"start_mm": [1, 1], "end_mm": [2, 2], "step_mm": 1,
                               "corridor_mm": [0, 0, 3, 3], "obstacles": masks})
        self.assertEqual(r["status"], "no_path")

    def test_fine_native_coordinates_and_metadata(self):
        start, end = [129.899999, -85.22], [130.899999, -85.22]
        spec = self.case | {"start_mm": start, "end_mm": end, "grid_origin_mm": start,
                            "width_mm": 0.299999, "corridor_mm": [125, -90, 135, -80],
                            "obstacles": [], "frame": "eda-api-mm", "source_sha256": "aF"*32}
        r = solve(spec)
        self.assertEqual(r["frame"], "eda-api-mm")
        self.assertEqual(r["source_sha256"], spec["source_sha256"])
        self.assertEqual(r["tracks"][0]["points"], [start, end])
        self.assertEqual(r["tracks"][0]["width"], 0.299999)
        with self.assertRaisesRegex(ValueError, "off grid"):
            solve(spec | {"end_mm": [130.89999901, -85.22]})

    def test_budget(self):
        result = solve(self.case | {"max_expansions": 1})
        self.assertEqual(result["status"], "search_limit")
        self.assertEqual(result["tracks"], [])

    def test_reject_invalid(self):
        for error in ({"start_mm": [1.1, 3]}, {"end_mm": [11, 3.01]},
                      {"end_mm": [1, 3]}, {"layer": 3}, {"layer": True},
                      {"width_mm": 0}, {"turn_penalty_mm": -1},
                      {"source_sha256": "a"*63}, {"source_sha256": "g"*64},
                      {"frame": "screen-mm"}, {"frame": None}, {"obstacle": []}):
            with self.subTest(error=error), self.assertRaises(ValueError):
                solve(self.case | error)


if __name__ == "__main__":
    unittest.main()
