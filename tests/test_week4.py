"""Portable history checks plus model checks when Week 4 extras are installed."""

import unittest
from importlib.util import find_spec
from math import exp

import numpy as np
import pandas as pd

from scripts.check_week4 import validate
from scripts.chooser import Contract, european
from scripts.fetch_week4 import ROOT, events

D = ROOT / "deliverables/week_04"
EXTRAS = all(find_spec(x) is not None for x in ("QuantLib", "scipy"))
if EXTRAS:
    from scripts.heston_week4 import (
        Parameters,
        analytic,
        clock,
        curves,
        evaluate,
        fd,
        fit,
        model,
        payoff_samples,
        qdate,
        qe_paths,
        reference,
    )
    from scripts.run_week4 import CFG, metrics, screen


class PublicData(unittest.TestCase):
    def test_event_dates(self):
        d = events()
        self.assertEqual(len(d), 100)
        self.assertEqual((d.base.sum(), d.stress.sum(), d.jump.ge(0.10).sum()), (72, 10, 19))
        self.assertTrue(d.date.is_unique)
        c = pd.read_csv(D / "calendar.csv")
        self.assertEqual(c.quote_date.tolist(), d.date.dt.strftime("%Y-%m-%d").tolist())
        self.assertTrue((c.rate_date < c.quote_date).all())
        self.assertEqual((sum(c.raw > 0), c.raw.sum(), c.kept.sum()), (54, 6400, 905))

    def test_aggregate(self):
        pd.testing.assert_frame_equal(
            validate(D), pd.read_csv(D / "contrasts.csv"), atol=1e-9, rtol=1e-9
        )

    def test_whole_maturities_left_out(self):
        x = pd.read_csv(D / "mesh.csv")
        self.assertEqual(set(x[x.split == "test"].expiration), {"2027-06-17", "2027-12-17"})
        self.assertEqual(x.split.value_counts().to_dict(), {"fit": 63, "test": 32})
        self.assertTrue(x.groupby("expiration").split.nunique().eq(1).all())
        self.assertFalse({"bid", "ask", "mid"} & set(x))

    def test_batch_reproducibility(self):
        t = pd.read_csv(D / "timings.csv")
        self.assertTrue(t.verified.all())
        self.assertTrue(t.groupby("seed").price.nunique().eq(1).all())
        self.assertEqual(t.workers.value_counts().to_dict(), {1: 72, 2: 72, 4: 72})


@unittest.skipUnless(EXTRAS, "Install requirements-week4.txt for model tests")
class ModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.day = qdate(CFG["asof"])
        d = pd.read_csv(D / "parameters.csv").iloc[0].to_dict()
        cls.s, cls.r, cls.q, cls.vol = [d[k] for k in ["spot", "rate", "dividend", "sigma"]]
        cls.p = Parameters(**{k: d[k] for k in Parameters.__annotations__})
        cls.mk = curves(cls.day, cls.s, cls.r, cls.q)
        cls.m = model(cls.mk, cls.p)

    def test_bad_quotes(self):
        d = pd.DataFrame(
            dict(
                symbol="JPM",
                quote_date="2026-12-09",
                expiration="2027-06-17",
                spot=313.77,
                strike=[310, 312, 308, 315, 320, 325, 330, 335],
                volume=[1, 4, 5, 6, 7, 8, 0, 5],
                openInterest=[15] * 7 + [1],
                bid=[2, 1, 0, 8, 2, 1, 2, 3],
                ask=[2.1, 3, 1, 6, 2.1, 1.1, 2.1, 3.1],
                option_type=["put"] * 3 + ["call", "put", "call", "call", "call"],
            )
        )
        x, flow = screen(d, "chain")
        self.assertEqual(x.strike.tolist(), [310, 325])
        self.assertAlmostEqual(x.mid.iloc[0], 2.05)
        self.assertEqual(sum(f["removed"] for f in flow), 6)
        with self.assertRaises(ValueError):
            screen(pd.concat([d, d]), "chain")

    def test_metrics_by_hand(self):
        x = pd.DataFrame(
            dict(
                quote_date=["d", "d"],
                a=[1.0, 6.0],
                mid=[2.0, 4.0],
                spot=100,
                bid=[1.0, 3.0],
                ask=[3.0, 5.0],
            )
        )
        row = metrics(x, ["a"])[0]
        self.assertEqual((row["bias"], row["mae"], row["inside"]), (0.5, 1.5, 0.5))
        self.assertAlmostEqual(row["rmse"], np.sqrt(2.5))

    def test_fourier_vs_engine(self):
        x = pd.read_csv(D / "mesh.csv").iloc[::7]
        with clock(self.day):
            a = evaluate(x, self.mk, self.p, self.day)
            b = [
                analytic(self.m, self.s, t.strike, t.dte / 365, self.r, self.q, t.option_type)
                for t in x.itertuples()
            ]
        np.testing.assert_allclose(a, b, rtol=0, atol=1.0e-7)

    def test_static_endpoints(self):
        v = []
        for t in [0, 0.25, 0.5, 0.75, 1]:
            c = Contract(self.s, 310, self.r, self.q, self.vol, t, 1)
            v.append(reference(c, self.m))
        call, put = [analytic(self.m, self.s, 310, 1, self.r, self.q, k) for k in ("call", "put")]
        self.assertAlmostEqual(v[0], max(call, put), places=8)
        self.assertAlmostEqual(v[-1], call + put, places=8)
        self.assertTrue((np.diff(v) > 0).all())

    def test_lock_at_choice(self):
        c = Contract(100, 100, 0, 0, 0.2, 0.5, 1)
        x = np.array([[100, 100], [101, 99], [105, 95], [100, 100], [80, 120]])
        p, ratio = payoff_samples(x, c)
        self.assertEqual(ratio, 0.5)
        self.assertEqual(p.tolist(), [0, 0])
        x[-1] = [120, 80]
        self.assertEqual(payoff_samples(x, c)[0].tolist(), [20, 20])

    def test_qe_martingale_and_mc(self):
        x = qe_paths(self.s, self.r, self.q, self.p, 48, 30000, 4141)
        self.assertTrue(np.isfinite(x).all() and (x > 0).all())
        stock = x[-1] * exp(-self.r)
        self.assertLess(
            abs(stock.mean() - self.s * exp(-self.q)), 5 * stock.std() / np.sqrt(len(stock))
        )
        c = Contract(self.s, 310, self.r, self.q, self.vol, 0.5, 1)
        pv, _ = payoff_samples(x, c)
        self.assertLess(abs(pv.mean() - reference(c, self.m)), 5 * pv.std() / np.sqrt(len(pv)))

    def test_seed_and_high_variance_branch(self):
        args = (100, 0.03, 0.01, Parameters(0.01, 1, 0.02, 1.4, -0.6), 12, 500, 41)
        x = qe_paths(*args)
        self.assertTrue(np.isfinite(x).all())
        np.testing.assert_array_equal(x, qe_paths(*args))

    def test_synthetic_calibration(self):
        x = pd.read_csv(D / "mesh.csv").query("split=='fit'").iloc[::3].copy()
        with clock(self.day):
            x["mid"] = evaluate(x, self.mk, self.p, self.day)
            vol, p, attempts = fit(x, self.day, self.s, self.r, self.q)
            self.assertGreater(vol, 0)
            pred = evaluate(x, self.mk, p, self.day)
        np.testing.assert_allclose(x.mid, pred, atol=2.0e-5, rtol=0)
        self.assertEqual(len(attempts), 3)

    def test_cash_fd_no_exercise_loss(self):
        x = pd.read_csv(D / "mesh.csv").query("split=='test'").iloc[::8]
        # Zero discrete dividends: American value cannot be less than European.
        with clock(self.day):
            b, h = fd(x, self.day, self.s, self.r, 0, [], self.vol, self.p, 80)
            eu = evaluate(x, curves(self.day, self.s, self.r, 0), self.p, self.day)
            bs = [
                european(self.s, y.strike, y.dte / 365, self.r, 0, self.vol)[
                    int(y.option_type == "put")
                ]
                for y in x.itertuples()
            ]
        self.assertTrue((h >= eu - 0.035).all() and (b >= np.array(bs) - 0.035).all())

    def test_parameters_and_invalid_grid(self):
        with self.assertRaises(ValueError):
            Parameters(0.04, 1, 0.04, 0.2, -1)
        with self.assertRaises(ValueError):
            qe_paths(self.s, self.r, self.q, self.p, 11, 2, 7)


if __name__ == "__main__":
    unittest.main()
