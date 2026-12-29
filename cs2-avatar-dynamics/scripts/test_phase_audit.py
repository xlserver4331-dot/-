import unittest
from phase_audit import compare


def fixture():
    rows=[]
    for i in range(6):
        a,b=20*i,50+5*i
        rows.append(dict(frame='frame'+str(i),stage='move' if i else 'rest',
                         measured=[[a+.2,10],[b-.2,0]],expected=[[a,10],[b,0]],reprojection=.1))
    return dict(series=[dict(frames=rows)])


class PhaseTests(unittest.TestCase):
    def run_check(self,doc):
        return compare(doc,10,1,.4,3)

    def test_motion(self):
        d=self.run_check(fixture())
        self.assertTrue(d['passed'])
        r=d['series'][0]
        self.assertEqual(r['matched_inner'],4)
        self.assertAlmostEqual(r['hands']['R']['rms_same_px'],.2)
        self.assertAlmostEqual(r['hands']['L']['rms_previous_px'],4.8)

    def test_phase_offset(self):
        d=fixture()
        rows=d['series'][0]['frames']
        for i in range(len(rows)-1,0,-1):
            rows[i]['measured'][1]=rows[i-1]['measured'][1]
        r=self.run_check(d)
        self.assertFalse(r['passed'])
        self.assertTrue(r['series'][0]['hands']['R']['passed'])
        self.assertFalse(r['series'][0]['hands']['L']['passed'])

    def test_stationary_false_positive(self):
        d=fixture()
        for r in d['series'][0]['frames']:
            r.update(expected=[[1,2],[3,4]],measured=[[1,2],[3,4]])
        self.assertFalse(self.run_check(d)['passed'])

    def test_distorted_and_repeated(self):
        d=fixture()
        rows=d['series'][0]['frames']
        rows[1]['reprojection']=2
        self.assertFalse(self.run_check(d)['passed'])
        rows[-1]['frame']=rows[0]['frame']
        with self.assertRaises(ValueError):
            self.run_check(d)

    def test_bad_pixels_and_bounds(self):
        d=fixture()
        with self.assertRaises(ValueError):
            compare(d,0,1,.4,3)
        d['series'][0]['frames'][0]['expected'][1][0]=float('nan')
        with self.assertRaises(ValueError):
            self.run_check(d)


if __name__=='__main__':
    unittest.main()
