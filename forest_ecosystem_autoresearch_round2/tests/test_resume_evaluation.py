"""Regression tests for common-target, analog, and cached-history evaluation."""

import unittest

import numpy as np
import pandas as pd
import torch

from src.common_transfer import AdditiveSplinePredictor, concat_pair
from src.history_resume import packed_history
from src.retrieval_opened import logical_neighbors
from src.sequence_baselines import fit_estimator
from src.stratified_score import classify, paired_interval_by_grid


class ResumeEvaluationTests(unittest.TestCase):
    def test_pair_does_not_fill_missing_observations(self):
        observations = np.asarray([[.12,.02,.20,.05],[np.nan,.01,.09,.02]])
        response = concat_pair(observations)
        np.testing.assert_allclose(response[:,4:], [[.08,.03],[np.nan,.01]], equal_nan=True)
        np.testing.assert_array_equal(response[:,:4], observations)

    def test_distance_order_and_support_against_direct_arithmetic(self):
        rng=np.random.default_rng(71)
        training=rng.normal(size=(137,9)).astype(np.float32)
        targets=rng.normal(size=(1033,9)).astype(np.float32)
        ix,v=logical_neighbors(training,targets,torch.device("cpu"))
        distance=np.sqrt(np.square(targets[:,None]-training).sum(axis=-1))
        expected=np.argsort(distance,axis=1)[:,:20]
        np.testing.assert_array_equal(ix,expected)
        np.testing.assert_allclose(v,np.take_along_axis(distance,expected,axis=1),atol=4e-6,rtol=0)

    def test_packed_history_preserves_batchwise_values(self):
        class Fixture:
            def batch(self, origins, device):
                x=torch.as_tensor(origins,device=device)
                return (x,x.square())
        origins=np.arange(20000,dtype=np.int64).reshape(-1,2)
        observed=packed_history(Fixture(),origins)
        subset=np.asarray([0,4095,4096,9999,655,875,9911])
        expected=Fixture().batch(origins[subset],torch.device("cpu"))
        for a,b in zip(observed,expected):
            torch.testing.assert_close(a[subset],b)

    def test_intervals_require_registered_stratum_support(self):
        grid=pd.DataFrame({"block_2":np.repeat(np.arange(12),10)})
        counts=np.arange(1,121)
        base=2*counts
        effect=(np.linspace(0,1,120)-.5)*counts
        error=base+effect
        n,nb,center,lo,hi=paired_interval_by_grid(error,counts,base,grid,2)
        self.assertEqual((n,nb),(120,12))
        self.assertAlmostEqual(center,0)
        self.assertLess(lo,0)
        self.assertGreater(hi,0)
        sparse=counts.copy()
        sparse[80:]=0
        _,_,_,lo,hi=paired_interval_by_grid(error,sparse,base,grid,2)
        self.assertTrue(np.isnan(lo) and np.isnan(hi))

    def test_exposure_class_separates_unknown_from_all_valid_bins(self):
        samples=np.asarray([np.nan,-10.,.01,6.,500.])
        observed=classify(samples,np.asarray([0.,2.,10.]))
        self.assertEqual(observed.tolist(),[0,1,2,3,4])

    def test_gam_linear_extrapolation_with_unused_constant_predictor(self):
        a=np.linspace(-3.,3.,71,dtype=np.float32)
        x=np.column_stack((a,np.ones_like(a),a**2))
        fitted=fit_estimator("gam6",x,np.sin(a),42)
        test=np.asarray([[-9.,1.,-3.],[-3.,0.,9.],[1.,2.,2.],[9.,.8,81.]],dtype=np.float32)
        expected=fitted.predict(test)
        observed=AdditiveSplinePredictor(fitted).predict(test)
        np.testing.assert_allclose(observed,expected,rtol=3e-5,atol=2e-5)


if __name__=="__main__":
    unittest.main()
