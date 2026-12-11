"""Synthetic fixtures test legal information flow; never counted as results."""
import unittest

import numpy as np

from src.common import ecology_files
from src.sequence_data import background_for_issue, historical_eco, legal_target_windows
from src.sequence_models import compute_seasonal, known_target_context


class LeakageGuards(unittest.TestCase):
    def test_sealed_ecological_paths_are_not_globbed(self):
        for y in (2015,2016):
            with self.assertRaises(PermissionError):
                ecology_files(y)

    def test_t3_target_weather_and_qa_are_not_features(self):
        rng=np.random.default_rng(33)
        weather=rng.normal(size=(9,2,13))
        t=np.array([[4,5,6]]);g=np.array([0])
        before=known_target_context(weather,"T3",t,g)
        weather[4:7,0,:-3]=1e9
        np.testing.assert_equal(before,known_target_context(weather,"T3",t,g))
        self.assertTrue((before[:,:,:-3]==0).all())

    def test_target_and_future_changes_do_not_change_history(self):
        cal=np.column_stack([np.arange(8)*8,np.arange(8)*8+8,np.arange(8)*8+8,np.repeat(2014,8)])
        cal[2,1]=40  # cross-boundary EVI support: unavailable at the forecast origin
        y=np.arange(8*2*4,dtype=float).reshape(8,2,4)
        t=np.array([4]);j=np.array([1]);lags=np.array([3,2,1])
        a=historical_eco(y,cal,t,j,lags)
        y[4:]=np.nan
        y[2,:,0]=10000000
        b=historical_eco(y,cal,t,j,lags)
        for first,second in zip(a,b):
            np.testing.assert_equal(first,second)
        self.assertFalse(a[1][0,1,0])

    def test_changing_future_forest_identity_does_not_change_issue_features(self):
        a=np.ones((18,2,10),dtype=np.float32)
        t=np.array([4,11]);j=np.array([1,0])
        before=background_for_issue(a,t,j).copy()
        a[1:]=-1e8
        np.testing.assert_equal(before,background_for_issue(a,t,j))

    def test_no_future_target_baseline_years(self):
        years=np.repeat(np.arange(2003,2009),46)
        cal=np.column_stack([np.arange(len(years))]*3+[years])
        y=np.arange(len(years)*2*4.,dtype=float).reshape(-1,2,4)
        before=compute_seasonal(y,cal,np.array([0]),set(range(2003,2006)))
        y[years>=2006]=1000.
        y[:,1]=-1000.
        after=compute_seasonal(y,cal,np.array([0]),set(range(2003,2006)))
        np.testing.assert_equal(before,after)
        y[years==2005]=7.
        third=compute_seasonal(y,cal,np.array([0]),set(range(2003,2006)))
        np.testing.assert_equal(before[years==2005],third[years==2005])


if __name__=="__main__":
    unittest.main()
