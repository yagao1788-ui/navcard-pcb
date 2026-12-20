"""Portable projection tests plus optional read-only R7 project checks (run at project root)."""
from pathlib import Path
import unittest

try:
    from shapely import LineString, Point, box
except ImportError as e:
    raise unittest.SkipTest("Optional plane tests need Shapely 2") from e

import planes


BOARD = Path("02_Hardware/EVT-01_RevA/RevD6")
CAM = Path("06_Testing/DFM/RevD6-JLC/NavCard-RevD6-JLC-DFM-R7.zip")
NATIVE = Path("build/pcb-skill/eda1/before/routes.json")


class ProjectionTests(unittest.TestCase):
    def test_overlaps_vs_actual_changes(self):
        raw=dict(tracks=[dict(net='N',width=.2,layer=1,points=[[40,10],[41,10],[40.5,10]])])
        new=dict(tracks=[dict(net='N',width=.2,layer=1,points=[[131.6,-86.2],[130.6,-86.2]])])
        self.assertEqual(planes.compare_centers(raw,new)['differences'],[])
        new['tracks'][0]['points'][1][1]+=.05
        self.assertTrue(planes.compare_centers(raw,new)['differences'])
        new['tracks'][0]['width']=.4
        self.assertEqual(planes.compare_centers(raw,new)['groups'],2)

    def test_two_coordinate_frames(self):
        self.assertEqual(planes.cam_point(41.7, 9.02, False), (28.3, -9.02))
        self.assertEqual(planes.cam_point(129.900001, -85.220001, True), (28.3, -9.02))

    def test_real_slot_kept_separate_from_own_and_other_vias(self):
        zone = box(-1, -2, 12, 2) - Point(1, 0).buffer(0.55) - Point(5, 0).buffer(0.55)
        zone = zone - box(8, -1, 9.2, 1)
        vias = {(1, 0): "CLK", (5, 0): "DATA", (9, 0): "GND"}
        row = planes.project(LineString([(0, 0), (10, 0)]), zone, "CLK", "GND", vias)
        self.assertEqual(row["missing_reference_mm"], 3.4)
        self.assertEqual(row["own_via_mm"], 1.1)
        self.assertEqual(row["other_via_mm"], 1.1)
        self.assertEqual(row["outside_via_zones_mm"], 1.2)
        self.assertIn("outside_via_zones_cam", row)

    def test_no_opening_from_a_nearby_via_alone(self):
        row = planes.project(LineString([(0, 1), (4, 1)]), box(-1, 0, 5, 2),
                             "CLK", "GND", {(2, 1.5): "DATA"})
        self.assertEqual(row["missing_reference_mm"], 0)
        self.assertEqual(row["other_via_mm"], 0)

    def test_reject_wrong_project_or_dialect(self):
        with self.assertRaises(ValueError):
            planes.read_cam(b"wrong archive", {})
        with self.assertRaises(ValueError):
            planes.decode("G02X100Y100D01*")
        with self.assertRaises(ValueError):
            planes.identify(box(0, 0, 3, 3), {(1, 1): "GND", (2, 2): "3V3"})

    @unittest.skipUnless(CAM.is_file() and BOARD.is_dir(), "R7 project files unavailable")
    def test_actual_cam(self):
        data = planes.analyze(BOARD, CAM)
        self.assertEqual(data["planes"]["G1"]["via_contacts"], 122)
        self.assertEqual(data["planes"]["G2"]["via_contacts"], 34)
        clk = data["nets"]["SPI_CLK"]
        self.assertEqual(clk["GBL"]["reference"], "3V3")
        self.assertEqual(clk["GTL"]["reference"], "GND")
        for layer, expected in [("GTL", 4.98046), ("GBL", 5.02324)]:
            self.assertAlmostEqual(clk[layer]["own_via_mm"], expected, places=4)
            self.assertEqual(clk[layer]["outside_via_zones_mm"], 0)
        for net in ("RF50", "USB_DP", "USB_DM"):
            self.assertEqual(data["nets"][net]["GTL"]["missing_reference_mm"], 0)

    @unittest.skipUnless(CAM.is_file() and BOARD.is_dir() and NATIVE.is_file(), "R7 native export unavailable")
    def test_native_import_agree_on_default_nets(self):
        native = planes.analyze(BOARD, CAM, NATIVE)
        self.assertEqual(native["nets"], planes.analyze(BOARD, CAM)["nets"])


if __name__ == "__main__":
    unittest.main()
