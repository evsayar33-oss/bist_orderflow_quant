"""Safety policy for scheduled EOD versus background refresh execution.

A refresh may update CPI, regime and cash metadata, but it must not write
trade-order files or send the repetitive routine 'session not closed' alert.
Other critical alerts and monthly review messages remain enabled in main.py.
"""


def may_write_orders(refresh: bool) -> bool:
    return not bool(refresh)


def may_send_routine_status(refresh: bool) -> bool:
    return not bool(refresh)


def incomplete_monthly_review(state, day, minimum):
    """Only reopen an unfinished review, never a completed daily portfolio session."""
    month=str(day)[:7]
    portfolio=state.get("portfolio") or {}
    review=state.get("last_rebalance") or {}
    if portfolio.get("last_rebalance_month") != month:
        return True
    n=review.get("n_scored")
    return review.get("status")=="OK" and isinstance(n,(int,float)) and n<minimum


def eod_watchdog_status(last_eod_date, now, is_session):
    """Detect the most recent due close, without treating refresh as evidence.

    ``now`` must be in the local BIST timezone. Recovery may only request the
    standard daily workflow before 10:00 or after the current session closes.
    Never force a historical fill.
    """
    from datetime import date, timedelta

    today = now.date()
    minute = now.hour * 60 + now.minute
    expected = today
    if minute < 18 * 60 + 15 or not is_session(today):
        expected -= timedelta(days=1)
        while not is_session(expected):
            expected -= timedelta(days=1)
    observed = date.fromisoformat(last_eod_date) if last_eod_date else None
    if observed and observed > expected:
        return "FUTURE_EOD", expected
    if observed == expected:
        return "CURRENT", expected
    safe_window = minute < 10 * 60 or (expected == today and minute >= 18 * 60 + 15)
    return ("RECOVERY_ELIGIBLE" if safe_window else "STALE_EOD"), expected


def scheduled_close_wait_seconds(event, now, is_session):
    """Wait only for an unexpectedly early near-close scheduled run."""
    from datetime import datetime, time
    from math import ceil

    if event != "schedule" or not is_session(now.date()):
        return 0
    close = datetime.combine(now.date(), time(18, 15), now.tzinfo)
    wait = (close - now).total_seconds()
    return ceil(wait) if 0 < wait <= 15 * 60 else 0


def eod_receipt_verified(last_eod_date, now, is_session):
    """Report remote proof separately from the success of a background refresh."""
    status, expected = eod_watchdog_status(last_eod_date, now, is_session)
    same_day_early = is_session(now.date()) and (10, 0) <= (now.hour, now.minute) < (18, 15)
    if same_day_early:
        return False, now.date(), "PRE_CLOSE_REFRESH"
    return status == "CURRENT", expected, status
