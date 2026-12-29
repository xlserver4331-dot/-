import math
import unittest
from grip_audit import audit, solve_two_bone


def frame(t=0):
    return dict(t=t, holding=True,
                weapon=dict(origin=[3, 0, 0], basis=[[1,0,0], [0,1,0], [0,0,1]]),
                shoulder=[0,0,0], elbow=[1,0,0], wrist=[1,1,0], goal=[1,1,0])


def doc(*frames):
    return dict(units="test", limits=dict(length_ratio=.001, contact=.05, slip=.01),
                streams=[dict(id="world/held/l", lengths=[1,1], frames=list(frames))])


class CheckGrip(unittest.TestCase):
    def test_clamped_target(self):
        for distance, gap in ((.5,.5), (2,0), (4,1)):
            p = solve_two_bone([0,0,0], [distance,0,0], [0,1,0], [2,1])
            self.assertAlmostEqual(p['residual'],gap)
            self.assertAlmostEqual(math.dist([0,0,0], p['elbow']),2)
            self.assertAlmostEqual(math.dist(p['wrist'], p['elbow']),1)
        with self.assertRaises(ValueError):
            solve_two_bone([0,0,0],[1,0,0],[2,0,0],[1,1])

    def test_rigid_motion_in_weapon_space(self):
        a,b = frame(),frame(1)
        b.update(weapon=dict(origin=[4,3,0],basis=[[0,-1,0],[1,0,0],[0,0,1]]),
                 shoulder=[4,0,0],elbow=[4,1,0],wrist=[3,1,0],goal=[3,1,0])
        r=audit(doc(a,b))
        self.assertTrue(r['passed'])
        self.assertEqual(r['streams']['world/held/l']['peaks']['wrist_travel']['value'],0)

    def test_release(self):
        a,b,c=frame(),frame(1),frame(2)
        b.update(holding=False, goal=None, weapon=None)
        c['goal'][0]+=.02
        self.assertFalse(audit(doc(a,c))['passed'])
        self.assertTrue(audit(doc(a,b,c))['passed'])
        b['wrist'][1] = 2
        self.assertFalse(audit(doc(a,b,c))['passed'])

    def test_orientation(self):
        f=frame()
        axes=f['weapon']['basis']
        f.update(wrist_axes=axes,goal_axes=[[0,-1,0],[1,0,0],[0,0,1]])
        d=doc(f)
        d['limits']['angle_deg']=2
        r=audit(d)
        self.assertFalse(r['passed'])
        self.assertAlmostEqual(r['streams']['world/held/l']['peaks']['angle_deg']['value'],90)
        f['goal_axes']=axes
        self.assertTrue(audit(d)['passed'])

    def test_no_silent_skips(self):
        for patch in [dict(shoulder=[0,1,float('nan')]),dict(holding=0),dict(holding=False),
                      dict(weapon=dict(origin=[0]*3,basis=[[1,0,0],[0,1,0],[0,0,-1]]))]:
            with self.assertRaises(ValueError):
                audit(doc(dict(frame(),**patch)))
        with self.assertRaises(ValueError):
            audit(doc(frame(),frame()))


if __name__ == '__main__':
    unittest.main()
