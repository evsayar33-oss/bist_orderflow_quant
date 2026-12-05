import unittest

import pandas as pd

from data_integrity import validate_market_frame


class MarketFrameTests(unittest.TestCase):
    def test_missing_and_invalid_market_measurements_do_not_count_toward_coverage(self):
        base = {
            "open": 10, "high": 11, "low": 9, "close": 10, "change_pct": 0,
            "volume": 0, "value_traded": 0,
        }
        rows = [
            dict(base, ticker="VALID"),
            dict(base, ticker="BADVOLUME", volume=-1),
            dict(base, ticker="MISSINGVOLUME", volume=None),
            dict(base, ticker="INFVOLUME", volume=float("inf")),
            dict(base, ticker="BADTURNOVER", value_traded=float("inf")),
            dict(base, ticker="MISSINGTURNOVER", value_traded=None),
            dict(base, ticker=" "),
            dict(base, ticker=None),
        ]
        valid, summary = validate_market_frame(pd.DataFrame(rows), min_rows=2)
        self.assertEqual(valid["ticker"].tolist(), ["VALID"])
        self.assertEqual(summary["invalid_rows"], 7)
        self.assertFalse(summary["ok"])
