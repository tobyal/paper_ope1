"""Closeout regressions for month boundaries and quiet composites."""
import unittest

import numpy as np

from completion_hydro import overlaps
from completion_placebo import all_pentads_quiet,phase_difference,slot_mask


class CloseoutChecks(unittest.TestCase):
    def test_month_overlap_uses_half_open_boundaries(self):
        start=np.array([28,31,20,25])
        end=np.array([36,34,30,31])
        np.testing.assert_equal(overlaps(start,end,31,60),[5,3,0,0])

    def test_quiet_interval_rejects_bad_pentad_only_in_window(self):
        bad=np.array([[False,True,False,False],[False,True,False,False]])
        prefix=np.pad(bad.cumsum(axis=1),((0,0),(1,0)))
        np.testing.assert_array_equal(all_pentads_quiet(prefix,[0,2],[3,4]),[False,True])

    def test_comparator_uses_only_target_composite_slots(self):
        pre=slot_mask(np.array([3]))
        dry=slot_mask(np.array([12]))
        values=np.zeros((1,46,2))
        values[0,0:2,1]=.001
        values[0,2:4,1]=.0006
        values[0,4:,1]=-500
        self.assertAlmostEqual(phase_difference(values,pre,dry).item(),-.4)


if __name__=="__main__":
    unittest.main()
