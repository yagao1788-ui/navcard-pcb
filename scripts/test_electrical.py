"""Regression tests for the published example and failure modes. No PCB or network access."""

import json
import math
from pathlib import Path
import subprocess
import sys
import unittest

import electrical as model


HERE = Path(__file__).resolve().parent
DOC = (HERE.parent / "references" / "electrical.md").read_text(encoding="utf-8")
EXAMPLE = DOC.split("```json", 1)[1].split("```", 1)[0]


class ElectricalTests(unittest.TestCase):
    def setUp(self):
        sample = json.loads(EXAMPLE)
        self.single, self.pair = sample["impedance"]
        self.path = sample["dc"][0]
        self.step = sample["transient"][0]

    def cli(self, payload, code):
        proc = subprocess.run([sys.executable, "-B", str(HERE / "electrical.py"), "-"],
                              input=payload.encode("utf-8-sig"), capture_output=True, check=False)
        self.assertEqual(proc.returncode, code, proc.stderr)
        return json.loads(proc.stdout)

    def test_example_units_and_signs(self):
        result = self.cli(EXAMPLE, 0)
        self.assertEqual(result["unknown_count"], 0)
        a, b = result["results"]["impedance"]
        self.assertAlmostEqual(a["impedance_ohm"], 46.17684, places=4)
        self.assertAlmostEqual(b["impedance_ohm"], 75.38012, places=4)
        self.assertLess(b["delta_percent"], 0)
        self.assertGreater(b["impedance_ohm"], a["impedance_ohm"])

    def test_inverse_width_reaches_target(self):
        for case in (self.single, self.pair):
            width = model.impedance(case)["candidate_width_mm"]
            solved = model.impedance(dict(case, width_mm=width))
            self.assertAlmostEqual(solved["impedance_ohm"], case["target_ohm"])

    def test_closer_pair_has_lower_impedance(self):
        closer = model.impedance(dict(self.pair, gap_mm=0.15))
        self.assertLess(closer["impedance_ohm"], model.impedance(self.pair)["impedance_ohm"])

    def test_no_silent_fallback_to_single_trace_or_default_stack(self):
        rows = [{k: v for k, v in self.pair.items() if k != name}
                for name in ("gap_mm", "stackup_source", "er", "t_um", "h_mm")]
        rows.extend([dict(self.pair, geometry="coplanar"), dict(self.single, width_mm=3),
                     dict(self.pair, gap_mm=0.005), dict(self.pair, er=True)])
        report = self.cli(json.dumps({"impedance": rows + [self.single]}), 1)
        self.assertEqual(report["unknown_count"], len(rows))
        self.assertTrue(all("impedance_ohm" not in item for item in report["results"]["impedance"][:-1]))
        self.assertEqual(report["results"]["impedance"][-1]["status"], "estimate")

    def test_link_with_vias_and_contact(self):
        result = model.dc(self.path)
        self.assertAlmostEqual(result["segments"][2]["mohm"], 0.540355, places=6)
        self.assertAlmostEqual(result["total_mohm"], 33.528355, places=5)
        self.assertAlmostEqual(result["margin_mv"], -3.528355, places=5)
        self.assertEqual(result["largest_drop"], self.path["segments"][0]["name"])
        self.assertEqual(result["min_copper_area"], self.path["segments"][1]["name"])

    def test_current_temperature_and_parallel_holes(self):
        via = self.path["segments"][2]
        first = model.dc(dict(self.path, segments=[via]))
        second = model.dc(dict(self.path, segments=[dict(via, count=1)], temp_c=120, current_a=2))
        self.assertAlmostEqual(second["total_mohm"] / first["total_mohm"], 2 * 1.393)
        self.assertAlmostEqual(second["loss_mw"] / first["loss_mw"], 8 * 1.393)

    def test_missing_plating_invalidates_whole_series(self):
        del self.path["segments"][2]["plating_um"]
        entry = model.evaluate({"dc": [self.path]})["results"]["dc"][0]
        self.assertEqual(entry["status"], "unknown")
        self.assertIn("segments[2]", entry["reason"])
        self.assertNotIn("drop_mv", entry)

    def test_transient_units(self):
        result = model.transient(self.step)
        self.assertEqual(result["sum_mv"], 70)
        self.assertEqual(result["margin_mv"], 10)
        self.assertAlmostEqual(result["min_effective_uf"], 41.666667, places=5)
        self.assertEqual(result["target_mohm"], 160)

    def test_negative_cap_headroom(self):
        result = model.transient(dict(self.step, loop_nh=16))
        self.assertLess(result["margin_mv"], 0)
        self.assertNotIn("min_effective_uf", result)
        self.assertIn("cap_note", result)

    def test_bad_number_or_typo(self):
        for bad in (dict(self.step, step_a=float("inf")), dict(self.step, rise_ns=0),
                    dict(self.step, effective_uf="50"), dict(self.step, step_ma=500)):
            self.assertEqual(model.evaluate({"transient": [bad]})["unknown_count"], 1)

    def test_equal_copper_length_different_delays(self):
        case = json.loads(EXAMPLE)["skew"][0]
        r = model.skew(case)
        self.assertEqual([p["delay_ps"] for p in r["paths"].values()], [132,145])
        self.assertEqual((r["skew_ps"],r["margin_ps"],r["first_minus_second_ps"]), (13,-3,-13))
        case["paths"].reverse()
        self.assertEqual(model.skew(case)["first_minus_second_ps"],13)
        case["paths"][0]["segments"][1]["delay_ps"] = 130
        self.assertEqual(model.evaluate({"skew":[case]})["unknown_count"],1)

    def test_pdn_independent_port_calculation(self):
        case = json.loads(EXAMPLE)["pdn"][0]
        r = model.pdn(case)
        self.assertEqual(r["target_mohm"],100)
        self.assertLess(r["sampled_margin_mohm"],0)
        self.assertTrue(11e6 < r["max_sample_hz"] < 13e6)
        self.assertTrue(any(k["hz"]==r["max_sample_hz"] for k in r["local_peaks"]))
        # Independently combine three impedances using product over pairwise products.
        for peak in r["local_peaks"]:
            w = math.tau * peak["hz"]
            a = .015 + 4e-9j*w
            b = .007 + 1.5e-9j*w + 1/(10e-6j*w)
            c = .015 + .7e-9j*w + 1/(.1e-6j*w)
            self.assertAlmostEqual(peak["mohm"],1000*abs(a*b*c/(a*b+b*c+a*c)),places=8)
        self.assertAlmostEqual(r["branch_resonance_hz"]["C1"],1299494.66872279,places=5)

    def test_pdn_cannot_treat_missing_esl_or_esr_as_zero(self):
        case = json.loads(EXAMPLE)["pdn"][0]
        cap = case["caps"][0]
        bad = [dict(case,caps=[dict(cap,loop_nh=0)]), dict(case,caps=[cap,cap]),
               dict(case,start_hz=case["stop_hz"]), dict(case,source=" "),
               dict(case,caps=[{k:v for k,v in cap.items() if k!="esr_mohm"}])]
        self.assertEqual(model.evaluate({"pdn":bad})["unknown_count"],len(bad))

    def test_invalid_document(self):
        for payload in ('{"dc": [], "dc":[]}', '{}', '{"other":[]}', '[]', 'not json'):
            self.assertIn("error", self.cli(payload, 2))


if __name__ == "__main__":
    unittest.main()
