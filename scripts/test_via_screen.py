import itertools
import json
import math
import random
import unittest
from via_screen import audit


def snapshot(vias, holes):
    return dict(units='mm', vias=vias, holes=holes)


class ViaTests(unittest.TestCase):
    def test_edge_gap_not_nearest_centres(self):
        data = snapshot([['A', 1, 0], ['B', .5, 0], ['B', 0, 0]], [.4, .2, .1])
        data['vias'][0][1] = 1.1
        result = audit(data)
        pair = result['closest']
        self.assertEqual((pair['a']['index'], pair['b']['index']), (0, 1))
        self.assertEqual(pair['a']['diameter_mm'], .4)
        self.assertEqual(pair['a']['xy_mm'], [1.1, 0])
        self.assertEqual((pair['center_mm'], pair['gap_mm']), (.6, .3))
        self.assertIsNone(result['below_count'])
        self.assertEqual(audit(data, .35)['below_count'], 1)
        self.assertEqual(audit(data, .35000001)['below_count'], 2)

    def test_exact_boundary_and_small_delta(self):
        data = snapshot([['P', 101.6, -76.2], ['P', 101.9, -75.8]], [.3, .3])
        self.assertEqual(audit(data, .2)['below_count'], 0)
        data['vias'][1][1] -= .000001
        r = audit(data, .2)
        self.assertEqual(r['below_count'], 1)
        self.assertLess(r['closest']['gap_mm'], .2)
        self.assertGreater(r['closest']['gap_mm'], .199999)

    def test_tangency_overlap_and_limited_examples(self):
        data = snapshot([['A', i/10, 1] for i in range(20)], [.2]*20)
        r = audit(data, 0)
        self.assertEqual(r['below_count'], 19)
        self.assertEqual(len(r['below_examples']), 10)
        self.assertEqual(r['below_examples'][0], r['closest'])
        self.assertEqual(r['closest']['gap_mm'], -.1)
        data['vias'][-1] = data['vias'][0]
        self.assertEqual(audit(data, 0)['closest']['gap_mm'], -.2)

    def test_missing_invalid_and_insufficient_inputs(self):
        for data in [snapshot([], []), snapshot([['X', 0, 0]], [.1])]:
            r = audit(data, .1)
            self.assertEqual((r['status'], r['closest'], r['below_count']), ('screened', None, 0))
        data = snapshot([['X', 0, 0]], [.1])
        for bad in [None, {}, dict(vias=[], units='mm'), data | dict(units='mil'),
                    data | dict(holes=[]), data | dict(vias=[['', 1, 1]]),
                    data | dict(vias=[['N', True, 1]]), data | dict(vias=[['N', '2', 0]])]:
            self.assertEqual(audit(bad)['status'], 'unknown')
        for bad in [-.1, math.inf, math.nan, True, '', 10**500]:
            for r in [audit(data, bad), audit(data | dict(holes=[bad]))]:
                self.assertEqual(r['status'], 'unknown')
                self.assertTrue(r['reason'])
                self.assertIsNone(r['below_count'])
                json.dumps(r, allow_nan=False)
        self.assertEqual(audit(data | dict(holes=[0]))['status'], 'unknown')

    def test_exact_pad_centres_partial_data_and_match_bound(self):
        data = snapshot([['GND', 0, 0], ['P', 1, 2]], [.2, .3])
        self.assertEqual(audit(data)['pad_status'], 'unknown')
        pads = [['5', 'GND', 1, 2], ['7', '', 1.000001, 2]]
        data['components'] = [dict(ref='U1', pads=pads)]
        r = audit(data)
        self.assertEqual((r['pad_status'], r['pad_count']), ('complete', 1))
        hit = r['pad_centers'][0]
        self.assertEqual((hit['via']['net'], hit['ref'], hit['pin'], hit['net']), ('P', 'U1', '5', 'GND'))
        pads.extend([[1, 'GND', 0, 0]]*40 + [['3', 'GND'], [1, 'GND', math.nan, 0]])
        r = audit(data)
        self.assertEqual((r['pad_status'], r['pad_count'], len(r['pad_centers'])), ('partial', 41, 30))
        self.assertEqual(r['status'], 'screened')

    def test_against_exhaustive_pairs(self):
        rng = random.Random(917)
        for width, height in [(4, 1), (1, 4), (0, 8)]:
            vias = [['CLK', rng.random()*width, rng.random()*height] for _ in range(50)]
            holes = [rng.uniform(.1, .5) for _ in vias]
            data = snapshot(vias, holes)
            pairs = sorted((math.dist(vias[i][1:], vias[j][1:]) - (holes[i]+holes[j])/2, i, j)
                           for i, j in itertools.combinations(range(len(vias)), 2))
            for limit in [None, 0, .2]:
                r = audit(data, limit)
                self.assertAlmostEqual(r['closest']['gap_mm'], pairs[0][0])
                if limit is not None:
                    expected = [(i,j) for gap,i,j in pairs if gap < limit]
                    self.assertEqual(r['below_count'], len(expected))
                    self.assertEqual([(p['a']['index'], p['b']['index']) for p in r['below_examples']],
                                     expected[:10])


if __name__ == '__main__':
    unittest.main()
