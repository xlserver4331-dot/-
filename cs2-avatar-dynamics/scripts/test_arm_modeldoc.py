"""Synthetic fixtures, no game files required."""
from copy import deepcopy
import math
import unittest

from arm_modeldoc import guide,euler,IDENTITY


def fixture():
    def joint(parent, t, world):
        return dict(parent=parent, world=world, axes=IDENTITY, t=t, q=[0,0,0,1])
    zero=[0,0,0]
    bones=dict(root=joint(None, zero, zero), upper=joint("root",zero,zero),
               fore=joint("upper",[0,2,0],[0,2,0]), palm=joint("fore",[0,3,0],[0,5,0]),
               nativeA=joint("root",zero,zero),nativeB=joint("nativeA",[0,2,0],[0,2,0]),
               nativeC=joint("nativeB",[0,3,0],[0,5,0]))
    arm=dict(upper="upper",lower="fore",wrist="palm",
             upper_driver="nativeA",lower_driver="nativeB",hand_driver="nativeC",
             seed_axes=IDENTITY,hand_axes=IDENTITY,upper_up=[0,0,1],lower_up=[0,0,1],
             iterations=3,offset=[1,0,0])
    return dict(bones=bones,arms=[arm],axis="+Y")


class Arm(unittest.TestCase):
    def test_projection_sequence(self):
        d=fixture()
        saved=deepcopy(d)
        v=guide(d)
        self.assertEqual(d,saved)
        arm=v["arms"]["upper"]
        self.assertEqual(arm["lengths"],[2,3])
        self.assertEqual(len(arm["helper_order"]),6)
        self.assertEqual(list(v["helpers"]),arm["helper_order"])
        self.assertEqual(v["helpers"]["upper_guide_b_0"]["world"],(1,5,0))
        text=arm["replace"]
        self.assertEqual(text["upper"].count("AnimConstraintAim"),6)
        self.assertIn("AnimConstraintOrient",text["palm"])
        self.assertIn('parent_bone = "nativeC"',text['fore'])
        self.assertNotIn('AnimConstraintPoint',str(text))

    def test_pole_and_independent_hand_goal(self):
        d=fixture()
        a=d["arms"][0]
        del a["seed_axes"]
        a["pole"]=[dict(driver="nativeA",weight=1,t=[1,2,3])]
        a["inputs"]=[dict(driver="nativeB",weight=.25,t=[0,3,1]),
                     dict(driver="nativeC",weight=.75,t=[0,0,1])]
        a["upper_twist_deg"]=15
        out=guide(d)
        u=out["arms"]["upper"]
        self.assertEqual(len(u["helper_order"]),8)
        self.assertEqual(out["helpers"]["upper_guide_b_2"]["parent"],"upper_guide_goal")
        self.assertEqual(out["helpers"]["upper_guide_b_2"]["t"],(0,0,0))
        self.assertIn("weight = 0.250000000",u["replace"]["upper"])
        self.assertIn("aim_offset = [15.000000000",u["replace"]["upper"])
        self.assertIn('parent_bone = "upper_guide_goal"',u["replace"]["fore"])
        self.assertEqual(u["replace"]["upper"].count("AnimConstraintPoint"),2)

    def test_axis_contract(self):
        d=fixture()
        d['bones']['fore'].update(t=[2,0,0],world=[2,0,0])
        d['bones']['palm'].update(world=[2,3,0])
        with self.assertRaisesRegex(ValueError,r'\+Y'):
            guide(d)
        d=fixture()
        d['bones']['upper']['axes']=[[1,0,0],[0,1,0],[0,0,-1]]
        with self.assertRaisesRegex(ValueError,'Reflected'):
            guide(d)

    def test_wrong_quaternion_order(self):
        d=fixture()
        d['bones']['upper']['q']=[1,0,0,0]
        with self.assertRaisesRegex(ValueError,'rest axes'):
            guide(d)
        d['bones']['upper']['q']=[0,0,0,2]
        with self.assertRaisesRegex(ValueError,'unit xyzw'):
            guide(d)

    def test_fail_feedback(self):
        d=fixture()
        for k in ["upper_driver","lower_driver","hand_driver"]:
            c=deepcopy(d)
            c["arms"][0][k]="palm"
            with self.assertRaisesRegex(ValueError,"Feedback"):
                guide(c)
        d["bones"]["nativeC"]["parent"]="fore"
        with self.assertRaisesRegex(ValueError,"Feedback"):
            guide(d)

    def test_invalid_manifests(self):
        for value in [dict(iterations=0),dict(iterations=3.5),dict(inputs=[]),
                      dict(lower_up=[0,0,0]),dict(upper_twist_deg=math.nan),
                      dict(pole=[]),dict(offset=[0,0,float("inf")]),
                      dict(inputs=[dict(driver="nativeB",weight=.8,t=[0,0,0])]),
                      dict(names={"back":'q"bad'})]:
            d=fixture()
            d["arms"][0].update(value)
            with self.assertRaises(ValueError):
                guide(d)
        d=fixture()
        d["bones"]["Upper_Guide_A_0"]=d["bones"]["root"]
        with self.assertRaisesRegex(ValueError,"in use"):
            guide(d)

    def test_euler_singularity(self):
        self.assertEqual(euler([[0,0,1],[0,1,0],[-1,0,0]]),(90,0,0))
        self.assertEqual(euler([[0,-1,0],[1,0,0],[0,0,1]]),(0,90,0))


if __name__=='__main__':
    unittest.main()
