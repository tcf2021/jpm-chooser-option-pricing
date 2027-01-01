"""Panel tests. Every observation is the result of this run, not a stored PASS flag."""

import unittest
from importlib.util import find_spec
from types import SimpleNamespace

import numpy as np
import pandas as pd

EXTRAS = all(find_spec(x) is not None for x in ("QuantLib", "scipy"))
if EXTRAS:
    from scripts.fetch_panel import calendar
    from scripts.heston_week4 import clock, qdate, ql
    from scripts.panel_summary import audit, blocks, summarize
    from scripts.panel_week4 import KEY, PANEL, eligible, history, predict, score, split
    from scripts.run_week4 import screen


def surface():
    x = pd.DataFrame(
        [(d, k) for d in [14, 28, 56] for k in [94, 97, 100, 103, 106]],
        columns=["dte", "strike"],
    )
    x["quote_date"] = "2024-01-03"
    x["expiration"] = (
        pd.Timestamp("2024-01-03") + pd.to_timedelta(x.dte, unit="D")
    ).dt.strftime("%Y-%m-%d")
    x["option_type"] = np.where(x.strike < 100, "put", "call")
    return x.assign(
        symbol="JPM", spot=100.0, rate=0.04, dividend=0.02, bid=3.5, ask=4.5, mid=4.0
    )


def parameters(held="2024-01-31", date="2024-01-03"):
    return SimpleNamespace(
        held=held,
        fit_date=date,
        bound=False,
        n_train=10,
        n_hold=5,
        n_exp=2,
        status="ok",
        sigma=0.2,
        v0=0.04,
        kappa=2.0,
        theta=0.04,
        xi=0.4,
        rho=-0.6,
    )


@unittest.skipUnless(EXTRAS, "Install requirements-week4.txt")
class PanelTests(unittest.TestCase):
    def test_calendar(self):
        dates = calendar()
        self.assertEqual(len(dates), 258)
        self.assertEqual(dates, sorted(set(dates)))
        self.assertTrue((pd.to_datetime(dates).weekday == 2).all())
        self.observed = f"{len(dates)} 个周三，{dates[0]} 至 {dates[-1]}"

    def test_date_guard(self):
        x = surface()[KEY + ["bid", "ask", "symbol"]]
        with self.assertRaisesRegex(ValueError, "calendar") as caught:
            history(x.assign(quote_date="2024-01-04"))
        self.observed = str(caught.exception)

    def test_screen_endpoints(self):
        x = surface().iloc[:4].copy()
        x["expiration"] = (
            pd.Timestamp("2024-01-03") + pd.to_timedelta([13, 14, 60, 61], unit="D")
        ).strftime("%Y-%m-%d")
        x["strike"] = [94, 90, 110, 104]
        y, _ = screen(x, "history")
        self.assertEqual(y.dte.tolist(), [14, 60])
        self.assertEqual(y.strike.tolist(), [90, 110])
        self.observed = (
            "保留天数 " + str(y.dte.tolist()) + "，K=" + str(y.strike.tolist())
        )

    def test_spread_and_atm(self):
        x = surface().iloc[0:3].copy()
        x.loc[x.index[1], "ask"] = 4.51
        x = pd.concat([x, x.tail(1).assign(option_type="put")], ignore_index=True)
        y, _ = screen(x, "history")
        self.assertEqual(y.strike.tolist(), [94, 100])
        self.assertEqual(y.option_type.tolist(), ["put", "call"])
        self.assertTrue((y.rel_spread == 0.25).all())
        self.observed = f"保留 {y.strike.iloc[0]}P、{y.strike.iloc[1]}C，价差均为 25%"

    def test_fold_split(self):
        x = surface()
        seen = []
        for e in x.expiration.unique():
            a, b = split(x, e)
            self.assertTrue(eligible(a))
            self.assertEqual((len(a), len(b)), (10, 5))
            self.assertFalse(set(a.expiration) & set(b.expiration))
            seen.extend(b.index)
        self.assertEqual(sorted(seen), list(range(15)))
        self.observed = (
            f"{len(set(seen))} 条依次留出，重复 {len(seen) - len(set(seen))} 条"
        )

    def test_thin_training(self):
        x = surface()
        a, _ = split(x, "2024-01-31")
        one = x.assign(expiration="2024-01-17")
        vals = [eligible(r) for r in (a, a.iloc[:9], one)]
        self.assertEqual(vals, [True, False, False])
        self.observed = str(vals)

    def test_bad_split(self):
        x = surface()
        bad = [
            pd.concat([x, x.iloc[:1]]),
            pd.concat([x, x.iloc[:1].assign(quote_date="2024-01-10")]),
            x.iloc[:5],
        ]
        errors = []
        for y in bad:
            with self.assertRaises(ValueError) as ctx:
                split(y, "2024-01-31")
            errors.append(type(ctx.exception).__name__)
        self.observed = f"{len(errors)} 次 {errors[0]}"

    def test_quote_blind(self):
        _a, b = split(surface(), "2024-01-31")
        u = predict(b, parameters(), "weekly")
        v = predict(b.assign(mid=400.0, bid=350.0, ask=450.0), parameters(), "weekly")
        diff = np.abs(u[["bsm", "heston"]] - v[["bsm", "heston"]]).max().max()
        self.assertEqual(diff, 0.0)
        self.assertFalse(u.mid.equals(v.mid))
        self.observed = f"{len(u)} 份合约，两个模型价格最大变化 {diff:.2g}"

    def test_lag7(self):
        x = surface()
        p = parameters("all", "2023-12-27")
        got = predict(x, p, "lag7")
        self.assertTrue(np.isfinite(got.heston).all())
        failed = 0
        for d in ["2023-12-26", "2023-12-28", "2024-01-03", "2024-01-10"]:
            with self.assertRaisesRegex(ValueError, "seven days"):
                predict(x, parameters("all", d), "lag7")
            failed += 1
        self.observed = f"7 天输出 {len(got)} 个价格，拒绝 {failed} 个错误日期"

    def test_duplicate_fit(self):
        p = pd.DataFrame([vars(parameters())] * 2)
        with self.assertRaisesRegex(ValueError, "Duplicate fit") as ctx:
            score(surface(), p)
        self.observed = str(ctx.exception)

    def test_counts(self):
        x = surface().iloc[:2].copy()
        x = pd.concat(
            [x, x.iloc[[0]].assign(quote_date="2024-01-10")], ignore_index=True
        )
        r = summarize(x.assign(bsm=[3.0, 5.0, 4.0], heston=[4.0, 5.0, 6.0]))
        values = [int(r[n]) for n in ["days", "quotes", "contracts", "wins", "ties"]]
        self.assertEqual(values, [2, 3, 2, 1, 1])
        self.assertAlmostEqual(r["b_mae"], 2 / 3)
        self.assertAlmostEqual(r["h_mae"], 1)
        self.observed = f"{values}，MAE {r['b_mae']:.4f} / {r['h_mae']:.4f}"

    def test_blocks(self):
        lo, hi = blocks([0.25] * 4)
        self.assertEqual((lo, hi), (0.25, 0.25))
        with self.assertRaises(ValueError):
            blocks([0.25] * 3)
        a = blocks([1, 1, 2, 2, 3, 3, 4, 4])
        np.testing.assert_array_equal(a, blocks([1, 1, 2, 2, 3, 3, 4, 4]))
        self.observed = f"常数区间 [{lo}, {hi}]，3 日拒绝，重复结果 {a.tolist()}"

    def test_clock_reset(self):
        old = ql.Settings.instance().evaluationDate
        with (
            self.assertRaisesRegex(RuntimeError, "intentional"),
            clock(qdate("2024-01-03")),
        ):
            self.assertEqual(ql.Settings.instance().evaluationDate, qdate("2024-01-03"))
            raise RuntimeError("intentional")
        restored = old == ql.Settings.instance().evaluationDate
        self.assertTrue(restored)
        self.observed = "异常后估值日恢复=" + str(restored)

    def test_published_coverage(self):
        d = pd.read_csv(PANEL / "coverage.csv")
        self.assertEqual(d.quote_date.tolist(), calendar())
        self.assertTrue((d.raw >= d.kept).all())
        self.assertTrue((d.kept >= d.weekly).all())
        self.assertTrue((d.kept >= d.lag7).all())
        self.assertGreater((d.weekly > 0).sum(), 50)
        self.assertGreater((d.lag7 > 0).sum(), 50)
        self.assertGreater(d.weekly.sum(), 1000)
        self.assertGreater(d.lag7.sum(), 1000)
        self.observed = f"同日 {sum(d.weekly > 0)} 天 / {d.weekly.sum()} 条，跨周 {sum(d.lag7 > 0)} 天 / {d.lag7.sum()} 条"

    def test_public_replay(self):
        err = audit(PANEL)
        self.assertLessEqual(err, 1e-7)
        n = len(pd.read_csv(PANEL / "prices.csv"))
        self.observed = f"每模型 {n} 条复算，最大绝对差 {err:.3g} 美元"
