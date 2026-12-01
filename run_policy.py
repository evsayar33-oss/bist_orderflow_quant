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
