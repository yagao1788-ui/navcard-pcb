"""Behavior checks for the local placement search."""
import json
from pathlib import Path
import unittest

from placement import solve, unique_keys


class PlacementTests(unittest.TestCase):
    def setUp(self):
        self.part = {"ref": "R1", "size_mm": [4, 2], "side": "top",
                     "angles_deg": [0], "pads_mm": {"A": [-1, 0.25]}}
        self.spec = {
            "board_mm": [20, 20], "edge_mm": 0.2, "gap_mm": 0.1,
            "window_mm": [5, 5, 5, 5], "step_mm": 0.1,
            "part": self.part, "fixed": [], "keepouts": [], "links": []
        }

    def test_documented_case(self):
        doc = Path(__file__).resolve().parents[1] / "references" / "placement.md"
        sample = json.loads(doc.read_text("utf-8").split("```json")[1].split("```")[0])
        result = solve(sample)
        first = result["candidates"][0]
        self.assertEqual(first["xy_mm"], [8.4, 7])
        self.assertEqual(first["angle_deg"], 0)
        self.assertEqual(first["distances_mm"], {"VDD": 0.8, "GND": 1.0})
        self.assertAlmostEqual(first["weighted_manhattan_mm"], 3.4)
        self.assertEqual(len(result["candidates"]), 3)
        self.assertEqual(result["searched"], 51*71*4)
        self.assertEqual(result["feasible"] + sum(result["rejected_first"].values()),
                         result["searched"])
        sample["part"]["angles_deg"].reverse()
        self.assertEqual(result, solve(sample))

    def test_edge_rotation_and_half_unit(self):
        self.part["angles_deg"] = [0, 90]
        self.spec["window_mm"] = [1.2, 5, 1.2, 5]
        result = solve(self.spec)
        self.assertEqual(result["rejected_first"], {"edge": 1})
        self.assertEqual(result["candidates"][0]["pads_mm"]["A"], [0.95, 4.0])
        self.part["size_mm"][1] = 2.00001
        self.assertEqual(solve(self.spec)["status"], "no_candidate")

    def test_opposite_face_and_through_block(self):
        self.part.update(side="bottom", angles_deg=[90])
        self.spec["fixed"] = [{"ref": "IC1", "side": "top", "box_mm": [4, 4, 6, 6]}]
        self.assertEqual(solve(self.spec)["candidates"][0]["pads_mm"]["A"], [4.75, 6])
        self.spec["keepouts"] = [{"ref": "hole", "side": "both", "box_mm": [5, 5, 6, 7]}]
        self.assertEqual(solve(self.spec)["rejected_first"], {"keepouts/hole": 1})

    def test_diagonal_gap_and_zero_clearance(self):
        box = [7.06, 6.08, 8, 8]
        self.spec["fixed"] = [{"ref": "C1", "side": "top", "box_mm": box}]
        self.assertEqual(solve(self.spec)["feasible"], 1)
        box[0] = 7.05999
        self.assertEqual(solve(self.spec)["feasible"], 0)
        self.spec["gap_mm"] = 0
        box[:2] = [7, 5]
        self.assertEqual(solve(self.spec)["feasible"], 1)
        box[0] = 6.99999
        self.assertEqual(solve(self.spec)["rejected_first"], {"fixed/C1": 1})

    def test_min_max_and_weight(self):
        gate = {"name": "sensitive", "point_mm": [2, 9], "min_mm": 5, "max_mm": 5,
                "weight": 0}
        self.spec["links"] = [gate]
        self.assertEqual(solve(self.spec)["candidates"][0]["weighted_manhattan_mm"], 0)
        gate["point_mm"] = [2.01, 9]
        self.assertEqual(solve(self.spec)["rejected_first"], {"min/sensitive": 1})
        gate["point_mm"] = [1.99, 9]
        self.assertEqual(solve(self.spec)["rejected_first"], {"max/sensitive": 1})

    def test_invalid_inputs(self):
        for change in [{"links": [{"name": "X", "pad": "bad", "point_mm": [1, 1]}]},
                       {"fixed": [{"ref": "R1", "side": "top", "box_mm": [1, 1, 3, 3]}]},
                       {"keepout": []}, {"edge_mm": float("nan")}, {"gap_mm": -1},
                       {"step_mm": 0}, {"step_mm": 0.000001}, {"limit": True}]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                solve(self.spec | change)
        with self.assertRaises(ValueError):
            json.loads('{"side":"top","side":"bottom"}', object_pairs_hook=unique_keys)


if __name__ == "__main__":
    unittest.main()
