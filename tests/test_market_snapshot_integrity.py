"""Only valid, unique BIST EOD observations enter the existing strategy engine."""
import unittest
import numpy as np
import pandas as pd
from data_integrity import validate_market_frame


def candle(ticker, **updates):
    return dict(ticker=ticker, open=10., close=10., high=11., low=9., volume=1000.,
                value_traded=10000., change_pct=0., market_cap=1000000., sector="A",
                roe=3., pb=2., pe=11.) | updates


class SnapshotIntegrity(unittest.TestCase):
    def test_bad_volume_or_ticker_is_never_valid(self):
        rows = [candle("GOOD"), candle("NAN", volume=np.nan), candle("NEG", volume=-1),
                candle("INF", value_traded=np.inf), candle("MISS", value_traded=np.nan),
                candle("None"), candle("")]
        clean, summary = validate_market_frame(pd.DataFrame(rows), min_rows=1)
        self.assertEqual(list(clean.ticker), ["GOOD"])
        self.assertEqual(summary["invalid_rows"], 6)

    def test_conflicting_duplicates_are_not_selected_by_order(self):
        rows = [candle("DUP"), candle("DUP", close=10.5), candle("OK"), candle("OK")]
        for records in (rows, list(reversed(rows))):
            clean, summary = validate_market_frame(pd.DataFrame(records), min_rows=1)
            self.assertEqual(list(clean.ticker), ["OK"])
            self.assertEqual(summary["conflicting_tickers"], 1)

    def test_clean_snapshot_preserves_existing_data_and_thresholds(self):
        rows = [candle("A"), candle("B")]
        clean, summary = validate_market_frame(pd.DataFrame(rows), min_rows=2)
        self.assertTrue(summary["ok"])
        self.assertEqual(clean.to_dict("records"), rows)
        self.assertEqual(summary["invalid_rows"], 0)

if __name__ == "__main__":
    unittest.main()
