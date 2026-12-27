import unittest
from pathlib import Path
import tempfile
from zipfile import ZipFile
import eda
import routes
import json
import review

def trace(points,net='CLK',layer=1):
    return dict(net=net,layer=layer,points=points,width=.2)
def example():
    return dict(tracks=[trace([[1,2],[2,2],[2,3]]),trace([[2,2],[3,2]]),
                        trace([[4,2.6],[1,2.6]],'DATA')],vias=[['CLK',2,2],['GND',2,3]])

class RoutingTests(unittest.TestCase):
    def test_counts_branches_and_reverse_parallel(self):
        r=routes.audit(example())
        self.assertEqual(r['nets']['CLK']['total_mm'],3)
        self.assertEqual(r['longest_parallel_segments'][0]['parallel_mm'],1)
        self.assertEqual(r['longest_parallel_segments'][0]['edge_gap_mm'],.4)
        self.assertFalse(r['return_screen'][0]['beyond_screen'])
        self.assertTrue(routes.audit(example(),via_mm=.5)['return_screen'][0]['beyond_screen'])

    def test_missing_ground_is_unknown(self):
        d=example()
        d['vias'].pop()
        r=routes.audit(d)
        self.assertIsNone(r['return_screen'][0]['beyond_screen'])
        self.assertEqual(routes.audit(d,focus=['USB'])['absent_focus'],['USB'])

    def test_no_false_cross_layer_parallel(self):
        d=example()
        d['tracks'][-1]['layer']=2
        self.assertFalse(routes.audit(d)['longest_parallel_segments'])

    def test_duplicate_and_delta(self):
        d=example()
        d['tracks'].append(trace([[2,2],[1,2]]))
        self.assertEqual(len(routes.audit(d)['duplicate_or_zero']),1)
        diff=routes.compare(routes.audit(d),routes.audit(example()))
        self.assertEqual(diff['changed']['CLK']['total_delta_mm'],1)

    def test_invalid_geometry(self):
        for w in [-1,0,float('inf'),float('nan'),True]:
            d=example()
            d['tracks'][0]['width']=w
            with self.assertRaises(ValueError): routes.audit(d)
        with self.assertRaises(ValueError): routes.audit(dict(example(),units='mil'))

    def test_real_pth_dialect(self):
        text=';TYPE=PLATED\nM48\nMETRIC,LZ,0000.00000\nT01C0.30000\n%\nG05\nG90\nT01\nX30.0Y-8.0\nM30'
        for bad in [text.replace('METRIC','INCH'),text.replace('0.30000','0.35000'),
                    text.replace('X30.0','X3000'),text.replace('M30','X30.0Y-8.0\nM30')]:
            with self.assertRaises(ValueError): routes.plated(bad)
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'a.zip'
            with ZipFile(path,'w') as z:z.writestr('Drill_PTH_Through.DRL',text)
            for frame,pt in [('eda-api-mm',(131.6,-84.2)),('revd6-front',(40.,8.))]:
                self.assertTrue(routes.pth_audit(path,frame,[('GND',pt)])['positions_match'])
                self.assertFalse(routes.pth_audit(path,frame,[('GND',(1,1))])['positions_match'])

    def test_generic_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            d=dict(example(),units='mm',frame='eda-api-mm',components=[{'ref':'J1','pads':[['1','CLK',2,2]]}],
                   source_sha256='a'*64)
            d['tracks'][-1]['net']='<script>alert(0)</script>'
            (root/'routes.json').write_text(json.dumps(d))
            (root/'checks.json').write_text(json.dumps(dict(pcb=dict(state='passed',totalCount=0,failedItems=0),sch=[])))
            tel='$PACKAGES\nX ! X ; J1\n$NETS\nCLK ; J1.1\n$END\n'
            for n in ['sch','pcb']:(root/(n+'.tel')).write_text(tel)
            out=review.check(root)
            self.assertTrue(out['netlist_match'])
            self.assertNotIn('<script>',review.render(out))
            (root/'pcb.tel').write_text(tel.replace('CLK','TX'))
            self.assertFalse(review.check(root)['netlist_match'])

    def test_excluded_primitives_reported_separately(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            d=dict(example(),units='mm',frame='eda-api-mm',holes=[.3,.3],
                   components=[dict(ref='J1',pads=[['1','CLK'],['2','GND'],['3','DATA']])])
            pcb=dict(state='passed',totalCount=0,failedItems=0,violations=[])
            (root/'checks.json').write_text(json.dumps(dict(pcb=pcb,sch=[])))
            tel='$PACKAGES\nX ! X ; J1\n$NETS\nCLK ; J1.1\nGND ; J1.2\nDATA ; J1.3\n$END\n'
            for n in ['sch','pcb']:(root/(n+'.tel')).write_text(tel)
            def run(**changes):
                (root/'routes.json').write_text(json.dumps(d|changes))
                out=review.check(root)
                self.assertEqual(out['problems'],[])
                return out
            baseline=run(noNet=0,arcs=0)
            for values,count in [({'noNet':3,'arcs':0},1),({'noNet':0,'arcs':2},1),
                                 ({'noNet':3,'arcs':2},2),({},2),({'noNet':False,'arcs':-1},2)]:
                out=run(**values)
                self.assertEqual(out['routes']['nets'],baseline['routes']['nets'])
                extra=set(out['unverified'])-set(baseline['unverified'])
                self.assertEqual(len(extra),count)
                for notice in extra:self.assertIn(notice,review.render(out))

    def test_contradictory_drc_and_snapshot(self):
        d=dict(example(),holes=[.29972,.29972],components=[dict(ref='J1',pads=[['1','CLK'],['2','GND'],['3','DATA']])])
        pcb=dict(state='passed',totalCount=0,failedItems=0,violations=[])
        tel=({'J1.1':'CLK','J1.2':'GND','J1.3':'DATA'},{'J1':'X'})
        self.assertEqual(review.verify_snapshot(d,pcb,tel,True),[])
        self.assertTrue(review.verify_snapshot(d,pcb|dict(violations=['fault']),tel,True))
        self.assertTrue(review.verify_snapshot(d|dict(holes=[.5,.29972]),pcb,tel,True))
        self.assertTrue(review.verify_snapshot(d|dict(holes=[]),pcb,tel,True))
        d['components'][0]['pads'][0][1]='DATA'
        self.assertTrue(review.verify_snapshot(d,pcb,tel,True))

    def test_optional_land_check_and_threshold(self):
        from test_land_screen import sample
        data,model=sample()
        data.update(tracks=[trace([[10,-20],[11.1,-20]],'A')],noNet=0,arcs=0)
        data['vias'].append(['A',12.1,-20])
        data['holes'].append(.19812)
        model['vias'].append(['A',12.1,20,.35,.2])
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            physical=root/'physical.json'
            (root/'routes.json').write_text(json.dumps(data))
            pcb=dict(state='passed',totalCount=0,failedItems=0,violations=[])
            (root/'checks.json').write_text(json.dumps(dict(pcb=pcb,sch=[])))
            for n in ['sch','pcb']:
                (root/(n+'.tel')).write_text('$PACKAGES\nX ! X ; U1\n$NETS\nA ; U1.1\n$END\n')
            bare=review.check(root)
            self.assertIsNone(bare['land_screen'])
            self.assertIsNone(bare['via_screen']['below_count'])
            self.assertFalse(bare['problems'])
            for invalid in [dict(min_gap_mm=.5),dict(gap_source='test'),
                            dict(min_gap_mm=-1,gap_source='test')]:
                with self.assertRaises(ValueError):review.check(root,**invalid)
            physical.write_text(json.dumps(model))
            r=review.check(root,physical_model=physical,min_gap_mm=.81,gap_source='<test>')
            self.assertEqual(len(r['problems']),1)
            self.assertEqual(r['via_screen']['below_count'],1)
            self.assertEqual(r['land_screen']['tangent_count'],1)
            self.assertEqual(r['land_screen']['sha256'],review.digest(physical))
            self.assertNotIn('<test>',review.render(r))
            self.assertIn('U1.1',review.render(r))
            model['vias'][0][0]='B'
            physical.write_text(json.dumps(model))
            bad=review.check(root,physical_model=physical)
            self.assertEqual(bad['land_screen']['status'],'unknown')
            self.assertIn(bad['land_screen']['reason'],review.render(bad))

class CopyTests(unittest.TestCase):
    def test_plan_checks(self):
        base=dict(components=[dict(pads=[[1,'CLK',0,0]])],source_sha256='f'*64)
        p=dict(status='candidate',source_sha256='f'*64,frame='eda-api-mm',tracks=[trace([[0,1],[0,2]])],vias=[])
        self.assertEqual(eda.proposal(p,base),p['tracks'])
        for mod in [dict(status='no_path'),dict(frame='revd6-front'),dict(vias=[1]),dict(source_sha256='d'*64),
                    dict(tracks=[trace([[0,0],[0,1]],'X')]),dict(tracks=[trace([[0,0],[0,0]])])]:
            with self.assertRaises(ValueError): eda.proposal(p|mod,base)

    def test_invoke_failure_closes_own_session(self):
        events=[]
        src=Path('mock.eprj2').resolve()
        def call(op,*args,**options):
            events.append(op)
            return {'mode':dict(mode='OFFLINE'),'open':dict(sessionId='t',path=str(src),headless=True),
                    'invoke':True,'session':dict(status='closed',sessionId='t')}[op]
        with self.assertRaises(ValueError):
            with eda.session(call,src): raise ValueError('abort')
        self.assertEqual(events,['mode','open','invoke','session'])

    def test_no_open_on_incorrect_mode_or_log(self):
        with self.assertRaises(ValueError):
            with eda.session(lambda *a:dict(mode='ONLINE'),None):self.fail()
        with tempfile.TemporaryDirectory() as folder:
            src=Path(folder)/'test.eprj2'
            src.write_bytes(b'baseline')
            with self.assertRaises(FileExistsError):eda.inspect(src,Path(folder),None)
            Path(str(src)+'-wal').touch()
            with self.assertRaises(ValueError):eda.inspect(src,Path(folder)/'new',None)
            self.assertEqual(src.read_bytes(),b'baseline')

if __name__=='__main__':
    unittest.main()
