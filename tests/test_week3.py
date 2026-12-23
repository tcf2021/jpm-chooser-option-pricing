"""Week 3 tests use only committed historical data. No API credentials needed."""
import math
import unittest
from dataclasses import replace

import numpy as np

from scripts.chooser import Contract, direction, european, payoff, quote
from scripts.run_week3 import (daily_prices, history_inputs, load_config, replay,
                               same_date_bridge, sensitivity)
from scripts.week3_validation import integrate, simulate


class PricingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg, cls.c = load_config()

    def test_paper_reference_parameters_and_replay(self):
        self.assertEqual(self.c, Contract(156.7, 150, .0015, .0233, .282, .5, 1))
        table = replay(self.c, self.cfg)
        self.assertEqual(len(table), 10)
        self.assertTrue(table.side_match.all())
        self.assertEqual(table.error_cents.abs().sum(), 0)
        self.assertEqual(table.calculated_payoff.eq(0).sum(), 3)

    def test_vanilla_known_price_and_parity(self):
        call, put = european(100, 100, 1, .05, 0, .2)
        self.assertAlmostEqual(call, 10.450583572186, places=10)
        self.assertAlmostEqual(put, 5.573526022257, places=10)
        for r, q in [(.01, .03), (-.01, .01), (.02, 0)]:
            call, put = european(155, 150, .5, r, q, .25)
            self.assertAlmostEqual(call - put, 155 * math.exp(-q*.5) - 150 * math.exp(-r*.5))

    def test_invalid_parameters(self):
        for name, bad in [("spot", 0), ("strike", -1), ("rate", math.nan),
                          ("sigma", -0.1), ("choice", 1.1), ("choice", -0.1),
                          ("maturity", 0), ("dividend", math.inf)]:
            with self.subTest(field=name), self.assertRaises(ValueError):
                replace(self.c, **{name: bad})
        with self.assertRaises(ValueError):
            direction(self.c, 150, "future")
        with self.assertRaises(ValueError):
            payoff(self.c, "other", 150)

    def test_choice_and_tie(self):
        c = self.c
        self.assertEqual(direction(c, 151, "paper"), "CALL")
        self.assertEqual(direction(c, 151), "PUT")
        self.assertEqual(direction(c, c.boundary), "CALL")
        call, put = european(c.boundary, c.strike, c.remaining, c.rate, c.dividend, c.sigma)
        self.assertAlmostEqual(call, put)
        self.assertEqual(direction(c, c.strike, "paper"), "CALL")
        for r, q in [(.06, .01), (.01, .06), (.02, .02)]:
            test = replace(c, rate=r, dividend=q)
            for s in [135., 149., 151., 173.]:
                call, put = european(s, c.strike, c.remaining, r, q, c.sigma)
                self.assertEqual(direction(test, s), "CALL" if call > put else "PUT")

    def test_no_reselection_at_maturity(self):
        self.assertEqual(payoff(self.c, direction(self.c, 160), 120), 0)
        self.assertEqual(payoff(self.c, direction(self.c, 140), 180), 0)
        self.assertEqual(payoff(self.c, "PUT", 110), 40)
        self.assertEqual(payoff(self.c, "CALL", 190), 40)

    def test_instant_choice_and_expiry(self):
        for s in [70., 150., 200.]:
            now = quote(replace(self.c, choice=0, spot=s))
            late = quote(replace(self.c, choice=self.c.maturity, spot=s))
            self.assertAlmostEqual(now["chooser"], max(now["call"], now["put"]))
            self.assertAlmostEqual(late["chooser"], late["call"] + late["put"])

    def test_deterministic_case(self):
        c = replace(self.c, sigma=0)
        expected = abs(c.spot * math.exp(-c.dividend * c.maturity)
                       - c.strike * math.exp(-c.rate * c.maturity))
        self.assertAlmostEqual(quote(c)["chooser"], expected)
        self.assertEqual(european(160, 150, 0, .02, 0, .2), (10, 0))

    def test_independent_integration(self):
        for c in [self.c, replace(self.c, rate=-.01, dividend=.002, choice=.15),
                  replace(self.c, choice=.9, sigma=.75, spot=103.)]:
            value = integrate(c)
            self.assertAlmostEqual(value["optimal"], quote(c)["chooser"], places=9)
            self.assertGreaterEqual(value["optimal"] + 1e-10, value["paper"])
        equal = integrate(replace(self.c, rate=.01, dividend=.01))
        self.assertAlmostEqual(equal["paper"], equal["optimal"])

    def test_seed_and_paired_statistics(self):
        rows = simulate(self.c, 61, [1000, 20000])
        self.assertEqual(rows, simulate(self.c, 61, [1000, 20000]))
        optimal, paper, gap = rows[-3:]
        self.assertAlmostEqual(optimal["estimate"] - paper["estimate"], gap["estimate"])
        self.assertLess(abs(optimal["estimate"] - quote(self.c)["chooser"]), 5 * optimal["se"])
        self.assertEqual(optimal["pairs"] * 2, optimal["paths"])
        self.assertGreater(optimal["decisions_differ"], 0)
        self.assertEqual(simulate(replace(self.c, rate=self.c.dividend), 61, [100])[-1]["se"], 0)

    def test_sensitivity_directions(self):
        data = sensitivity(self.c, self.cfg["sensitivity"])
        for key, sign_call, sign_put in [("sigma", 1, 1), ("strike", -1, 1),
                                         ("rate", 1, -1), ("dividend", -1, 1)]:
            group = data[data.parameter == key]
            self.assertTrue((np.diff(group.call) * sign_call > 0).all())
            self.assertTrue((np.diff(group.put) * sign_put > 0).all())


class HistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg, cls.c = load_config()
        cls.inputs = history_inputs(cls.c, cls.cfg)
        cls.frame = daily_prices(cls.inputs)

    def test_historical_inputs(self):
        d = self.frame
        self.assertEqual(len(d), 5103)
        self.assertTrue((d.groupby("date").window.nunique() == 3).all())
        self.assertTrue((d.rate_date < d.date).all())
        self.assertTrue((d.last_ex_date <= d.date).all())
        end = d.iloc[-1]
        self.assertAlmostEqual(end.cash4, 4.60)
        self.assertAlmostEqual(end.dividend, 4.60 / end.spot)
        self.assertAlmostEqual(end.rate, 2 * math.log1p(.0417 / 2))
        self.assertAlmostEqual(end.spot, 239.71, places=4)

    def test_bounds_and_replication_for_every_quote(self):
        frame = self.frame
        self.assertTrue(np.isfinite(frame.chooser).all())
        self.assertTrue((frame.chooser >= np.maximum(frame.call, frame.put) - 1e-10).all())
        self.assertTrue((frame.chooser <= frame.call + frame.put + 1e-10).all())
        np.testing.assert_allclose(frame.chooser, frame.call + frame.scaled_put, atol=1e-10, rtol=0)
        self.assertTrue((frame.flexibility >= 0).all())

    def test_same_day_annual_volatility(self):
        bridge = same_date_bridge(self.c, self.inputs, self.cfg)
        self.assertAlmostEqual(bridge.iloc[-1].sigma, .272589487026, places=9)
        self.assertAlmostEqual(bridge.change.sum(), bridge.chooser.iloc[-1] - bridge.chooser.iloc[0])
