import unittest
import land_screen


def sample(shape='RECT', width=2, height=2, x=11.1, y=20):
    rect = [10-width/2, 20-height/2, 10+width/2, 20+height/2]
    pad = dict(key='U1.1', ly=1, net='A', x=10, y=20, shape=shape, rect=rect,
               mask=[9,19,11.04,21])
    model = dict(origin='upper left, front view, right-down, mm',
                 pads=[pad], vias=[['A',x,y,.35,.2]])
    part = dict(ref='U1', layer=1, pads=[['1','A',10,-20]])
    scan = dict(frame='eda-api-mm', units='mm', components=[part],
                vias=[['A',x,-y]], holes=[.19812])
    return scan, model


class LandChecks(unittest.TestCase):
    def test_split_paste_windows_are_not_pad_nets(self):
        s,m=sample()
        self.assertEqual(land_screen.audit(s,m)['paste_status'],'unknown')
        m['paste']=[dict(key='U1.window1',ly=1,rect=[9,19,10,21]),
                    dict(key='U1.window2',ly=1,rect=[10.1,19,11,21])]
        r=land_screen.audit(s,m)
        self.assertEqual((r['paste_status'],r['paste_windows']),('parsed',2))
        hit,=r['paste_rect_candidates']
        self.assertEqual((hit['key'],hit['relation']),('U1.window2','tangent'))
        self.assertNotIn('pad_net',hit)
        m['paste'].append(dict(key='U1.window3',ly=2,rect=[2,1,1,1]))
        self.assertEqual(land_screen.audit(s,m)['paste_status'],'partial')

    def test_mask_box_priority_does_not_create_copper_contact(self):
        s,m=sample(shape='ELLIPSE',x=10.9,y=20.9)
        m['pads'].append(dict(m['pads'][0],key='U2.2',ly=2,net='B'))
        s['components'].append(dict(ref='U2',layer=2,pads=[['2','B',10,-20]]))
        r=land_screen.audit(s,m)
        self.assertEqual(r['contacts'],[])
        self.assertEqual([(h['mask_only'],h['net_mismatch']) for h in r['mask_rect_candidates']],
                         [(True,True),(True,False)])

    def test_tangency_exact_and_mask_overlap(self):
        r = land_screen.audit(*sample())
        self.assertEqual((r['affected_vias'],r['overlap_vias'],r['tangent_count']), (1,0,1))
        self.assertEqual(r['mask_status'],'complete')
        self.assertAlmostEqual(r['mask_rect_candidates'][0]['margin_mm'], -.04)
        self.assertEqual(r['min_annular_mm'], .075)
        self.assertEqual(land_screen.audit(*sample(x=11.100001))['contacts'], [])
        self.assertEqual(land_screen.audit(*sample(x=11.099999))['overlap_vias'],1)

    def test_edges_and_true_curves(self):
        for shape,w,h,x,y,count in [('ELLIPSE',2,2,10.9,20.9,0), ('OVAL',4,2,11.9,20.9,0),
                                    ('OVAL',2,4,11.1,20.5,1), ('OVAL',4,2,12.1,20,1),
                                    ('RECT',2,2,11.06,21.08,1), ('RECT',2,2,11.07,21.08,0)]:
            r = land_screen.audit(*sample(shape,w,h,x,y))
            self.assertEqual(r['affected_vias'],count)
            self.assertEqual(r['tangent_count'],count)

    def test_multiple_sides_and_signed_margin(self):
        s, m = sample(x=11)
        m['pads'].append(dict(m['pads'][0],key='U2.2',ly=2,net='B',mask=None))
        s['components'].append(dict(ref='U2',layer=2,pads=[['2','B',10,-20]]))
        r = land_screen.audit(s,m)
        self.assertEqual((len(r['contacts']),r['affected_vias']), (2,1))
        self.assertTrue(all(h['center_on_land'] for h in r['contacts']))
        self.assertEqual(r['contacts'][1]['pad_net'],'B')
        self.assertEqual(r['mask_status'],'partial')
        self.assertAlmostEqual(r['mask_rect_candidates'][0]['margin_mm'], -.14)
        del m['pads'][0]['mask']
        self.assertEqual(land_screen.audit(s,m)['mask_status'],'unknown')

    def test_same_pin_and_order_independence(self):
        s,m = sample(x=10)
        s['components'][0]['pads'].append(['1','A',13,-20])
        m['pads'].append(dict(m['pads'][0],x=13,rect=[12,19,14,21],mask=None))
        m['vias'].insert(0,['A',13,20,.35,.2])
        s['vias'].append(['A',13,-20])
        s['holes'].append(.2)
        r = land_screen.audit(s,m)
        self.assertEqual(r['affected_vias'],2)
        self.assertEqual(r['contacts'][0]['xy_mm'],[13,20])
        self.assertAlmostEqual(r['model_closest_gap_mm'],2.8)
        s['components'][0]['pads'][1][2]=10
        self.assertEqual(land_screen.audit(s,m)['status'],'unknown')

    def test_unknown_geometry_or_wrong_revision(self):
        s,m = sample()
        for change in [dict(frame='input-mm'),dict(holes=[.15]),dict(units='mil'),
                       dict(vias=[['B',11.1,-20]]),dict(vias=[['A',11.1,20]])]:
            self.assertEqual(land_screen.audit(s|change,m)['status'],'unknown')
        for change in [dict(ly=2),dict(net='ZZ'),dict(shape='X'),dict(x=float('nan')),
                       dict(key='U2.3'),dict(shape='ELLIPSE',rect=[8,19,12,21])]:
            result = land_screen.audit(s,dict(m,pads=[m['pads'][0]|change]))
            self.assertEqual(result['status'],'unknown')
            self.assertIsNone(result['affected_vias'])
        s['components'][0]['pads'][0][2] = 10.001271
        self.assertEqual(land_screen.audit(s,m)['status'],'unknown')


if __name__ == '__main__':
    unittest.main()
