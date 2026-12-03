"""Regression coverage for delayed/early scheduled runs and refresh mode."""
import unittest
from datetime import datetime, date
from zoneinfo import ZoneInfo
from calendar_tr import is_session

from run_policy import may_write_orders, may_send_routine_status, incomplete_monthly_review, eod_watchdog_status, scheduled_close_wait_seconds, eod_receipt_verified


class RunPolicyTests(unittest.TestCase):
    def test_closed_session_eod_can_write_orders(self):
        self.assertTrue(may_write_orders(False))

    def test_closed_session_eod_can_notify(self):
        self.assertTrue(may_send_routine_status(False))

    def test_market_closed_refresh_never_writes_orders(self):
        self.assertFalse(may_write_orders(True))

    def test_market_closed_refresh_does_not_send_routine_telegram(self):
        self.assertFalse(may_send_routine_status(True))

    def test_duplicate_close_retries_only_unfinished_monthly_review(self):
        day="2026-12-01"
        self.assertTrue(incomplete_monthly_review({"portfolio":{"last_rebalance_month":None}},day,30))
        self.assertTrue(incomplete_monthly_review({"portfolio":{"last_rebalance_month":"2026-12"},
                                                  "last_rebalance":{"status":"OK","n_scored":2}},day,30))
        self.assertFalse(incomplete_monthly_review({"portfolio":{"last_rebalance_month":"2026-12"},
                                                   "last_rebalance":{"status":"OK","n_scored":497}},day,30))
        self.assertFalse(may_write_orders(True))

    def test_eod_watchdog_preopen_recovery(self):
        now=datetime(2026,12,2,9,10,tzinfo=ZoneInfo("Europe/Istanbul"))
        self.assertEqual(eod_watchdog_status("2026-11-30",now,is_session),
                         ("RECOVERY_ELIGIBLE",date(2026,12,1)))
        self.assertEqual(eod_watchdog_status("2026-12-01",now,is_session)[0],"CURRENT")

    def test_eod_watchdog_never_recovers_during_open_session(self):
        now=datetime(2026,12,2,11,0,tzinfo=ZoneInfo("Europe/Istanbul"))
        self.assertEqual(eod_watchdog_status("2026-11-30",now,is_session)[0],"STALE_EOD")
        self.assertEqual(eod_watchdog_status("2026-12-02",now,is_session)[0],"FUTURE_EOD")

    def test_eod_watchdog_weekend_and_close_cutoff(self):
        zone=ZoneInfo("Europe/Istanbul")
        self.assertEqual(eod_watchdog_status("2026-12-04",datetime(2026,12,7,9,0,tzinfo=zone),is_session)[0],"CURRENT")
        self.assertEqual(eod_watchdog_status("2026-12-01",datetime(2026,12,2,18,14,tzinfo=zone),is_session)[0],"CURRENT")
        self.assertEqual(eod_watchdog_status("2026-12-01",datetime(2026,12,2,18,15,tzinfo=zone),is_session)[0],"RECOVERY_ELIGIBLE")

    def test_afterclose_watchdog_recovers_only_current_session(self):
        zone=ZoneInfo("Europe/Istanbul")
        self.assertEqual(eod_watchdog_status("2026-12-01",datetime(2026,12,2,22,10,tzinfo=zone),is_session),
                         ("RECOVERY_ELIGIBLE",date(2026,12,2)))
        self.assertEqual(eod_watchdog_status("2026-12-02",datetime(2026,12,2,22,10,tzinfo=zone),is_session)[0],"CURRENT")
        self.assertEqual(eod_watchdog_status("2026-12-03",datetime(2026,12,5,21,0,tzinfo=zone),is_session)[0],"STALE_EOD")

    def test_external_heartbeat_uses_trusted_main_and_receipt_gate(self):
        from pathlib import Path
        workflow=(Path(__file__).resolve().parents[1]/".github/workflows/watchdog.yml").read_text()
        self.assertIn("branches: [main, ops-recovery]",workflow)
        self.assertIn("ops/recovery-heartbeats/**",workflow)
        self.assertIn("ref: main",workflow)
        self.assertIn("eod_watchdog_status(last,now,is_session)",workflow)
        self.assertIn("EOD_RECOVERY_PENDING",workflow)

    def test_early_scheduler_wait_is_bounded_and_respects_the_session(self):
        zone=ZoneInfo("Europe/Istanbul")
        at=lambda h,m: datetime(2026,12,2,h,m,tzinfo=zone)
        self.assertEqual(scheduled_close_wait_seconds("schedule",at(18,4),is_session),660)
        self.assertEqual(scheduled_close_wait_seconds("schedule",at(17,10),is_session),0)
        self.assertEqual(scheduled_close_wait_seconds("schedule",at(18,15),is_session),0)
        self.assertEqual(scheduled_close_wait_seconds("workflow_dispatch",at(18,4),is_session),0)
        self.assertEqual(scheduled_close_wait_seconds("schedule",
            datetime(2026,12,5,18,4,tzinfo=zone),is_session),0)

    def test_receipt_requires_same_due_session_and_not_a_preclose_refresh(self):
        zone=ZoneInfo("Europe/Istanbul")
        at=lambda h,m: datetime(2026,12,2,h,m,tzinfo=zone)
        self.assertEqual(eod_receipt_verified("2026-12-01",at(18,4),is_session),
                         (False,date(2026,12,2),"PRE_CLOSE_REFRESH"))
        self.assertFalse(eod_receipt_verified("2026-12-01",at(18,16),is_session)[0])
        self.assertTrue(eod_receipt_verified("2026-12-02",at(18,16),is_session)[0])
        self.assertTrue(eod_receipt_verified("2026-12-01",at(9,10),is_session)[0])
        self.assertFalse(eod_receipt_verified("2026-12-03",at(18,16),is_session)[0])

    def test_failed_publication_is_not_green(self):
        import os, subprocess, tempfile
        from pathlib import Path
        script = Path(__file__).resolve().parents[1] / "scripts/publish_daily_state.sh"
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name, body in {"git": 'case "$1" in diff) exit 1 ;; push) exit 42 ;; esac',
                               "sleep": "exit 0"}.items():
                command=root/name
                command.write_text("#!/bin/sh\n"+body+"\n")
                command.chmod(0o755)
            result=subprocess.run(["bash",script],env={**os.environ,"PATH":tmp+":"+os.environ["PATH"]},
                                  text=True,capture_output=True)
            self.assertEqual(result.returncode,1)
            self.assertIn("EOD_STATE_PUSH_FAILED",result.stdout)

    def test_truthy_refresh_is_safe(self):
        self.assertFalse(may_write_orders(1))
        self.assertFalse(may_send_routine_status(1))


if __name__ == "__main__":
    unittest.main()
