"""Offline smoke tests for the documented examples and a negative netlist check."""
from pathlib import Path
import json
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Examples(unittest.TestCase):
    def invoke(self, script, *args, expected=0):
        p = subprocess.run([sys.executable, "-B", str(ROOT / "scripts" / (script + ".py")), *map(str, args)],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(p.returncode, expected, p.stderr.decode("utf8", "replace")[:600])
        return p.stdout

    def test_commands(self):
        for tool in ("electrical", "placement", "pathfinder"):
            with self.subTest(script=tool):
                case = ROOT / "examples" / (tool + ".json")
                spec = (ROOT / "references" / (tool + ".md")).read_text("utf8").split("```json")[1].split("```")[0]
                self.assertEqual(json.loads(case.read_bytes()), json.loads(spec))
                result = json.loads(self.invoke(tool, case))
                if tool == "electrical":
                    self.assertEqual(result["unknown_count"], 0)
                elif tool == "placement":
                    self.assertTrue(result["candidates"])
                else:
                    self.assertEqual(result["status"], "candidate")

    def test_report_and_swapped_pins(self):
        with tempfile.TemporaryDirectory() as folder:
            temp = Path(folder)
            work = temp / "scan"
            shutil.copytree(ROOT / "examples" / "scan", work)
            plain = json.loads(self.invoke("routes", work / "routes.json"))
            self.assertEqual(plain["nets"]["SCK"]["total_mm"], 10)
            self.assertEqual(plain["return_screen"][0]["nearest_ground_mm"], 2)
            good = temp / "ok"
            self.invoke("review", "--scan", work, "--out", good)
            report = json.loads((good / "results.json").read_bytes())
            self.assertTrue(report["netlist_match"])
            self.assertEqual(report["endpoint_count"], 4)
            self.assertTrue(report["unverified"])
            self.assertTrue((good / "Review.html").is_file())
            sch = work / "sch.tel"
            sch.write_text(sch.read_text("utf8").replace("J2.1","J2.x").replace("J2.2","J2.1").replace("J2.x","J2.2"), encoding="utf8")
            bad = temp / "bad"
            self.invoke("review", "--scan", work, "--out", bad, expected=1)
            self.assertFalse(json.loads((bad / "results.json").read_bytes())["netlist_match"])


if __name__ == "__main__":
    unittest.main()
