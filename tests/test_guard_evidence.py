"""Hardened, offline H083-style evidence gates adapted to BIST long-horizon cohorts.

Run: python -m unittest discover -s tests -p test_guard_evidence.py -v
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd

import health
from meta_engine import plan_tranche
from portfolio import new_portfolio
from safety_orders import enforce_pending_gate


class MonthlySourceCoverageTests(unittest.TestCase):
    def test_partial_latest_row_uses_prior_common_session(self):
        from main import common_factor_date, factor_source_coverage
        import config as C
        days = pd.bdate_range("2025-10-30", periods=282)
        today = days[-1]
        universe = [f"X{i:03d}" for i in range(C.MIN_CROSS_SECTION + 5)]
        full = pd.DataFrame({"open": 10., "close": 10., "volume": 100.}, index=days)
        hist = {t: full.iloc[:-1].copy() for t in universe}
        hist[universe[0]] = full.copy()  # provider's isolated early/partial row
        factor_date = common_factor_date(hist, universe, today)
        self.assertEqual(factor_date, days[-2])
        audit = factor_source_coverage(hist, universe, today, factor_date)
        self.assertEqual(sum(v == "FACTOR_WINDOW_READY" for v in audit.values()), len(universe))

    def test_common_date_prefers_broad_factor_ready_cohort_over_short_series(self):
        from main import common_factor_date, factor_source_coverage
        import config as C
        days=pd.bdate_range("2025-10-30",periods=282)
        full=pd.DataFrame({"open":10.,"close":10.,"volume":100.},index=days)
        seasoned=[f"L{i:03d}" for i in range(C.MIN_CROSS_SECTION+10)]
        recent=[f"S{i:03d}" for i in range(C.MIN_CROSS_SECTION+20)]
        hist={t:full.iloc[:-1].copy() for t in seasoned}
        hist.update({t:full.iloc[-10:].copy() for t in recent})
        self.assertEqual(common_factor_date(hist,seasoned+recent,days[-1]),days[-2])
        coverage=factor_source_coverage(hist,seasoned+recent,days[-1])
        self.assertEqual(sum(v=="FACTOR_WINDOW_READY" for v in coverage.values()),len(seasoned))

    def test_common_factor_date_rejects_stale_cross_section(self):
        from main import common_factor_date
        import config as C
        days = pd.bdate_range("2025-10-27", periods=283)
        universe = [f"X{i:03d}" for i in range(C.MIN_CROSS_SECTION)]
        bars = pd.DataFrame({"open": 10., "close": 10., "volume": 100.}, index=days[:-2])
        self.assertIsNone(common_factor_date({t: bars for t in universe}, universe, days[-1]))

    def test_bounded_history_retry_without_synthetic_or_spliced_prices(self):
        from main import recover_monthly_history
        import config as C
        days=pd.bdate_range("2025-01-01",periods=280)
        day=days[-1]
        full=pd.DataFrame({"open":np.arange(280)+10.,"close":np.arange(280)+10.,"volume":100.},index=days)
        universe=[f"X{i:03d}" for i in range(100)]
        hist={universe[0]:full.copy(),universe[1]:full.iloc[:-1].copy()}
        state={}
        calls=[]
        def loader(symbols,start,**kw):
            calls.append(symbols)
            self.assertEqual(kw["batch_size"],8)
            self.assertFalse(kw["threaded"])
            return {universe[1]:full.copy()} if universe[1] in symbols else {}
        audit=recover_monthly_history(hist,universe,day,"2025-01-01",state,loader)
        self.assertEqual(audit["recovered_factor_windows"],1)
        self.assertLessEqual(len(calls[0]),48)
        self.assertEqual(audit["after"]["FACTOR_WINDOW_READY"],2)
        recover_monthly_history(hist,universe,day,"2025-01-01",state,loader)
        self.assertNotEqual(calls[0],calls[1])
        pd.testing.assert_frame_equal(hist[universe[0]],full)
        self.assertNotIn(universe[-1],hist)

    def test_single_yahoo_recovery_requires_exact_session_and_overlap(self):
        from unittest.mock import patch
        from market_data import recover_single_completed_history
        days=pd.bdate_range("2025-01-01",periods=280)
        raw=pd.DataFrame({"Open":10.,"High":11.,"Low":9.,"Close":10.,"Volume":100.},index=days)
        previous=raw.rename(columns=str.lower).iloc[:-1]
        with patch("yfinance.Ticker") as factory:
            history=factory.return_value.history
            history.return_value=raw
            recovered=recover_single_completed_history("AAA","2025-01-01",days[-1],previous)
            self.assertEqual(len(recovered),len(raw))
            factory.assert_called_with("AAA.IS")
            self.assertTrue(history.call_args.kwargs["auto_adjust"])
            history.return_value=raw.iloc[:-1]
            with self.assertRaisesRegex(ValueError,"EXACT_SESSION_MISSING"):
                recover_single_completed_history("AAA","2025-01-01",days[-1],previous)
            history.return_value=raw.assign(Close=10.5)
            with self.assertRaisesRegex(ValueError,"OVERLAP_CONFLICT"):
                recover_single_completed_history("AAA","2025-01-01",days[-1],previous)

    def test_single_recovery_is_bounded_and_does_not_replace_on_error(self):
        from main import recover_monthly_history
        days=pd.bdate_range("2025-01-01",periods=280)
        full=pd.DataFrame({"open":10.,"close":10.,"volume":100.},index=days)
        universe=[f"X{i:03d}" for i in range(100)]
        hist={universe[0]:full.iloc[:-2].copy()}
        calls=[]
        def single(ticker,start,today,previous):
            calls.append(ticker)
            if ticker==universe[1]:return full
            raise ValueError("SINGLE_SOURCE_OVERLAP_CONFLICT")
        audit=recover_monthly_history(hist,universe,days[-1],"2025-01-01",{},lambda *a,**kw:{},single)
        self.assertEqual(len(calls),8)
        self.assertEqual(audit["single_symbol_recovery"][universe[0]],"SINGLE_SOURCE_OVERLAP_CONFLICT")
        self.assertEqual(audit["single_symbol_recovery"][universe[1]],"SOURCE_NATIVE_WHOLE_SERIES_RECOVERED")
        pd.testing.assert_frame_equal(hist[universe[0]],full.iloc[:-2])
        self.assertEqual(audit["recovered_factor_windows"],1)

    def test_native_download_limits_concurrent_requests(self):
        from unittest.mock import patch
        from market_data import download_history
        with patch("yfinance.download",return_value=pd.DataFrame()) as loader:
            self.assertEqual(download_history(["AAA","BBB"],"2025-01-01"),{})
            self.assertEqual(loader.call_args.kwargs["threads"],4)
            self.assertEqual(loader.call_args.kwargs["auto_adjust"],True)

    def test_flat_multi_symbol_response_cannot_duplicate_one_stock(self):
        from unittest.mock import patch
        from market_data import download_history
        d=pd.bdate_range("2025-01-01",periods=100)
        raw=pd.DataFrame({"Open":10.,"High":11.,"Low":9.,"Close":10.,"Volume":100.},index=d)
        with patch("yfinance.download",return_value=raw),patch("market_data.time.sleep"):
            self.assertEqual(download_history(["AAA","BBB"],"2025-01-01"),{})
            self.assertEqual(list(download_history(["AAA"],"2025-01-01")),["AAA"])

    def test_sparse_current_universe_does_not_consume_month(self):
        from unittest.mock import patch
        from main import monthly_review
        import config as C
        day = pd.Timestamp("2026-11-02")
        state = {"portfolio": new_portfolio(day), "model": {}}
        original_month = state["portfolio"].get("last_rebalance_month")
        snap = pd.DataFrame({"ticker": ["AAA", "BBB"], "value_traded": [2, 1]})
        old = pd.DataFrame({"ticker": [f"OLD{i}" for i in range(C.MIN_CROSS_SECTION)],
                            "tarih": day - pd.Timedelta(days=60), "fwd_ret": np.nan})
        bars = pd.DataFrame({"open": [1.], "close": [1.], "volume": [1.]}, index=[day])
        history = {t: bars for t in old["ticker"]}
        history.update({t: bars for t in snap["ticker"]})
        scored = pd.DataFrame({"ticker": ["AAA", "BBB"]})
        with patch("main.load_monthly_snapshots", return_value=old), \
             patch("main.resolve_labels", return_value=old), patch("main.run_learning"), \
             patch("main.calibrate"), patch("main.ic_stats"), \
             patch("main.price_factors_at", return_value=scored), \
             patch("main.score_universe", return_value=(scored, {"n_scored": 2})), \
             patch("main.plan_tranche") as plan, patch("main.save_monthly_snapshots") as save:
            review, picks = monthly_review(state, {}, snap, day, None, None, {}, {},
                                           lambda *args: history)
        self.assertEqual(review["status"], "INSUFFICIENT_CURRENT_CROSS_SECTION")
        self.assertEqual(review["n_scored"], 2)
        self.assertEqual(picks, [])
        self.assertEqual(state["portfolio"].get("last_rebalance_month"), original_month)
        plan.assert_not_called()
        save.assert_not_called()


class GuardParityTests(unittest.TestCase):
    @staticmethod
    def portfolio():
        pf = new_portfolio("2026-09-01")
        pf["positions"]["OLD"] = {"value": 0.6, "entry_date": "2026-09-02", "level": 0.9}
        pf["cash"] = 0.4
        pf["nav"] = 1.0
        pf["cohorts"] = [{"month": "2026-09", "tickers": ["OLD"], "w": {"OLD": 1.0}}]
        return pf

    def test_safe_blocks_new_buys_without_forced_sale(self):
        pf = self.portfolio()
        before = list(pf["cohorts"])
        orders, status = plan_tranche(
            pf, pd.DataFrame(), {"autonomy_guard": {"mode": "SAFE", "block_new_entries": True,
                                                     "reason": "OPS_DATA_QUALITY"}},
            pd.Timestamp("2026-10-02"))
        self.assertEqual(orders, [])
        self.assertTrue(status["blocked"])
        self.assertEqual(status["holds"], ["OLD"])
        self.assertEqual(pf["cohorts"], before)

    def test_zero_exposure_queues_exits_and_no_ghost_cohort(self):
        pf = self.portfolio()
        orders, status = plan_tranche(
            pf, pd.DataFrame(), {"risk_exposure": 0.0}, pd.Timestamp("2026-10-02"))
        self.assertEqual(len(orders), 1)
        self.assertEqual(orders[0]["action"], "SELL")
        self.assertEqual(orders[0]["reason"], "RISK_EXPOSURE_ZERO")
        self.assertEqual(status["buys"], [])
        self.assertEqual(pf["cohorts"], [])

    def test_zero_exposure_wins_even_when_guard_is_safe(self):
        pf = self.portfolio()
        orders, _ = plan_tranche(
            pf, pd.DataFrame(), {"risk_exposure": 0, "autonomy_guard": {
                "mode": "SAFE", "block_new_entries": True}}, pd.Timestamp("2026-10-02"))
        self.assertEqual([o["action"] for o in orders], ["SELL"])

    def test_nonfinite_exposure_fails_closed(self):
        pf = self.portfolio()
        orders, status = plan_tranche(
            pf, pd.DataFrame(), {"risk_exposure": float("nan")}, pd.Timestamp("2026-10-02"))
        self.assertEqual(orders, [])
        self.assertEqual(status["block_reason"], "INVALID_RISK_EXPOSURE")
        self.assertIn("OLD", pf["positions"])


class PendingOrderSafetyTests(unittest.TestCase):
    def test_safe_cancels_old_buys_and_increasing_rebalances(self):
        pf = GuardParityTests.portfolio()
        pf["pending"] = [
            {"ticker": "NEW", "action": "BUY", "target_w": 0.1},
            {"ticker": "OLD", "action": "REBAL", "target_w": 0.8},
            {"ticker": "OLD", "action": "REBAL", "target_w": 0.4},
            {"ticker": "RISK", "action": "SELL", "target_w": 0.0},
        ]
        canceled = enforce_pending_gate(pf, {"mode": "SAFE"})
        self.assertEqual(canceled, 2)
        self.assertEqual([o["action"] for o in pf["pending"]], ["REBAL", "SELL"])
        self.assertEqual(pf["pending"][0]["target_w"], 0.4)

    def test_normal_mode_retains_existing_pending(self):
        pf = GuardParityTests.portfolio()
        pf["pending"] = [{"ticker": "NEW", "action": "BUY", "target_w": 0.1}]
        self.assertEqual(enforce_pending_gate(pf, {"mode": "NORMAL",
                                                    "block_new_entries": False}), 0)
        self.assertEqual(len(pf["pending"]), 1)

    def test_explicit_block_overrides_normal_label(self):
        pf = GuardParityTests.portfolio()
        pf["pending"] = [{"ticker": "NEW", "action": "BUY", "target_w": 0.1}]
        self.assertEqual(enforce_pending_gate(pf, {"mode": "NORMAL",
                                                    "block_new_entries": True}), 1)
        self.assertEqual(pf["pending"], [])


class EvidenceTests(unittest.TestCase):
    @staticmethod
    def frames():
        idx = pd.bdate_range("2020-01-01", periods=850)
        bt = pd.DataFrame({"tarih": idx, "nav": np.linspace(1, 2, len(idx)),
                           "xu100": np.linspace(100, 150, len(idx))})
        ld = pd.bdate_range("2026-08-03", periods=55)
        live = pd.DataFrame({"tarih": ld, "nav": np.linspace(1, 0.90, len(ld)),
                             "xu100": np.linspace(100, 95, len(ld))})
        return live, bt

    def test_descriptive_percentile_includes_sample_and_bias_disclaimer(self):
        live, bt = self.frames()
        res = health.live_vs_test(live, bt)
        self.assertEqual(res["status"], "OK")
        self.assertGreater(res["n_overlapping_windows"], 50)
        self.assertGreater(res["n_nonoverlapping_approx"], 0)
        self.assertEqual(res["comparison_basis"], "BIST100_EXCESS_SAME_AGE_DESCRIPTIVE")
        self.assertIn("surviving", res["bias_notice"])

    def test_missing_live_benchmark_endpoint_never_backfills_from_future(self):
        live, bt = self.frames()
        live.loc[0, "xu100"] = np.nan
        res = health.live_vs_test(live, bt)
        self.assertEqual(res["status"], "WAIT")
        self.assertEqual(res["reason"], "MISSING_LIVE_BENCHMARK_ENDPOINT")

    def test_tiny_live_win_rate_is_not_validated(self):
        state = {
            "data_quality": {"rows": 320}, "inflation": {"status": "OK", "source": "test"},
            "last_eod_date": "2026-11-13",
            "portfolio": {"pending": [], "last_rebalance_month": "2026-11"},
            "autonomy_guard": {"self_test": {"passed": True}},
            "performance": {"lots": {"closed_lots": 1, "hit_nominal_pct": 0.0,
                                      "exit_mix": {"NOT_SELECTED": 1}}},
            "model": {}, "confidence_live": {},
        }
        report = {"generated_at": "2026-11-02", "closed_lots": {
            "closed_lots": 145, "hit_nominal_pct": 90.3, "exit_mix": {"COHORT_EXPIRY": 145}}}
        res = health.evaluate(state, pd.DataFrame(), None, report,
                              pd.Timestamp("2026-11-14"), bt_nav=pd.DataFrame())
        self.assertEqual(res["win_rates"]["comparison_status"], "INSUFFICIENT_LIVE_SAMPLE")
        self.assertIsNone(res["win_rates"]["hit_nominal_pct"]["live"])
        self.assertEqual(res["win_rates"]["hit_nominal_pct"]["test"], 90.3)
        self.assertEqual(res["win_rates"]["closed_lots"]["live"], 1)
        checks = {c["key"]: c for c in res["checks"]}
        self.assertEqual(checks["ic"]["status"], "BEKLEME")
        self.assertEqual(checks["conf"]["status"], "BEKLEME")
        self.assertEqual(checks["backtest_evidence"]["status"], "BEKLEME")
        self.assertFalse(checks["backtest_evidence"]["value"])


if __name__ == "__main__":
    unittest.main()
