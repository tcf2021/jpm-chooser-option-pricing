from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
import pandas as pd

from scripts import prepare_week2 as w2


class WeekTwoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = w2.read_market(w2.ARCHIVE)
        cls.panel = w2.build()

    def test_expected_features_and_calendar(self):
        self.assertEqual(len(w2.FEATURES), len(set(w2.FEATURES)))
        self.assertGreaterEqual(len(w2.FEATURES), 10)
        self.assertEqual(len(self.panel), 1761)
        self.assertTrue(self.panel.index.is_unique)
        self.assertTrue(self.panel.index.is_monotonic_increasing)
        self.assertTrue(np.isfinite(self.panel[w2.FEATURES].dropna()).all().all())
        self.assertEqual(self.panel.rate_filled.sum(), 13)

    def test_rates_look_back_only_and_stop_after_three_gaps(self):
        sample = self.raw.iloc[:8].copy()
        sample["dgs1_raw_pct"] = [np.nan, 2, np.nan, np.nan, np.nan, np.nan, 8, 9]
        w2.market_features(sample)
        np.testing.assert_allclose(sample.rate_decimal, [np.nan, np.nan, .02, .02, .02, .02, np.nan, .08])
        self.assertEqual(sample.rate_filled.sum(), 3)

    def test_log_volatility_has_full_window(self):
        values = np.log(self.raw.adj_close.iloc[:21].to_numpy())
        self.assertTrue(self.panel.vol_20d.iloc[:20].isna().all())
        self.assertAlmostEqual(self.panel.vol_20d.iloc[20], np.std(np.diff(values), ddof=1) * np.sqrt(252))

    def test_prefix_does_not_use_future_rows(self):
        early = self.raw.iloc[:950].copy()
        w2.market_features(early)
        w2.dividend_features(early, w2.INPUTS / "dividends.csv")
        w2.news_features(early, w2.INPUTS / "news.csv")
        pd.testing.assert_frame_equal(self.panel.iloc[:950], early)

    def test_iqr_uses_prior_returns_and_retains_large_moves(self):
        moves = w2.read_series(w2.ARCHIVE.parent / "checks/large_close_moves.csv")
        self.assertTrue(self.panel.loc[moves.index, "iqr_flag"].eq(1).all())
        day = pd.Timestamp("2020-03-16")
        q1, q3 = self.panel.ret_1d.loc[:day].iloc[-253:-1].quantile([.25, .75])
        self.assertAlmostEqual(self.panel.at[day, "iqr_low"], q1 - 1.5 * (q3 - q1))
        self.assertEqual(self.raw.at[day, "close"], self.panel.at[day, "close"])

    def test_dividends_take_effect_on_ex_date(self):
        self.assertAlmostEqual(self.panel.at["2024-10-03", "dividend_usd"], 1.15)
        self.assertAlmostEqual(self.panel.at["2024-10-04", "div_growth_yoy"], 1.25 / 1.05 - 1)

    def test_news_after_weekend_and_duplicate_rejection(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "news.csv"
            rows = ["published_date,url,positive_hits,negative_hits", "2024-12-27,a,1,0", "2024-12-29,b,0,1"]
            path.write_text("\n".join(rows))
            df = self.raw.tail(3).copy()
            w2.news_features(df, path)
            self.assertEqual(df.news_count.tolist(), [0, 2, 0])
            self.assertTrue(pd.isna(df.news_sentiment.iloc[0]))
            self.assertAlmostEqual(df.news_sentiment.iloc[1], .5)
            path.write_text("\n".join(rows + [rows[-1]]))
            with self.assertRaisesRegex(ValueError, "duplicate"):
                w2.news_features(df, path)

    def test_repeated_writes_are_identical(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "features.csv"
            w2.save(self.panel, out)
            first = out.read_bytes()
            w2.save(w2.build(), out)
            self.assertEqual(first, out.read_bytes())
