"""Regression checks for the held-out contrast and climatology."""
import unittest

import numpy as np
import pandas as pd

from confirmation_gpp import fit_reference, metrics
from confirmation_hydro import fixed_ranks
from confirmation_report import verdict


class ConfirmationChecks(unittest.TestCase):
    def test_held_year_and_2014_never_enter_excluded_reference(self):
        v=np.full((12,1,1,2),np.nan)
        v[:4,0,0]=[1.,2.]
        v[4,0,0]=[700.,900.]
        v[-1,0,0]=[800.,1000.]
        result=fit_reference(v,exclude_year=2007,no2014=True)
        np.testing.assert_array_equal(result[0,0],[1.,2.])
        result=fit_reference(v,exclude_year=2003,no2014=True)
        np.testing.assert_array_equal(result[0,0],[1.,2.])
        v[4,0,0,1]=np.nan
        self.assertTrue(np.isnan(fit_reference(v,2003,True)).all())

    def test_rank_uses_historical_values_only_and_counts_calendar_slot(self):
        data=np.zeros((1,40,73))
        data[:,22:]=10
        data[0,22,0]=0
        a=fixed_ranks(data)
        self.assertEqual(a[0,0],50)
        self.assertEqual(a[0,1],100)
        data[0,:4,0]=np.nan
        self.assertTrue(np.isnan(fixed_ranks(data)[0,0]))

    def test_diff_of_diffs_uses_same_slots_and_requires_both_phases(self):
        event=pd.DataFrame([dict(hydro_event_id="e",grid_id="g",region="r",block_2="b",
            block_4="b4",drought_type="FD",year=2017,dry_pentads=5,
            preceding_dry_overlaps_pre_window=False,pre_a=0,pre_b=16,dry_a=16,dry_b=32)])
        s=np.arange(46)*8
        a=np.zeros((2,1,46,2),np.float32)
        a[0,0,0:2,1]=.00002
        a[0,0,2:4,1]=-.00001
        raw=dict(values=a,start=s,end_gpp=s+7,end_evi=s+7,eligible=np.ones((1,2),bool),
                 evi_dates=np.zeros((2,1,46,2),int))
        c=np.zeros((1,46,2),np.float32)
        grid=pd.DataFrame({"grid_id":["g"]})
        point=metrics(event,grid,raw,c,0,"median").iloc[0]
        self.assertAlmostEqual(point.effect,-.03,places=6)
        self.assertEqual((point.pre_mask,point.dry_mask),(3,12))
        raw["values"][0,0,0,0]=np.nan
        blocked=metrics(event,grid,raw,c,0,"median").iloc[0]
        self.assertTrue(np.isnan(blocked.effect))
        self.assertEqual(blocked.pre_support,"insufficient_native_qa_or_time_support")

    def test_point_and_interval_magnitude_are_different_claims(self):
        self.assertIn("点估计达",verdict(-.014,-.022,-.004))
        self.assertIn("区间支持",verdict(-.020,-.028,-.012))
        self.assertIn("证据不确定",verdict(-.014,-.033,+.005))


if __name__=="__main__":
    unittest.main()
