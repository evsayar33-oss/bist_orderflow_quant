from datetime import datetime, date, timezone
from pathlib import Path
import tempfile
import unittest

import pandas as pd

import calendar_tr as calendar
from research.short_history_forward import completed_session, recorded_roster, select_batch, tick


def clock(day, hour=18):
    return datetime.fromisoformat(day + f"T{hour:02d}:00:00+00:00")


def frame(day, start="2026-10-19"):
    dates = calendar.sessions_between(start, day)
    return pd.DataFrame({"close": range(100, 100 + len(dates))}, index=dates)


class BistShortHistoryForward(unittest.TestCase):
    def test_calendar_and_real_clock_gate(self):
        self.assertIsNone(completed_session(clock("2026-12-03", hour=15)))
        self.assertEqual(completed_session(clock("2026-12-03", hour=15), probe=True), date(2026, 12, 2))
        self.assertIsNone(completed_session(clock("2026-12-05")))
        self.assertEqual(completed_session(clock("2026-12-03")), date(2026, 12, 3))

    def test_recorded_roster_keeps_prior_members_and_excludes_future_listings(self):
        with tempfile.TemporaryDirectory() as root:
            data = Path(root) / "data"
            (data / "monthly_snapshots").mkdir(parents=True)
            (data / "snapshots_eod.csv").write_text("tarih,ticker\n2026-09-28,OLD\n")
            pd.DataFrame({
                "tarih": ["2026-11-30", "2026-11-30", "2026-12-07"],
                "ticker": ["THYAO", "ASELS", "FUTURE"],
            }).to_csv(data / "monthly_snapshots/2026.csv.gz", index=False)
            self.assertEqual(recorded_roster(root, date(2026,12,3)), (["ASELS", "OLD", "THYAO"], "2026-11-30"))

    def test_one_batch_registers_short_contiguous_history_not_long_grid(self):
        calls = []
        def load(symbols, *args, **kwargs):
            calls.append((symbols, kwargs))
            return {"AAA": frame("2026-12-03"), "BBB": frame("2026-12-02")}
        state = {}
        now = clock("2026-12-03")
        observed = clock("2026-12-03", hour=19)
        report = tick(state, ["AAA", "BBB"], "2026-11-30", now, load, observed_clock=lambda:observed)
        self.assertEqual(calls, [(["AAA", "BBB"], {"min_rows":1,"batch_size":16,"threaded":False})])
        self.assertEqual(report["coverage"]["planned_rule_cells"], 20)
        self.assertEqual(report["coverage"]["registered_rule_cells"], 4)
        self.assertEqual(report["exact_close_assets"], 1)
        self.assertFalse(report["broker_orders"])
        self.assertFalse(report["paper_approved"])
        assets = state["short_history_research"]["assets"]
        self.assertNotIn("BBB", assets)
        rules = assets["AAA"]["rules"]
        self.assertIsNone(rules["mom_252"]["pending"])
        self.assertEqual(rules["mom_5"]["pending"]["first_observed_utc"], observed.isoformat())
        self.assertEqual(rules["mom_5_reverse"]["pending"]["side"], -1)
        self.assertEqual(rules["mom_5"]["pending"]["entry"], "2026-12-04")
        self.assertEqual(tick(state, ["AAA", "BBB"], "2026-11-30", now, load)["provider_batch_calls"], 0)

    def test_missing_current_source_preserves_pending_until_real_close(self):
        def load(symbols, *args, **kwargs):
            return {"AAA": frame("2026-12-03")}
        state = {}
        tick(state, ["AAA"], "2026-11-30", clock("2026-12-03"), load)
        cell = state["short_history_research"]["assets"]["AAA"]["rules"]["mom_5"]
        due = cell["pending"]["exit"]
        report = tick(state, ["AAA"], "2026-11-30", clock(due), load)
        self.assertEqual(report["exact_close_assets"], 0)
        self.assertEqual(cell["n"], 0)
        self.assertEqual(cell["pending"]["exit"], due)
        after = calendar.add_sessions(due, 1).date().isoformat()
        def fresh(symbols, *args, **kwargs):
            return {"AAA": frame(after)}
        tick(state, ["AAA"], "2026-11-30", clock(after), fresh)
        self.assertEqual(cell["n"], 1)
        self.assertEqual(cell["last_settled"], due)
        self.assertEqual(cell["pending"]["registered"], after)

    def test_due_reserve_carries_removed_assets_and_rotation_does_not_starve(self):
        state = {"short_history_research":{"assets":{"REMOVED":{"rules":{"m":{"pending":{"exit":"2026-12-02"}}}}}},
                 "attempts":{"A01":{"session":"2026-12-02"}}}
        roster = [f"A{i:02}" for i in range(1, 25)]
        batch = select_batch(state, roster, date(2026,12,3))
        self.assertEqual(len(batch), 16)
        self.assertEqual(batch[0], "REMOVED")
        self.assertNotIn("A01", batch)
