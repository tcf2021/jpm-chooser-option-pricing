"""The tests avoid plotting and external requests, including in the Week 2 CI."""
import unittest
import numpy as np
import pandas as pd

from scripts.chooser import quote
from scripts.run_week3 import load_config
from scripts.compare_week3 import ARCHIVE, build, path_check


class ComparisonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.c = load_config()
        cls.out = build(pairs=20_000, repeat_pairs=300)
        cls.v = cls.out["t1"]

    def test_endpoints_and_six_month_price(self):
        q = quote(self.c)
        self.assertEqual(self.v.month.tolist(), list(range(13)))
        self.assertEqual(self.v.value[0], max(q["call"], q["put"]))
        self.assertAlmostEqual(self.v.value[12], q["call"] + q["put"])
        self.assertAlmostEqual(self.v.value[6], q["chooser"])

    def test_decision_rule_switch_and_gain(self):
        self.assertEqual(self.v.at_151[8], "PUT")
        self.assertEqual(self.v.at_151[9], "CALL")
        self.assertTrue((self.v.rule_gap >= -1e-10).all())
        self.assertTrue((self.v.value.diff()[1:] > 0).all())
        self.assertTrue((self.v.boundary.diff()[1:] < 0).all())

    def test_numerical_check_at_all_interior_dates(self):
        self.assertLess(self.v.abs_error.iloc[1:12].max(), 1e-9)
        self.assertTrue((abs(self.v.mc-self.v.value) < 5*self.v.mc_se).all())

    def test_common_path_differences_and_replicates(self):
        np.testing.assert_allclose(self.v.gap_mc, self.v.mc-self.v.mc[6], atol=1e-10)
        self.assertEqual(self.v.gap_mc_se[6], 0)
        self.assertTrue((self.out["t1_repeats"].groupby("month").seed.nunique() == 20).all())
        pd.testing.assert_frame_equal(path_check(self.c, 40), path_check(self.c, 40))

    def test_history_and_both_payoff_legs(self):
        daily = self.out["fig1_daily"]
        self.assertEqual((daily.date.iloc[0], daily.date.iloc[-1], len(daily)),
                         ("2020-01-02","2021-09-02",422))
        cf = self.out["fig2_payoffs"]
        np.testing.assert_allclose(cf.call - cf.put, cf.terminal-self.c.strike)
        self.assertEqual(cf.loc[cf.terminal == 150, ["call","put"]].sum().sum(), 0)

    def test_figure_range_and_anchor_conversion(self):
        df = self.out["fig3_6_curves"]
        self.assertEqual(len(df), 644)
        for i, (a,b) in enumerate([(1,1),(-1,1),(1,-1),(-1,1)], 3):
            sub = df.loc[df.figure == i]
            self.assertTrue((a*sub.call.diff()[1:] > 0).all())
            self.assertTrue((b*sub.put.diff()[1:] > 0).all())
        readings = self.out["readings"]
        self.assertEqual(len(readings),12)
        self.assertAlmostEqual(readings.loc[8,"read_call"], 28.6)
        self.assertTrue((readings.three_pixels > 0).all())

    def test_financials_and_pre_provision_identity(self):
        frame = pd.read_csv(ARCHIVE/"financials.csv", index_col="metric")
        self.assertEqual(frame.shape,(10,6))
        for year in (2018,2019,2020):
            jpm = frame[f"jpm_{year}"]
            np.testing.assert_allclose(frame[f"paper_{year}"], jpm)
            self.assertEqual(jpm.net_revenue-jpm.noninterest_expense,jpm.pre_provision_profit)


if __name__ == "__main__":
    unittest.main()
