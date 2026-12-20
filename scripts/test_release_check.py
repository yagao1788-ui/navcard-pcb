"""Synthetic normalized exports only. Does not need a live EDA installation."""
from pathlib import Path
import json
import tempfile
import unittest
from zipfile import ZipFile

import release_check as rc


TEL = """$PACKAGES
,
        R0603 ! MPN ! '0 Ω' ,
        ; R1 R2
$NETS
'A' ; R1.1 ,

        R2.1
B ; R1.2
$END
"""


class Files(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.board = b = Path(tmp.name)
        for name in ('CAM', 'Import/Sample', 'Procurement', 'Validation', 'Export'):
            (b / name).mkdir(parents=True)
        self.export = b / 'Export'
        self.original = self.export / 'Review-CAM.zip'
        self.cam = b / 'CAM/board.zip'
        for folder in (self.export, b / 'Validation'):
            for file in ('sch.tel', 'pcb.tel'):
                (folder / file).write_text(TEL, encoding='utf-8')
            (folder / 'checks.json').write_text('[{"pcb":{"state":"passed","totalCount":0},"sch":[]}]')
        for folder in (self.export, b):
            (folder / 'board.eprj2').write_bytes(b'opaque native bytes')
        (b / 'Import/Sample/Nets.csv').write_text('Net,Endpoints\nB,R1.2\nA,R2.1 R1.1\n')
        (b / 'Import/Sample/Parts.csv').write_text(
            'Ref,Fit,LCSC,MPN_or_land,Footprint,Assembly_face,PCB_X_rear,PCB_Y_rear,CW_rear\n'
            'R1,FIT,C7,MPN,R0603,FRONT,2,1,0\nR2,DNP,C7,MPN,R0603,REAR,2,2,0\n')
        (b / 'Validation/pad-centers.csv').write_text(
            'pad,layer,net,cam_x,cam_y\nR1.1,GBL,A,1,-1\nR1.2,GBL,B,3,-1\n'
            'R2.1,GTL,A,1,-2\nR2.2,GTL,,3,-2\n')
        (b / 'Procurement/Board-BOM.csv').write_text(
            '立创料号,制造商型号,封装,单板净用,实装位号,正面位号（屏幕侧）,背面位号,同料号免装位号\n'
            'C7,MPN,R0603,1,R1,R1,,R2\n', encoding='utf-8-sig')
        (b / 'Procurement/SMT-parts.csv').write_text(
            'Comment,Designator,Footprint,LCSC Part #,Quantity\nMPN,R1,R0603,C7,1\n')
        (b / 'Procurement/Do-not-fit.csv').write_text('位号,封装\nR2,R0603\n', encoding='utf-8')
        self.probe = {
            'lengthUnit': 'mm',
            'components': {'fields': ['COMPONENT_NAME', 'LAYER', 'X_COORDINATE', 'Y_COORDINATE'],
                           'rows': [['R1', 'B', 2, -1], ['R2', 'T', 2, -2]]},
            'pins': {'fields': ['PIN_NAME', 'PIN_X', 'PIN_Y', 'LAYER', 'NET_NAME'],
                     'rows': [['R1_1', 1, -1, 'B', 'NET_1'], ['R1_2', 3, -1, 'B', 'B'],
                              ['R2_1', 1, -2, 'T', 'NET_1'], ['R2_2', 3, -2, 'T', 'NET_2']]}}
        self.files = {name: f'G04 Layer: {layer}*\n%MOMM*%\n%FSLAX45Y45*%\nX1Y1D03*\nM02*'
                      for name, layer in rc.gerber_names(4).items()}
        for key, kind in [('PTH', 'PLATED'), ('NPTH', 'NON_PLATED')]:
            self.files[f'Drill_{key}_Through.DRL'] = f';TYPE={kind}\nM48\nMETRIC,LZ\nX1Y2\nM30'
        self.pack()

    def pack(self):
        for path in (self.cam, self.original):
            with ZipFile(path, 'w') as z:
                for k, v in self.files.items():
                    z.writestr(k, v)
                if path == self.original:
                    z.writestr('FlyingProbeTesting.json', json.dumps(self.probe))
        (self.board / 'CAM/CAM.json').write_text(json.dumps(
            dict(archive=self.cam.name, source=rc.sha(self.original), dfm=rc.sha(self.cam),
                 files=list(self.files), plated=1, nonplated=1)))

    def report(self):
        return rc.audit(self.board, self.cam, self.export)

    def test_valid_files_and_group_renaming(self):
        result = self.report()
        self.assertEqual(result['status'], 'consistent', result)
        self.assertFalse(result['historical']['rerun'])
        self.assertEqual(result['summary']['probe_export']['groups'], 3)

    def test_repeated_pin(self):
        with self.assertRaises(ValueError):
            rc.parse_tel(TEL.replace('B ; R1.2', 'B ; R2.1'))

    def test_net_swap_same_count_despite_old_drc(self):
        (self.board / 'Validation/pcb.tel').write_text(TEL.replace('R2.1', 'R2.2'), encoding='utf-8')
        result = self.report()
        self.assertEqual(result['status'], 'inconsistent')
        self.assertIn('pcb.tel R2.1', str(result['errors']))

    def test_dnp_in_smt(self):
        p = self.board / 'Procurement/SMT-parts.csv'
        p.write_text(p.read_text().replace('R1,', 'R2,'))
        self.assertIn('SMT-parts.csv R2', str(self.report()['errors']))

    def test_missing_source_and_missing_parts(self):
        self.original.unlink()
        (self.board / 'Import/Sample/Parts.csv').unlink()
        result = self.report()
        self.assertEqual(result['status'], 'incomplete')
        self.assertTrue(result['missing'])

    def test_native_changed(self):
        (self.board / 'board.eprj2').write_bytes(b'new version')
        self.assertIn('board.eprj2', str(self.report()['errors']))

    def test_flying_probe_short(self):
        self.probe['pins']['rows'][-1][-1] = 'NET_1'
        self.pack()
        self.assertIn('飞针网络端点组 R2.2', str(self.report()['errors']))

    def test_flying_probe_wrong_face(self):
        self.probe['components']['rows'][0][1] = 'T'
        self.pack()
        self.assertIn('R1 飞针板面', str(self.report()['errors']))

    def test_missing_layer_even_if_manifest_adjusted(self):
        del self.files['Gerber_InnerLayer1.G1']
        self.pack()
        self.assertIn('Gerber_InnerLayer1.G1', str(self.report()['errors']))

    def test_wrong_drill_type(self):
        self.files['Drill_NPTH_Through.DRL'] = self.files['Drill_PTH_Through.DRL']
        self.pack()
        self.assertIn('NPTH', str(self.report()['errors']))


if __name__ == '__main__':
    unittest.main()
