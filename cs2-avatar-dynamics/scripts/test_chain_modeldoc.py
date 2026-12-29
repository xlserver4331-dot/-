import unittest
from chain_modeldoc import build, verify, gains
from test_cloth_read import RIG
from cloth_read import analyze


def fixture():
    return dict(reference_hz=60, chains=[dict(root="pin",links=[
        dict(child="a",length=1.,mass=1.,radius=.2,frequency_hz=1.5,zeta=.72,
             mask=2,angle_degrees=18.,gravity_z=.1,drag=.1,local_force=.5),
        dict(child="b",length=1.,mass=.5,radius=.15,frequency_hz=1.2,zeta=.64,
             mask=0,gravity_z=0.,drag=.1,local_force=.5)])],
        guards=[dict(name="guide",kind="capsule",parent="torso",mask=2,
                     points=[[0,0,0,1],[1,0,0,.9]])])


class Emitter(unittest.TestCase):
    def test_fragment(self):
        text, e=build(fixture())
        self.assertEqual(text.count("simulate = false"),1)
        self.assertEqual(text.count("simulate = true"),2)
        self.assertIn('root_bone = "pin"',text)
        self.assertIn('cloth_collision_layer1 = true',text)
        self.assertIn('joint_parent = "a"', text)
        self.assertAlmostEqual(e['rods']['a']['limit'],.31286893008)
        self.assertIsNone(e['rods']['b']['limit'])
        self.assertEqual(e['rods']['b']['inv_mass'],2)
        self.assertAlmostEqual(e['rods']['a']['gravity'],36)
        strength, _, force, velocity = gains(1.5,.72,60)
        self.assertAlmostEqual(strength**3, force)
        self.assertGreater(velocity,force)

    def test_failures(self):
        for update in [dict(child='pin'),dict(mask=16),dict(mask=True),
                       dict(radius=-.1),dict(zeta=0),dict(frequency_hz=31),
                       dict(angle_degrees=0),dict(mass=float('nan'))]:
            d = fixture()
            d['chains'][0]['links'][1].update(update)
            with self.subTest(update=update), self.assertRaises(ValueError):
                build(d)
        for update in [dict(parent='b'),dict(mask=0),dict(points=[[0,0,0,1]]),
                       dict(name='forbidden\nline')]:
            d = fixture()
            d['guards'][0].update(update)
            with self.assertRaises(ValueError):
                build(d)

    def test_compiled_differences(self):
        e=analyze(RIG,True)
        for r in e['rods'].values():
            r['has_bend']=r.pop('bend') is not None
        self.assertEqual(verify(e,RIG)['links'],2)
        for x,y in [('0.9','0.8'),('[2,0]','[3,0]'),('0.2','0.1'),('0.15','0.13')]:
            with self.assertRaises(ValueError):
                verify(e,RIG.replace(x,y))


if __name__ == '__main__':
    unittest.main()
