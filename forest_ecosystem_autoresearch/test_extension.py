"""Check grid weighting, recovery uncertainty and stricter event definition."""
import unittest

import numpy as np
import pandas as pd

from extension_analysis import bound_status,fit
from extension_definition import strict_flags


class ExtensionTests(unittest.TestCase):
    def test_intercept_weights_grids_equally(self):
        f=pd.DataFrame({"grid_id":["a","a","a","b"],"effect":[1.,1.,1.,3.]})
        _,_,b=fit(f,[],False)
        self.assertAlmostEqual(b[0],2.)

    def test_gap_never_recoded_as_no_recovery(self):
        f=pd.DataFrame({"eco_recovery_status":["observation_gap","two_consecutive_nonnegative",
           "48_day_window","repeat_drought"],"eco_recovery_upper_days_from_post_start":[np.nan,28.,np.nan,np.nan],
           "eco_recovery_lower_days_from_post_start":[np.nan,12.,np.nan,np.nan],
           "eco_censor_days_from_post_start":[12.,np.nan,42.,22.]})
        lo,hi=bound_status(f)
        self.assertEqual(lo.tolist(),[0,1,0,0])
        self.assertEqual(hi.tolist(),[1,1,0,1])

    def test_strict_definition_needs_sustained_rewetting_and_monotone_onset(self):
        p=np.array([[55,33,15,14,12,19,23,25],
                    [55,33,15,14,12,19,23,19],
                    [55,57,15,14,12,19,23,25]],dtype=float)
        f=pd.DataFrame({"onset_idx":[0,0,0],"dry_idx":[2,2,2],"stop_idx":[6,6,6]})
        np.testing.assert_equal(strict_flags(f,p,np.arange(3)),[True,False,False])


if __name__=="__main__":
    unittest.main()
