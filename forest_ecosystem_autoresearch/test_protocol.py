import unittest

import numpy as np

from ecology import response_mask, recovery, baseline
from hydro import candidates, percentile_ranks, cvp_year, YEARS


class ProtocolTests(unittest.TestCase):
    def test_dry_run_no_anchor_reuse_and_gap(self):
        seq=[55,36,18,10,15,25,19,18,30,52,32,18,np.nan]
        e=list(candidates(np.array(seq)))
        self.assertEqual(e[0],(0,2,3,5,"accepted",True))
        self.assertEqual(e[1],(-1,6,7,8,"no_observed_above40_anchor",True))
        self.assertEqual(e[2],(9,11,11,12,"missing_pentad",False))

    def test_threshold_tie_and_first_local_minimum(self):
        seq=np.array([60,32,20,10,10,15,8,21,46,20,27])
        e=list(candidates(seq))
        self.assertEqual(e[0],(0,2,3,7,"accepted",True))
        self.assertEqual(e[1][4],"shorter_than_four_pentads")

    def test_midrank_independent_calendar_slot(self):
        matrix = np.arange(len(YEARS),dtype=float).repeat(73).reshape(1,-1)
        matrix[0,0]=1
        p=percentile_ranks(matrix,1981,2002)
        self.assertAlmostEqual(float(p[0,0]),100/22,places=5)
        self.assertAlmostEqual(float(p[0,1]),50/22,places=5)
        self.assertEqual(float(p[0,-1]),100)

    def test_cvp_never_uses_same_year(self):
        self.assertEqual(cvp_year(1991),1990)
        self.assertEqual(cvp_year(2005),2000)
        self.assertEqual(cvp_year(2006),2005)

    def test_composite_always_contained_even_if_observation_is_inside(self):
        s=np.array([0,8,16]); e=s+7
        result=response_mask(s,e,np.array([[4,12,18]]),np.array([[5,13,19]]),
                             np.array([[3]]),np.array([[23]]))
        self.assertEqual(result.tolist(),[[False,True,False]])

    def test_recovery_and_support_gap(self):
        x=np.array([[-.1,0,.2,0],[-.1,0,.2,0]])
        valid=np.array([[True,True,True,True],[True,False,True,True]])
        s=np.array([0,8,16,24])
        lo, hi, c, status=recovery(x,valid,s,s+7,np.array([0,0]),np.array([32,32]),
                                  np.array([False,False]),np.array([-1,-1]))
        self.assertEqual((lo[0],hi[0]),(0,15))
        self.assertEqual(c[1],7)
        self.assertEqual(status.tolist(),["two_consecutive_nonnegative","observation_gap"])

    def test_baseline_is_paired_leave_year_out(self):
        x=np.full((12,1,1,2),np.nan)
        x[:5,0,0,0]=np.arange(5)
        x[:5,0,0,1]=20+np.arange(5)
        x[5,0,0,0]=100
        center,n=baseline(x,2003,"median")
        self.assertEqual(n.item(),4)
        np.testing.assert_equal(center.flatten(),[2.5,22.5])


if __name__=="__main__":
    unittest.main()
