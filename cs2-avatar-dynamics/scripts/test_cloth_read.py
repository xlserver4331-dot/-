import unittest
from cloth_read import analyze


# Minimal synthetic scalar array layout. No exported asset data required.
RIG = """
m_CtrlName = [ "torso", "pin", "a", "b", ]
m_nNodeCount = 4
m_nStaticNodes = 2
m_nRotLockStaticNodes = 1
m_JiggleBones = []
m_NodeIntegrator = [
    {},{},
    { flAnimationForceAttraction = 0.2 flAnimationVertexAttraction = 0.3 flGravity = 1 },
    { flAnimationForceAttraction = 0.1 flAnimationVertexAttraction = 0.2 flGravity = 0 }
]
m_NodeInvMasses = [0,0,1,2]
m_NodeCollisionRadii = [0.2,0.15]
m_TreeCollisionMasks = [2,0]
m_LockToParent = [
    {nCtrlParent = 0 nCtrlChild = 1 vOffset = [1,0,0]},
    {nCtrlParent = 1 nCtrlChild = 2 vOffset = [0,1,0]},
    {nCtrlParent = 2 nCtrlChild = 3 vOffset = [0,0,1]}
]
m_Rods = [
    {nNode = [1,2] flMinDist = 1 flMaxDist = 1 flRelaxationFactor = 1},
    {nNode = [2,3] flMinDist = 1 flMaxDist = 1 flRelaxationFactor = 1}
]
m_AnimStrayRadii = [{nNode = [2,2] flMaxDist = 0.4}]
m_KelagerBends = [{nNode = [2,3,1] flHeight0 = 0.75}]
m_TaperedCapsuleRigids = [{vSphere = [[0,0,0,1],[1,0,0,0.9]] nNode = 0 nCollisionMask = 2}]
m_SphereRigids = []
m_Extra = 0
"""


class Chains(unittest.TestCase):
    def test_arrays(self):
        data = analyze(RIG, True)
        self.assertEqual(data['roots'],['pin'])
        self.assertEqual(data['rods']['b']['parent'],'a')
        self.assertEqual(data['rods']['a']['radius'],.2)
        self.assertEqual(data['rods']['a']['limit'],.4)
        self.assertEqual(data['rods']['b']['bend'],.75)
        self.assertEqual(data['guards'][0]['parent'],'torso')
        self.assertEqual(len(data['locks']),3)

    def test_returns(self):
        s=RIG.replace('Attraction = 0.1', 'Attraction = 0')
        self.assertEqual(analyze(s)['missing_return'],['b'])
        with self.assertRaises(ValueError):
            analyze(s,True)

    def test_reject_forged_or_mixed_layouts(self):
        for orig,broken in (
            ('vOffset = [0,0,1]', 'vOffset = [0,0,2]'),
            ('flMaxDist = 1', 'flMaxDist = 1.1'),
            ('nNode = [2,3]', 'nNode = [1,3]'),
            ('nCtrlParent = 0', 'nCtrlParent = 3'),
            ('m_JiggleBones = []','m_JiggleBones = [{nNode = 2}]'),
            ('nNode = 0 nCollisionMask','nNode = 2 nCollisionMask'),
            ('[0,0,1,2]','[0,0,1,0]'),
            ('[2,0]', '[-1,0]'),
            ('[0.2,0.15]', '[1e999,1]'),
            ('m_nStaticNodes = 2','m_nStaticNodes = 2\nm_nStaticNodes = 2'),
            ('"b"', '"a"'),
        ):
            with self.subTest(case=broken), self.assertRaises(ValueError):
                analyze(RIG.replace(orig,broken),True)


if __name__ == '__main__':
    unittest.main()
