import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from scripts import collect_data as collector


class CollectorTests(unittest.TestCase):
    start = date(2024, 12, 30)
    end = date(2024, 12, 31)

    def test_yahoo_inclusive_end_and_unadjusted_prices(self):
        prices = pd.DataFrame([[10, 12, 9, 11, 10.5, 100]],
                              index=pd.to_datetime(["2024-12-31"]),
                              columns=["Open", "High", "Low", "Close", "Adj Close", "Volume"])
        with patch.object(collector.yf, "download", return_value=prices) as download:
            result = collector.yahoo(self.start, self.end)
        self.assertEqual(download.call_args.kwargs["end"], "2025-01-01")
        self.assertFalse(download.call_args.kwargs["auto_adjust"])
        self.assertEqual(result.iloc[0]["date"], self.end)
        self.assertEqual(result.iloc[0]["adj_close"], 10.5)

    def test_manifest_survives_failed_refresh(self):
        prices = pd.DataFrame({"date": [self.end], "close": [10.0]})
        macro = pd.DataFrame({"date": [self.start, self.end], "value": [None, 4.0]})
        with tempfile.TemporaryDirectory() as tmp, patch.object(collector, "yahoo", return_value=prices):
            folder = Path(tmp)
            with patch.object(collector, "fred", return_value=(macro, "test")):
                result = collector.collect(self.start, self.end, folder)
            self.assertEqual(list(result.valid), [1, 1, 1])
            self.assertTrue(all((folder / filename).is_file() for filename in result.path))
            stored = (folder / "manifest.csv").read_bytes()
            with patch.object(collector, "fred", side_effect=ValueError("test failure")):
                with self.assertRaises(ValueError):
                    collector.collect(self.start, self.end, folder)
            self.assertEqual((folder / "manifest.csv").read_bytes(), stored)

    def test_alpha_compares_matching_dates_and_plain_close(self):
        one = {"2025-01-02": {"4. close": "10.50"}, "2025-01-03": {"4. close":"11"}}
        with patch.dict("os.environ", {"ALPHA_VANTAGE_API_KEY":"fixture"}), patch.object(collector, "get") as req, patch.object(collector, "yahoo") as other:
            req.return_value.json.return_value = {"Time Series (Daily)":one}
            other.return_value = pd.DataFrame({"date":[date(2025,1,2)],"close":[10.50]})
            result = collector.alpha_check()
        self.assertEqual(list(result.difference_usd), [0.0])
